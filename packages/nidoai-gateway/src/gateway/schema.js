export const SUPPORTED_CHAT_COMPLETION_FIELDS = [
    'model',
    'messages',
    'temperature',
    'max_tokens',
    'max_completion_tokens',
    'top_p',
    'stop',
    'stream',
    'stream_options',
    'store',
    'response_format',
    'tools',
    'tool_choice',
    'parallel_tool_calls',
    'reasoning_effort',
];
const ALLOWED_FIELD_SET = new Set(SUPPORTED_CHAT_COMPLETION_FIELDS);
const ALLOWED_ROLES = new Set(['system', 'developer', 'user', 'assistant', 'tool']);
const ALLOWED_RESPONSE_FORMATS = new Set(['text', 'json_object']);
const ALLOWED_REASONING_EFFORTS = new Set(['minimal', 'low', 'medium', 'high', 'xhigh']);
const ALLOWED_TOOL_CHOICES = new Set(['none', 'auto', 'required']);
const ALLOWED_IMAGE_DETAILS = new Set(['auto', 'low', 'high']);
const ALLOWED_DATA_IMAGE_RE = /^data:image\/(?:png|jpeg|jpg|webp|gif);base64,[A-Za-z0-9+/=\s]+$/i;
export function hasMultimodalContent(messages) {
    return messages.some((m) => Array.isArray(m.content) && m.content.some((p) => p.type === 'image_url'));
}
function isAllowedImageUrl(rawUrl) {
    const trimmed = rawUrl.trim();
    if (!trimmed)
        return false;
    if (ALLOWED_DATA_IMAGE_RE.test(trimmed))
        return true;
    try {
        const parsed = new URL(trimmed);
        return parsed.protocol === 'https:';
    }
    catch {
        return false;
    }
}
function validateContentParts(rawParts, msgIndex, role) {
    if (rawParts.length === 0) {
        return {
            ok: false,
            status: 400,
            error: {
                type: 'invalid_request_error',
                code: 'invalid_payload',
                message: `messages[${msgIndex}].content array must not be empty.`,
                supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
            },
        };
    }
    const parts = [];
    for (let j = 0; j < rawParts.length; j++) {
        const rawPart = rawParts[j];
        if (typeof rawPart !== 'object' || rawPart === null || Array.isArray(rawPart)) {
            return {
                ok: false,
                status: 400,
                error: {
                    type: 'invalid_request_error',
                    code: 'invalid_payload',
                    message: `messages[${msgIndex}].content[${j}] must be an object.`,
                    supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                },
            };
        }
        const partObj = rawPart;
        if (partObj.type === 'text') {
            const extraKeys = Object.keys(partObj).filter((k) => k !== 'type' && k !== 'text');
            if (extraKeys.length > 0) {
                return {
                    ok: false,
                    status: 400,
                    error: {
                        type: 'invalid_request_error',
                        code: 'unsupported_field',
                        message: `Unsupported field(s) in messages[${msgIndex}].content[${j}]: ${extraKeys.join(', ')}.`,
                        unsupportedFields: extraKeys.map((k) => `messages.content.${k}`),
                        supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                    },
                };
            }
            if (typeof partObj.text !== 'string' || partObj.text.length === 0) {
                return {
                    ok: false,
                    status: 400,
                    error: {
                        type: 'invalid_request_error',
                        code: 'invalid_payload',
                        message: `messages[${msgIndex}].content[${j}].text must be a non-empty string.`,
                        supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                    },
                };
            }
            parts.push({ type: 'text', text: partObj.text });
            continue;
        }
        if (partObj.type === 'image_url') {
            if (role !== 'user') {
                return {
                    ok: false,
                    status: 400,
                    error: {
                        type: 'invalid_request_error',
                        code: 'invalid_payload',
                        message: `messages[${msgIndex}].content[${j}]: image_url blocks are only permitted on 'user' messages.`,
                        supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                    },
                };
            }
            const extraKeys = Object.keys(partObj).filter((k) => k !== 'type' && k !== 'image_url');
            if (extraKeys.length > 0) {
                return {
                    ok: false,
                    status: 400,
                    error: {
                        type: 'invalid_request_error',
                        code: 'unsupported_field',
                        message: `Unsupported field(s) in messages[${msgIndex}].content[${j}]: ${extraKeys.join(', ')}.`,
                        unsupportedFields: extraKeys.map((k) => `messages.content.${k}`),
                        supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                    },
                };
            }
            const imgObj = partObj.image_url;
            if (typeof imgObj !== 'object' || imgObj === null || Array.isArray(imgObj)) {
                return {
                    ok: false,
                    status: 400,
                    error: {
                        type: 'invalid_request_error',
                        code: 'invalid_payload',
                        message: `messages[${msgIndex}].content[${j}].image_url must be an object with { url }.`,
                        supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                    },
                };
            }
            const imgRec = imgObj;
            const extraImgKeys = Object.keys(imgRec).filter((k) => k !== 'url' && k !== 'detail');
            if (extraImgKeys.length > 0) {
                return {
                    ok: false,
                    status: 400,
                    error: {
                        type: 'invalid_request_error',
                        code: 'unsupported_field',
                        message: `Unsupported field(s) in image_url: ${extraImgKeys.join(', ')}.`,
                        unsupportedFields: extraImgKeys.map((k) => `image_url.${k}`),
                        supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                    },
                };
            }
            if (typeof imgRec.url !== 'string' || !isAllowedImageUrl(imgRec.url)) {
                return {
                    ok: false,
                    status: 400,
                    error: {
                        type: 'invalid_request_error',
                        code: 'invalid_payload',
                        message: `messages[${msgIndex}].content[${j}].image_url.url must be a base64 data:image/* URI or an https:// URL.`,
                        supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                    },
                };
            }
            let detail;
            if (imgRec.detail !== undefined) {
                if (typeof imgRec.detail !== 'string' || !ALLOWED_IMAGE_DETAILS.has(imgRec.detail)) {
                    return {
                        ok: false,
                        status: 400,
                        error: {
                            type: 'invalid_request_error',
                            code: 'invalid_payload',
                            message: `messages[${msgIndex}].content[${j}].image_url.detail must be 'auto', 'low', or 'high'.`,
                            supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                        },
                    };
                }
                detail = imgRec.detail;
            }
            parts.push({
                type: 'image_url',
                image_url: {
                    url: imgRec.url.trim(),
                    ...(detail ? { detail } : {}),
                },
            });
            continue;
        }
        return {
            ok: false,
            status: 400,
            error: {
                type: 'invalid_request_error',
                code: 'unsupported_field',
                message: `Unsupported content part type '${String(partObj.type)}' in messages[${msgIndex}].content[${j}]. Supported: 'text', 'image_url'.`,
                unsupportedFields: [`messages.content.type=${String(partObj.type)}`],
                supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
            },
        };
    }
    return { ok: true, parts };
}
function validateToolCallsArray(rawToolCalls, msgIndex) {
    if (!Array.isArray(rawToolCalls) || rawToolCalls.length === 0) {
        return {
            ok: false,
            status: 400,
            error: {
                type: 'invalid_request_error',
                code: 'invalid_payload',
                message: `messages[${msgIndex}].tool_calls must be a non-empty array.`,
                supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
            },
        };
    }
    const sanitized = [];
    for (let j = 0; j < rawToolCalls.length; j++) {
        const tc = rawToolCalls[j];
        if (typeof tc !== 'object' || tc === null || Array.isArray(tc)) {
            return {
                ok: false,
                status: 400,
                error: {
                    type: 'invalid_request_error',
                    code: 'invalid_payload',
                    message: `messages[${msgIndex}].tool_calls[${j}] must be an object.`,
                    supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                },
            };
        }
        if (typeof tc.id !== 'string' || !tc.id.trim()) {
            return {
                ok: false,
                status: 400,
                error: {
                    type: 'invalid_request_error',
                    code: 'invalid_payload',
                    message: `messages[${msgIndex}].tool_calls[${j}].id must be a non-empty string.`,
                    supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                },
            };
        }
        if (tc.type !== 'function' || typeof tc.function !== 'object' || tc.function === null || Array.isArray(tc.function)) {
            return {
                ok: false,
                status: 400,
                error: {
                    type: 'invalid_request_error',
                    code: 'invalid_payload',
                    message: `messages[${msgIndex}].tool_calls[${j}] must have type 'function' and a function object.`,
                    supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                },
            };
        }
        if (typeof tc.function.name !== 'string' || !tc.function.name.trim() || typeof tc.function.arguments !== 'string') {
            return {
                ok: false,
                status: 400,
                error: {
                    type: 'invalid_request_error',
                    code: 'invalid_payload',
                    message: `messages[${msgIndex}].tool_calls[${j}].function must include non-empty string 'name' and string 'arguments'.`,
                    supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                },
            };
        }
        sanitized.push({
            id: tc.id,
            type: 'function',
            function: {
                name: tc.function.name,
                arguments: tc.function.arguments,
            },
        });
    }
    return { ok: true, tool_calls: sanitized };
}

