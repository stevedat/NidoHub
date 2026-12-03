export const ANTHROPIC_API_VERSION = '2023-06-01';
const DEFAULT_ANTHROPIC_MAX_TOKENS = 4096;
const DATA_IMAGE_RE = /^data:(image\/(?:png|jpeg|jpg|webp|gif));base64,([A-Za-z0-9+/=\s]+)$/i;
function convertPartToAnthropicBlock(part) {
    if (part.type === 'text') {
        return { type: 'text', text: part.text };
    }
    const url = part.image_url.url.trim();
    const dataMatch = url.match(DATA_IMAGE_RE);
    if (dataMatch) {
        const rawMime = dataMatch[1].toLowerCase();
        const mediaType = rawMime === 'image/jpg' ? 'image/jpeg' : rawMime;
        const data = dataMatch[2].replace(/\s+/g, '');
        return {
            type: 'image',
            source: {
                type: 'base64',
                media_type: mediaType,
                data,
            },
        };
    }
    return {
        type: 'image',
        source: {
            type: 'url',
            url,
        },
    };
}
function extractMessageText(content) {
    if (typeof content === 'string')
        return content;
    return content
        .filter((p) => p.type === 'text')
        .map((p) => p.text)
        .join('\n');
}
function parseToolArgumentsObject(rawArgs) {
    if (typeof rawArgs !== 'string' || !rawArgs.trim())
        return {};
    try {
        const parsed = JSON.parse(rawArgs);
        return typeof parsed === 'object' && parsed !== null && !Array.isArray(parsed) ? parsed : {};
    }
    catch {
        return {};
    }
}
function pushAnthropicMessage(messages, role, contentBlocks) {
    if (contentBlocks.length === 0)
        return;
    const prev = messages[messages.length - 1];
    if (prev && prev.role === role) {
        const prevBlocks = Array.isArray(prev.content)
            ? prev.content
            : [{ type: 'text', text: prev.content }];
        prev.content = [...prevBlocks, ...contentBlocks];
    }
    else {
        messages.push({ role, content: contentBlocks });
    }
}
export function buildAnthropicMessagesPayload(reqData, model) {
    const systemParts = [];
    const messages = [];
    for (const msg of reqData.messages) {
        if (msg.role === 'system') {
            const txt = extractMessageText(msg.content).trim();
            if (txt)
                systemParts.push(txt);
            continue;
        }
        if (msg.role === 'tool') {
            const toolContent = typeof msg.content === 'string'
                ? msg.content
                : msg.content.map(convertPartToAnthropicBlock);
            pushAnthropicMessage(messages, 'user', [
                {
                    type: 'tool_result',
                    tool_use_id: msg.tool_call_id,
                    content: toolContent,
                },
            ]);
            continue;
        }
        if (msg.role === 'assistant' && Array.isArray(msg.tool_calls) && msg.tool_calls.length > 0) {
            const blocks = [];
            if (typeof msg.content === 'string' && msg.content.length > 0) {
                blocks.push({ type: 'text', text: msg.content });
            }
            else if (Array.isArray(msg.content)) {
                blocks.push(...msg.content.map(convertPartToAnthropicBlock));
            }
            for (const tc of msg.tool_calls) {
                blocks.push({
                    type: 'tool_use',
                    id: tc.id,
                    name: tc.function.name,
                    input: parseToolArgumentsObject(tc.function.arguments),
                });
            }
            pushAnthropicMessage(messages, 'assistant', blocks);
            continue;
        }
        if (typeof msg.content === 'string') {
            pushAnthropicMessage(messages, msg.role, [{ type: 'text', text: msg.content }]);
        }
        else if (Array.isArray(msg.content)) {
            pushAnthropicMessage(messages, msg.role, msg.content.map(convertPartToAnthropicBlock));
        }
    }
    if (reqData.response_format?.type === 'json_object') {
        systemParts.push('Return ONLY valid JSON with no markdown fences or extra commentary.');
    }
    const maxTokens = reqData.max_completion_tokens ?? reqData.max_tokens ?? DEFAULT_ANTHROPIC_MAX_TOKENS;
    const payload = {
        model,
        max_tokens: maxTokens,
        messages,
        stream: true,
    };
    if (systemParts.length > 0) {
        payload.system = systemParts.join('\n\n');
    }
    if (reqData.temperature !== undefined) {
        // Anthropic accepts temperature in [0, 1]
        payload.temperature = Math.min(1, Math.max(0, reqData.temperature));
    }
    if (reqData.top_p !== undefined) {
        payload.top_p = reqData.top_p;
    }
    if (reqData.stop !== undefined) {
        payload.stop_sequences = Array.isArray(reqData.stop) ? reqData.stop : [reqData.stop];
    }
    if (Array.isArray(reqData.tools) && reqData.tools.length > 0) {
        payload.tools = reqData.tools.map((entry) => ({
            name: entry.function.name,
            ...(entry.function.description ? { description: entry.function.description } : {}),
            input_schema: entry.function.parameters ?? { type: 'object', properties: {} },
        }));
    }
    if (reqData.tool_choice !== undefined) {
        if (reqData.tool_choice === 'auto') {
            payload.tool_choice = { type: 'auto' };
        }
        else if (reqData.tool_choice === 'required') {
            payload.tool_choice = { type: 'any' };
        }
        else if (reqData.tool_choice === 'none') {
            payload.tool_choice = { type: 'none' };
        }
        else if (typeof reqData.tool_choice === 'object' && reqData.tool_choice?.function?.name) {
            payload.tool_choice = { type: 'tool', name: reqData.tool_choice.function.name };
        }
    }
    return payload;
}
export function mapAnthropicStopReason(stopReason) {
    switch (stopReason) {
        case 'tool_use':
            return 'tool_calls';
        case 'max_tokens':
            return 'length';
        case 'end_turn':
        case 'stop_sequence':
        case 'pause_turn':
        default:
            return 'stop';
    }
}
function isRetriableAnthropicStatus(status) {
    return (status === 429 ||
        status === 500 ||
        status === 502 ||
        status === 503 ||
        status === 504 ||
        status === 529);
}
export async function executeAnthropicUpstreamCall(params) {
    const { backend, model, reqData, wantClientStream, res, requestId, requestStartMs, securityHeaders, } = params;
    if (!backend.configured) {
        return {
            ok: false,
            emittedStreamBytes: false,
            retriableForFailover: true,
            status: 503,
            model,
            ttftMs: 0,
            totalMs: Math.round(performance.now() - requestStartMs),
            errorPayload: {
                error: {
                    type: 'backend_not_configured',
                    message: `Backend '${backend.kind}' is not configured.`,
                },
            },
        };
    }
    const payload = buildAnthropicMessagesPayload(reqData, model);
    if (payload.messages.length === 0) {
        return {
            ok: false,
            emittedStreamBytes: false,
            retriableForFailover: false,
            status: 400,
            model,
            ttftMs: 0,
            totalMs: Math.round(performance.now() - requestStartMs),
            errorPayload: {
                error: {
                    type: 'invalid_request_error',
                    message: 'At least one non-system message is required for Anthropic backend.',
                },
            },
        };
    }
    const callStartMs = performance.now();
    let upstreamRes;
    try {
        upstreamRes = await fetch(`${backend.baseUrl}/messages`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'x-api-key': backend.apiKey,
                'anthropic-version': ANTHROPIC_API_VERSION,
            },
            body: JSON.stringify(payload),
            signal: AbortSignal.timeout(120_000),
        });
    }
    catch (err) {
        return {
            ok: false,
            emittedStreamBytes: false,
            retriableForFailover: true,
            status: 502,
            model,
            ttftMs: 0,
            totalMs: Math.round(performance.now() - requestStartMs),
            errorPayload: {
                error: {
                    type: 'upstream_connection_error',
                    message: err instanceof Error ? err.message : 'Anthropic connection failed',
                },
            },
        };
    }
    if (!upstreamRes.ok || !upstreamRes.body) {
        let errBody = { error: { message: `Anthropic HTTP ${upstreamRes.status}` } };
        try {
            errBody = await upstreamRes.json();
        }
        catch {
            // ignore parse failure
        }
        return {
            ok: false,
            emittedStreamBytes: false,
            retriableForFailover: isRetriableAnthropicStatus(upstreamRes.status),
            status: upstreamRes.status === 529 ? 503 : upstreamRes.status,
            model,
            ttftMs: 0,
            totalMs: Math.round(performance.now() - requestStartMs),
            errorPayload: errBody,
        };
    }
    const reader = upstreamRes.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let currentEvent = '';
    let ttftMs = null;
    let emittedStreamBytes = false;
    let aggregatedText = '';
    const aggregatedToolCalls = [];
    const anthropicBlockToToolIndex = new Map();
    let finishReason = null;
    let sawMessageStop = false;
    let sawMessageStart = false;
    let sentRoleChunk = false;
    let responseId = `chatcmpl-${requestId}`;
    const created = Math.floor(Date.now() / 1000);
    const emitSseChunk = (delta, chunkFinishReason) => {
        if (!wantClientStream)
            return;
        if (!emittedStreamBytes) {
            res.writeHead(200, {
                ...securityHeaders,
                'Content-Type': 'text/event-stream; charset=utf-8',
                'Cache-Control': 'no-cache',
                Connection: 'keep-alive',
                'x-nidoai-request-id': requestId,
                'x-nidoai-backend': backend.kind,
                'x-nidoai-model': model,
            });
            emittedStreamBytes = true;
        }
        const openAiChunk = {
            id: responseId,
            object: 'chat.completion.chunk',
            created,
            model,
            choices: [
                {
                    index: 0,
                    delta,
                    finish_reason: chunkFinishReason,
                },
            ],
        };
        res.write(`data: ${JSON.stringify(openAiChunk)}\n\n`);
    };
    const processLine = (rawLine) => {
        const trimmed = rawLine.trim();
        if (!trimmed) {
            currentEvent = '';
            return;
        }
        if (trimmed.startsWith('event:')) {
            currentEvent = trimmed.slice(6).trim();
            return;
        }
        if (!trimmed.startsWith('data:'))
            return;
        const dataStr = trimmed.slice(5).trim();
        let parsed;
        try {
            parsed = JSON.parse(dataStr);
        }
        catch {
            return;
        }
        const evtType = typeof parsed.type === 'string' ? parsed.type : currentEvent;
        if (evtType === 'message_start') {
            sawMessageStart = true;
            const msg = (parsed.message ?? {});
            if (typeof msg.id === 'string' && msg.id.trim()) {
                responseId = msg.id.trim();
            }
            return;
        }
        if (evtType === 'content_block_start') {
            const block = (parsed.content_block ?? {});
            if (block.type === 'tool_use' && typeof block.id === 'string' && typeof block.name === 'string') {
                if (ttftMs === null) {
                    ttftMs = Math.round(performance.now() - callStartMs);
                }
                const toolIndex = aggregatedToolCalls.length;
                const blockIndex = typeof parsed.index === 'number' ? parsed.index : toolIndex;
                anthropicBlockToToolIndex.set(blockIndex, toolIndex);
                aggregatedToolCalls.push({
                    id: block.id,
                    type: 'function',
                    function: { name: block.name, arguments: '' },
                });
                if (wantClientStream) {
                    const tcDelta = {
                        ...(sentRoleChunk ? {} : { role: 'assistant' }),
                        tool_calls: [
                            {
                                index: toolIndex,
                                id: block.id,
                                type: 'function',
                                function: { name: block.name, arguments: '' },
                            },
                        ],
                    };
                    sentRoleChunk = true;
                    emitSseChunk(tcDelta, null);
                }
            }
            return;
        }
        if (evtType === 'content_block_delta') {
            const delta = (parsed.delta ?? {});
            if (delta.type === 'text_delta' && typeof delta.text === 'string') {
                if (delta.text.length > 0 && ttftMs === null) {
                    ttftMs = Math.round(performance.now() - callStartMs);
                }
                if (wantClientStream) {
                    if (!sentRoleChunk) {
                        emitSseChunk({ role: 'assistant', content: delta.text }, null);
                        sentRoleChunk = true;
                    }
                    else {
                        emitSseChunk({ content: delta.text }, null);
                    }
                }
                else {
                    aggregatedText += delta.text;
                }
            }
            else if (delta.type === 'input_json_delta' && typeof delta.partial_json === 'string') {
                const blockIndex = typeof parsed.index === 'number' ? parsed.index : 0;
                const toolIndex = anthropicBlockToToolIndex.get(blockIndex);
                if (toolIndex !== undefined) {
                    if (wantClientStream) {
                        emitSseChunk({
                            tool_calls: [
                                {
                                    index: toolIndex,
                                    function: { arguments: delta.partial_json },
                                },
                            ],
                        }, null);
                    }
                    else {
                        aggregatedToolCalls[toolIndex].function.arguments += delta.partial_json;
                    }
                }
            }
            return;
        }
        if (evtType === 'message_delta') {
            const delta = (parsed.delta ?? {});
            if (typeof delta.stop_reason === 'string' && delta.stop_reason.trim()) {
                finishReason = mapAnthropicStopReason(delta.stop_reason.trim());
            }
            return;
        }
        if (evtType === 'message_stop') {
            sawMessageStop = true;
        }
    };
    try {
        while (true) {
            const { done, value } = await reader.read();
            if (done) {
                buffer += decoder.decode();
                if (buffer.trim().length > 0) {
                    for (const remLine of buffer.split(/\r?\n/)) {
                        processLine(remLine);
                    }
                    buffer = '';
                }
                break;
            }
            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split(/\r?\n/);
            buffer = lines.pop() ?? '';
            for (const line of lines) {
                processLine(line);
            }
        }
    }
    catch (streamErr) {
        if (emittedStreamBytes) {
            res.write(`event: error\ndata: ${JSON.stringify({
                error: {
                    type: 'upstream_stream_error',
                    code: 'incomplete_upstream_response',
                    message: streamErr instanceof Error ? streamErr.message : 'Anthropic stream interrupted',
                },
            })}\n\n`);
            res.end();
            return {
                ok: false,
                emittedStreamBytes: true,
                retriableForFailover: false,
                status: 502,
                model,
                ttftMs: ttftMs ?? 0,
                totalMs: Math.round(performance.now() - requestStartMs),
            };
        }
        return {
            ok: false,
            emittedStreamBytes: false,
            retriableForFailover: true,
            status: 502,
            model,
            ttftMs: ttftMs ?? 0,
            totalMs: Math.round(performance.now() - requestStartMs),
            errorPayload: {
                error: {
                    type: 'upstream_stream_error',
                    code: 'incomplete_upstream_response',
                    message: streamErr instanceof Error ? streamErr.message : 'Anthropic stream interrupted',
                },
            },
        };
    }
    const finalTtftMs = ttftMs ?? Math.round(performance.now() - callStartMs);
    const totalMs = Math.round(performance.now() - requestStartMs);
    const isComplete = sawMessageStart && sawMessageStop && finishReason !== null;
    if (!isComplete) {
        const incompleteErrorPayload = {
            error: {
                type: 'upstream_incomplete_stream',
                code: 'incomplete_upstream_response',
                message: `Anthropic stream ended prematurely (sawMessageStart=${String(sawMessageStart)}, sawMessageStop=${String(sawMessageStop)}, finishReason=${String(finishReason)}).`,
            },
        };
        if (emittedStreamBytes) {
            res.write(`event: error\ndata: ${JSON.stringify(incompleteErrorPayload)}\n\n`);
            res.end();
            return {
                ok: false,
                emittedStreamBytes: true,
                retriableForFailover: false,
                status: 502,
                model,
                ttftMs: finalTtftMs,
                totalMs,
                errorPayload: incompleteErrorPayload,
            };
        }
        return {
            ok: false,
            emittedStreamBytes: false,
            retriableForFailover: true,
            status: 502,
            model,
            ttftMs: finalTtftMs,
            totalMs,
            errorPayload: incompleteErrorPayload,
        };
    }
    if (wantClientStream) {
        emitSseChunk({}, finishReason);
        res.write('data: [DONE]\n\n');
        res.end();
    }
    else {
        const messagePayload = {
            role: 'assistant',
            content: aggregatedToolCalls.length > 0 && aggregatedText.length === 0 ? null : aggregatedText,
            ...(aggregatedToolCalls.length > 0 ? { tool_calls: aggregatedToolCalls } : {}),
        };
        const body = JSON.stringify({
            id: responseId,
            object: 'chat.completion',
            created,
            model,
            choices: [
                {
                    index: 0,
                    message: messagePayload,
                    finish_reason: finishReason,
                },
            ],
        });
        res.writeHead(200, {
            ...securityHeaders,
            'Content-Type': 'application/json; charset=utf-8',
            'Content-Length': Buffer.byteLength(body).toString(),
            'x-nidoai-request-id': requestId,
            'x-nidoai-backend': backend.kind,
            'x-nidoai-model': model,
            'x-nidoai-ttft-ms': String(finalTtftMs),
            'x-nidoai-total-ms': String(totalMs),
        });
        res.end(body);
    }
    return {
        ok: true,
        emittedStreamBytes,
        retriableForFailover: false,
        status: 200,
        model,
        ttftMs: finalTtftMs,
        totalMs,
    };
}