function validateToolsDefinitions(rawTools) {
    if (!Array.isArray(rawTools)) {
        return {
            ok: false,
            status: 400,
            error: {
                type: 'invalid_request_error',
                code: 'invalid_payload',
                message: "'tools' must be an array of function tool definitions.",
                supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
            },
        };
    }
    const sanitized = [];
    for (let i = 0; i < rawTools.length; i++) {
        const entry = rawTools[i];
        if (typeof entry !== 'object' || entry === null || Array.isArray(entry) ||
            entry.type !== 'function' || typeof entry.function !== 'object' ||
            entry.function === null || Array.isArray(entry.function)) {
            return {
                ok: false,
                status: 400,
                error: {
                    type: 'invalid_request_error',
                    code: 'invalid_payload',
                    message: `tools[${i}] must be { type: 'function', function: { name, ... } }.`,
                    supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                },
            };
        }
        const fn = entry.function;
        if (typeof fn.name !== 'string' || !fn.name.trim()) {
            return {
                ok: false,
                status: 400,
                error: {
                    type: 'invalid_request_error',
                    code: 'invalid_payload',
                    message: `tools[${i}].function.name must be a non-empty string.`,
                    supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                },
            };
        }
        const cleanFn = { name: fn.name };
        if (typeof fn.description === 'string')
            cleanFn.description = fn.description;
        if (fn.parameters !== undefined) {
            if (typeof fn.parameters !== 'object' || fn.parameters === null || Array.isArray(fn.parameters)) {
                return {
                    ok: false,
                    status: 400,
                    error: {
                        type: 'invalid_request_error',
                        code: 'invalid_payload',
                        message: `tools[${i}].function.parameters must be a JSON Schema object.`,
                        supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                    },
                };
            }
            cleanFn.parameters = fn.parameters;
        }
        if (typeof fn.strict === 'boolean')
            cleanFn.strict = fn.strict;
        sanitized.push({ type: 'function', function: cleanFn });
    }
    return { ok: true, tools: sanitized };
}

export function validateChatCompletionRequest(body) {
    if (typeof body !== 'object' || body === null || Array.isArray(body)) {
        return {
            ok: false,
            status: 400,
            error: {
                type: 'invalid_request_error',
                code: 'invalid_payload',
                message: 'Request body must be a JSON object.',
                supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
            },
        };
    }
    const record = body;
    const unsupportedFields = Object.keys(record).filter((k) => !ALLOWED_FIELD_SET.has(k));
    if (unsupportedFields.length > 0) {
        return {
            ok: false,
            status: 400,
            error: {
                type: 'invalid_request_error',
                code: 'unsupported_field',
                message: `Unsupported request field(s): ${unsupportedFields.join(', ')}. NidoAI supports text, JSON, image_url, and tool-calling chat completions.`,
                unsupportedFields,
                supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
            },
        };
    }
    if (!Array.isArray(record.messages) || record.messages.length === 0) {
        return {
            ok: false,
            status: 400,
            error: {
                type: 'invalid_request_error',
                code: 'invalid_payload',
                message: "'messages' must be a non-empty array of { role, content } objects.",
                supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
            },
        };
    }
    const validatedMessages = [];
    for (let i = 0; i < record.messages.length; i++) {
        const msg = record.messages[i];
        if (typeof msg !== 'object' || msg === null || Array.isArray(msg)) {
            return {
                ok: false,
                status: 400,
                error: {
                    type: 'invalid_request_error',
                    code: 'invalid_payload',
                    message: `messages[${i}] must be an object.`,
                    supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                },
            };
        }
        const msgObj = msg;
        const allowedMsgKeys = new Set(['role', 'content', 'name', 'tool_calls', 'tool_call_id']);
        const extraMsgKeys = Object.keys(msgObj).filter((k) => !allowedMsgKeys.has(k));
        if (extraMsgKeys.length > 0) {
            return {
                ok: false,
                status: 400,
                error: {
                    type: 'invalid_request_error',
                    code: 'unsupported_field',
                    message: `Unsupported field(s) in messages[${i}]: ${extraMsgKeys.join(', ')}.`,
                    unsupportedFields: extraMsgKeys.map((k) => `messages.${k}`),
                    supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                },
            };
        }
        if (typeof msgObj.role !== 'string' || !ALLOWED_ROLES.has(msgObj.role)) {
            return {
                ok: false,
                status: 400,
                error: {
                    type: 'invalid_request_error',
                    code: 'invalid_payload',
                    message: `messages[${i}].role must be one of: system, user, assistant, tool.`,
                    supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                },
            };
        }
        if (msgObj.name !== undefined && typeof msgObj.name !== 'string') {
            return {
                ok: false,
                status: 400,
                error: {
                    type: 'invalid_request_error',
                    code: 'invalid_payload',
                    message: `messages[${i}].name must be a string.`,
                    supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                },
            };
        }
        let validatedToolCalls;
        if (msgObj.tool_calls !== undefined) {
            if (msgObj.role !== 'assistant') {
                return {
                    ok: false,
                    status: 400,
                    error: {
                        type: 'invalid_request_error',
                        code: 'invalid_payload',
                        message: `messages[${i}].tool_calls is only valid on 'assistant' messages.`,
                        supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                    },
                };
            }
            const tcCheck = validateToolCallsArray(msgObj.tool_calls, i);
            if (!tcCheck.ok)
                return tcCheck;
            validatedToolCalls = tcCheck.tool_calls;
        }
        if (msgObj.tool_call_id !== undefined && msgObj.role !== 'tool') {
            return {
                ok: false,
                status: 400,
                error: {
                    type: 'invalid_request_error',
                    code: 'invalid_payload',
                    message: `messages[${i}].tool_call_id is only valid on 'tool' messages.`,
                    supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                },
            };
        }
        if (msgObj.role === 'tool' && (typeof msgObj.tool_call_id !== 'string' || !msgObj.tool_call_id.trim())) {
            return {
                ok: false,
                status: 400,
                error: {
                    type: 'invalid_request_error',
                    code: 'invalid_payload',
                    message: `messages[${i}].tool_call_id must be a non-empty string for 'tool' messages.`,
                    supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                },
            };
        }
        let normalizedContent;
        if ((msgObj.content === null || msgObj.content === undefined) && validatedToolCalls) {
            normalizedContent = null;
        }
        else if (typeof msgObj.content === 'string') {
            if (msgObj.content.length === 0 && !validatedToolCalls && msgObj.role !== 'tool') {
                return {
                    ok: false,
                    status: 400,
                    error: {
                        type: 'invalid_request_error',
                        code: 'invalid_payload',
                        message: `messages[${i}].content must be a non-empty string or array of text/image_url parts.`,
                        supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                    },
                };
            }
            normalizedContent = msgObj.content;
        }
        else if (Array.isArray(msgObj.content)) {
            const partCheck = validateContentParts(msgObj.content, i, msgObj.role);
            if (!partCheck.ok)
                return partCheck;
            normalizedContent = partCheck.parts;
        }
        else {
            return {
                ok: false,
                status: 400,
                error: {
                    type: 'invalid_request_error',
                    code: 'invalid_payload',
                    message: `messages[${i}].content must be a non-empty string or array of text/image_url parts.`,
                    supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                },
            };
        }
        validatedMessages.push({
            role: msgObj.role === 'developer' ? 'system' : msgObj.role,
            content: normalizedContent,
            ...(typeof msgObj.name === 'string' && msgObj.name ? { name: msgObj.name } : {}),
            ...(validatedToolCalls ? { tool_calls: validatedToolCalls } : {}),
            ...(typeof msgObj.tool_call_id === 'string' ? { tool_call_id: msgObj.tool_call_id } : {}),
        });
    }
    if (record.response_format !== undefined) {
        if (typeof record.response_format !== 'object' ||
            record.response_format === null ||
            Array.isArray(record.response_format)) {
            return {
                ok: false,
                status: 400,
                error: {
                    type: 'invalid_request_error',
                    code: 'invalid_payload',
                    message: "'response_format' must be an object with { type: 'text' | 'json_object' }.",
                    supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                },
            };
        }
        const rf = record.response_format;
        const extraRfKeys = Object.keys(rf).filter((k) => k !== 'type');
        if (extraRfKeys.length > 0 ||
            typeof rf.type !== 'string' ||
            !ALLOWED_RESPONSE_FORMATS.has(rf.type)) {
            return {
                ok: false,
                status: 400,
                error: {
                    type: 'invalid_request_error',
                    code: 'unsupported_field',
                    message: "Only response_format.type in ['text', 'json_object'] is supported.",
                    unsupportedFields: extraRfKeys.length > 0
                        ? extraRfKeys.map((k) => `response_format.${k}`)
                        : [`response_format.type=${String(rf.type)}`],
                    supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                },
            };
        }
    }
    if (record.stream !== undefined && typeof record.stream !== 'boolean') {
        return {
            ok: false,
            status: 400,
            error: {
                type: 'invalid_request_error',
                code: 'invalid_payload',
                message: "'stream' must be a boolean.",
                supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
            },
        };
    }
    let validatedStreamOptions;
    if (record.stream_options !== undefined) {
        if (typeof record.stream_options !== 'object' ||
            record.stream_options === null ||
            Array.isArray(record.stream_options)) {
            return {
                ok: false,
                status: 400,
                error: {
                    type: 'invalid_request_error',
                    code: 'invalid_payload',
                    message: "'stream_options' must be an object.",
                    supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                },
            };
        }
        const so = record.stream_options;
        const extraSoKeys = Object.keys(so).filter((k) => k !== 'include_usage');
        if (extraSoKeys.length > 0) {
            return {
                ok: false,
                status: 400,
                error: {
                    type: 'invalid_request_error',
                    code: 'unsupported_field',
                    message: `Unsupported field(s) in stream_options: ${extraSoKeys.join(', ')}.`,
                    unsupportedFields: extraSoKeys.map((k) => `stream_options.${k}`),
                    supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                },
            };
        }
        if (so.include_usage !== undefined && typeof so.include_usage !== 'boolean') {
            return {
                ok: false,
                status: 400,
                error: {
                    type: 'invalid_request_error',
                    code: 'invalid_payload',
                    message: "'stream_options.include_usage' must be a boolean.",
                    supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                },
            };
        }
        validatedStreamOptions = {
            ...(typeof so.include_usage === 'boolean' ? { include_usage: so.include_usage } : {}),
        };
    }
    if (record.store !== undefined && typeof record.store !== 'boolean') {
        return {
            ok: false,
            status: 400,
            error: {
                type: 'invalid_request_error',
                code: 'invalid_payload',
                message: "'store' must be a boolean.",
                supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
            },
        };
    }
    if (typeof record.temperature === 'number' && (record.temperature < 0 || record.temperature > 2)) {
        return {
            ok: false,
            status: 400,
            error: {
                type: 'invalid_request_error',
                code: 'invalid_payload',
                message: "'temperature' must be between 0 and 2.",
                supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
            },
        };
    }
    if (typeof record.top_p === 'number' && (record.top_p < 0 || record.top_p > 1)) {
        return {
            ok: false,
            status: 400,
            error: {
                type: 'invalid_request_error',
                code: 'invalid_payload',
                message: "'top_p' must be between 0 and 1.",
                supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
            },
        };
    }
    if (typeof record.max_tokens === 'number' && record.max_tokens < 1) {
        return {
            ok: false,
            status: 400,
            error: {
                type: 'invalid_request_error',
                code: 'invalid_payload',
                message: "'max_tokens' must be >= 1.",
                supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
            },
        };
    }
    if (Array.isArray(record.stop)) {
        for (let i = 0; i < record.stop.length; i++) {
            if (typeof record.stop[i] !== 'string') {
                return {
                    ok: false,
                    status: 400,
                    error: {
                        type: 'invalid_request_error',
                        code: 'invalid_payload',
                        message: `stop[${i}] must be a string.`,
                        supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                    },
                };
            }
        }
    }
    let validatedTools;
    if (record.tools !== undefined) {
        const toolsCheck = validateToolsDefinitions(record.tools);
        if (!toolsCheck.ok)
            return toolsCheck;
        validatedTools = toolsCheck.tools;
    }
    if (record.tool_choice !== undefined) {
        if (typeof record.tool_choice === 'string') {
            if (!ALLOWED_TOOL_CHOICES.has(record.tool_choice)) {
                return {
                    ok: false,
                    status: 400,
                    error: {
                        type: 'invalid_request_error',
                        code: 'invalid_payload',
                        message: "'tool_choice' string must be 'none', 'auto', or 'required'.",
                        supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                    },
                };
            }
        }
        else if (typeof record.tool_choice === 'object' && record.tool_choice !== null && !Array.isArray(record.tool_choice)) {
            if (record.tool_choice.type !== 'function' ||
                typeof record.tool_choice.function?.name !== 'string' ||
                !record.tool_choice.function.name.trim()) {
                return {
                    ok: false,
                    status: 400,
                    error: {
                        type: 'invalid_request_error',
                        code: 'invalid_payload',
                        message: "'tool_choice' object must be { type: 'function', function: { name } }.",
                        supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                    },
                };
            }
        }
        else {
            return {
                ok: false,
                status: 400,
                error: {
                    type: 'invalid_request_error',
                    code: 'invalid_payload',
                    message: "'tool_choice' must be 'none', 'auto', 'required', or { type: 'function', function: { name } }.",
                    supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
                },
            };
        }
    }
    if (record.parallel_tool_calls !== undefined && typeof record.parallel_tool_calls !== 'boolean') {
        return {
            ok: false,
            status: 400,
            error: {
                type: 'invalid_request_error',
                code: 'invalid_payload',
                message: "'parallel_tool_calls' must be a boolean.",
                supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
            },
        };
    }
    if (record.reasoning_effort !== undefined &&
        (typeof record.reasoning_effort !== 'string' || !ALLOWED_REASONING_EFFORTS.has(record.reasoning_effort))) {
        return {
            ok: false,
            status: 400,
            error: {
                type: 'invalid_request_error',
                code: 'invalid_payload',
                message: "'reasoning_effort' must be 'low', 'medium', or 'high'.",
                supportedFields: SUPPORTED_CHAT_COMPLETION_FIELDS,
            },
        };
    }
    return {
        ok: true,
        data: {
            ...(typeof record.model === 'string' ? { model: record.model } : {}),
            messages: validatedMessages,
            ...(typeof record.temperature === 'number' ? { temperature: record.temperature } : {}),
            ...(typeof record.max_tokens === 'number' ? { max_tokens: record.max_tokens } : {}),
            ...(typeof record.max_completion_tokens === 'number'
                ? { max_completion_tokens: record.max_completion_tokens }
                : {}),
            ...(typeof record.top_p === 'number' ? { top_p: record.top_p } : {}),
            ...(typeof record.stop === 'string' || Array.isArray(record.stop)
                ? { stop: record.stop }
                : {}),
            ...(typeof record.stream === 'boolean' ? { stream: record.stream } : {}),
            ...(validatedStreamOptions !== undefined ? { stream_options: validatedStreamOptions } : {}),
            ...(typeof record.store === 'boolean' ? { store: record.store } : {}),
            ...(record.response_format !== undefined
                ? {
                    response_format: {
                        type: record.response_format.type,
                    },
                }
                : {}),
            ...(validatedTools !== undefined ? { tools: validatedTools } : {}),
            ...(record.tool_choice !== undefined ? { tool_choice: record.tool_choice } : {}),
            ...(typeof record.parallel_tool_calls === 'boolean'
                ? { parallel_tool_calls: record.parallel_tool_calls }
                : {}),
            ...(typeof record.reasoning_effort === 'string'
                ? { reasoning_effort: record.reasoning_effort }
                : {}),
        },
    };
}
