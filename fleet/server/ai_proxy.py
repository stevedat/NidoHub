"""Centralized Organization AI Proxy (`nidoai-org-proxy`) with atomic quota reservation & live Exam Mode."""

from __future__ import annotations

import datetime
import json
import os
import urllib.error
import urllib.request
import uuid
from typing import Any

from auth import ServerSigner
from db import FleetDB, now_iso

DEFAULT_MAX_MESSAGES = 32
DEFAULT_MAX_PROMPT_CHARS = 16_000
DEFAULT_MAX_COMPLETION_TOKENS = 1024


def _estimate_tokens(chars: int) -> int:
    return max(1, (max(0, chars) + 3) // 4)


def _estimate_cost_microusd(prompt_tokens: int, completion_tokens: int) -> int:
    # Conservative reference rate ($0.50 / 1M input tokens, $1.50 / 1M output tokens)
    return int((prompt_tokens * 500 + completion_tokens * 1500) // 1000)


class OrgAiProxy:
    """OpenAI-compatible AI Proxy keeping upstream API keys exclusively on the server."""

    def __init__(self, db: FleetDB, signer: ServerSigner) -> None:
        self.db = db
        self.signer = signer

    def _resolve_upstream(self) -> tuple[str, str]:
        url = (os.environ.get("NIDO_ORG_AI_UPSTREAM_URL") or "").strip().rstrip("/")
        key = (os.environ.get("NIDO_ORG_AI_UPSTREAM_KEY") or "").strip()
        return url, key

    def authenticate_device(self, auth_header: str) -> tuple[dict[str, Any] | None, tuple[int, dict[str, Any]] | None]:
        raw = auth_header.strip()
        if not raw.lower().startswith("bearer "):
            return None, (401, {"error": {"code": "missing_token", "message": "Missing AI session token."}})
        token = raw[7:].strip()
        claims = self.signer.verify_ai_session_token(token)
        if not claims:
            return None, (401, {"error": {"code": "invalid_token", "message": "Invalid or expired AI session token."}})

        dev = self.db.query_one("SELECT * FROM devices WHERE id = ?", (claims["device_id"],))
        if not dev:
            return None, (401, {"error": {"code": "unknown_device", "message": "Device no longer enrolled."}})

        grp = self.db.query_one("SELECT * FROM groups WHERE id = ?", (dev["group_id"],))
        if not grp:
            return None, (403, {"error": {"code": "group_missing", "message": "Device group missing."}})

        pol = json.loads(grp["policy_json"])
        if grp["exam_mode_active"] or (pol.get("examMode") or {}).get("active"):
            return None, (403, {"error": {"code": "exam_mode_active", "message": "Exam Mode is active; AI access denied."}})

        ai_cfg = pol.get("ai") or {}
        if str(ai_cfg.get("mode") or "disabled") != "managed-proxy":
            return None, (403, {"error": {"code": "ai_disabled_by_policy", "message": "AI is disabled or not using managed proxy."}})

        return {"claims": claims, "device": dev, "group": grp, "policy": pol, "ai": ai_cfg}, None

    def handle_models(self, auth_header: str) -> tuple[int, dict[str, Any]]:
        ctx, err = self.authenticate_device(auth_header)
        if err:
            return err
        assert ctx is not None
        model_id = str(ctx["ai"].get("defaultModel") or "nido-edu-default")
        return 200, {
            "object": "list",
            "data": [{"id": model_id, "object": "model", "owned_by": ctx["device"]["org_id"]}],
        }

    def handle_chat_completions(
        self,
        auth_header: str,
        body: dict[str, Any],
        local_user: str = "",
    ) -> tuple[int, dict[str, Any]]:
        ctx, err = self.authenticate_device(auth_header)
        if err:
            return err
        assert ctx is not None

        dev = ctx["device"]
        grp = ctx["group"]
        ai_cfg = ctx["ai"]

        messages = body.get("messages")
        if not isinstance(messages, list) or not messages:
            return 400, {"error": {"code": "invalid_request", "message": "messages array is required."}}
        if len(messages) > DEFAULT_MAX_MESSAGES:
            return 413, {"error": {"code": "payload_too_large", "message": f"Too many messages (max {DEFAULT_MAX_MESSAGES})."}}

        max_prompt_chars = int(ai_cfg.get("maxPromptChars") or DEFAULT_MAX_PROMPT_CHARS)
        prompt_text = " ".join(str(m.get("content") or "") for m in messages if isinstance(m, dict))
        if len(prompt_text) > max_prompt_chars:
            self._insert_log(
                dev["org_id"], grp["id"], dev["id"], local_user,
                str(body.get("model") or ""), "payload_too_large", len(prompt_text),
            )
            return 413, {"error": {"code": "payload_too_large", "message": f"Prompt exceeds {max_prompt_chars} characters."}}

        blocked = [str(t).strip().lower() for t in (ai_cfg.get("blockedTerms") or []) if str(t).strip()]
        low_prompt = prompt_text.lower()
        for term in blocked:
            if term in low_prompt:
                self._insert_log(
                    dev["org_id"], grp["id"], dev["id"], local_user,
                    str(body.get("model") or ""), "blocked_term", len(prompt_text),
                )
                return 403, {"error": {"code": "blocked_content", "message": "Prompt contains restricted curriculum/exam term."}}

        max_comp_cap = int(ai_cfg.get("maxCompletionTokens") or DEFAULT_MAX_COMPLETION_TOKENS)
        try:
            req_max_tok = int(body.get("max_tokens") or max_comp_cap)
        except (TypeError, ValueError):
            req_max_tok = max_comp_cap
        clamped_max_tokens = max(1, min(req_max_tok, max_comp_cap))

        model_id = str(body.get("model") or ai_cfg.get("defaultModel") or "nido-edu-default")
        est_prompt_toks = _estimate_tokens(len(prompt_text))
        est_total_toks = est_prompt_toks + clamped_max_tokens
        est_cost = _estimate_cost_microusd(est_prompt_toks, clamped_max_tokens)

        upstream_url, upstream_key = self._resolve_upstream()
        if not upstream_url:
            return 503, {"error": {"code": "upstream_unconfigured", "message": "NIDO_ORG_AI_UPSTREAM_URL is not configured on Fleet Server."}}

        # Atomic reservation inside BEGIN IMMEDIATE transaction (prevents concurrent race bypass)
        now = datetime.datetime.now(datetime.timezone.utc)
        min_ago = (now - datetime.timedelta(minutes=1)).isoformat()
        hour_ago = (now - datetime.timedelta(hours=1)).isoformat()
        day_ago = (now - datetime.timedelta(hours=24)).isoformat()

        per_min_cap = int(ai_cfg.get("perMinuteDeviceQuota") or 0)
        hourly_cap = int(ai_cfg.get("hourlyDeviceQuota") or 0)
        daily_cap = int(ai_cfg.get("dailyDeviceQuota") or 0)
        daily_tok_cap = int(ai_cfg.get("dailyTokenQuota") or 0)
        daily_cost_cap = int(ai_cfg.get("dailyCostMicroUsdQuota") or 0)

        reservation_id = f"aiu_{uuid.uuid4().hex[:12]}"
        with self.db.tx() as conn:
            fresh_grp = conn.execute("SELECT exam_mode_active, policy_json FROM groups WHERE id = ?", (grp["id"],)).fetchone()
            if not fresh_grp or fresh_grp["exam_mode_active"]:
                return 403, {"error": {"code": "exam_mode_active", "message": "Exam Mode is active; AI access denied."}}

            if per_min_cap > 0:
                cnt_m = conn.execute(
                    "SELECT COUNT(*) AS c FROM ai_usage_logs WHERE device_id = ? AND status IN ('ok', 'reserved') AND created_at >= ?",
                    (dev["id"], min_ago),
                ).fetchone()["c"]
                if int(cnt_m) >= per_min_cap:
                    conn.execute(
                        "INSERT INTO ai_usage_logs (id, org_id, group_id, device_id, local_user, model, status, prompt_chars, created_at) VALUES (?, ?, ?, ?, ?, ?, 'quota_minute', ?, ?)",
                        (reservation_id, dev["org_id"], grp["id"], dev["id"], local_user, model_id, len(prompt_text), now_iso()),
                    )
                    return 429, {"error": {"code": "quota_exceeded", "message": f"Per-minute burst limit ({per_min_cap}) reached."}}

            if hourly_cap > 0:
                cnt_h = conn.execute(
                    "SELECT COUNT(*) AS c FROM ai_usage_logs WHERE device_id = ? AND status IN ('ok', 'reserved') AND created_at >= ?",
                    (dev["id"], hour_ago),
                ).fetchone()["c"]
                if int(cnt_h) >= hourly_cap:
                    conn.execute(
                        "INSERT INTO ai_usage_logs (id, org_id, group_id, device_id, local_user, model, status, prompt_chars, created_at) VALUES (?, ?, ?, ?, ?, ?, 'quota_hourly', ?, ?)",
                        (reservation_id, dev["org_id"], grp["id"], dev["id"], local_user, model_id, len(prompt_text), now_iso()),
                    )
                    return 429, {"error": {"code": "quota_exceeded", "message": f"Hourly device quota ({hourly_cap}) reached."}}

            day_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS reqs,
                    COALESCE(SUM(CASE WHEN status = 'ok' THEN total_tokens ELSE reserved_tokens END), 0) AS toks,
                    COALESCE(SUM(estimated_cost_microusd), 0) AS cost
                FROM ai_usage_logs
                WHERE device_id = ? AND status IN ('ok', 'reserved') AND created_at >= ?
                """,
                (dev["id"], day_ago),
            ).fetchone()

            if daily_cap > 0 and int(day_row["reqs"]) >= daily_cap:
                conn.execute(
                    "INSERT INTO ai_usage_logs (id, org_id, group_id, device_id, local_user, model, status, prompt_chars, created_at) VALUES (?, ?, ?, ?, ?, ?, 'quota_daily', ?, ?)",
                    (reservation_id, dev["org_id"], grp["id"], dev["id"], local_user, model_id, len(prompt_text), now_iso()),
                )
                return 429, {"error": {"code": "quota_exceeded", "message": f"Daily device quota ({daily_cap}) reached."}}

            if daily_tok_cap > 0 and int(day_row["toks"]) + est_prompt_toks > daily_tok_cap:
                conn.execute(
                    "INSERT INTO ai_usage_logs (id, org_id, group_id, device_id, local_user, model, status, prompt_chars, created_at) VALUES (?, ?, ?, ?, ?, ?, 'quota_tokens', ?, ?)",
                    (reservation_id, dev["org_id"], grp["id"], dev["id"], local_user, model_id, len(prompt_text), now_iso()),
                )
                return 429, {"error": {"code": "quota_exceeded", "message": f"Daily token quota ({daily_tok_cap}) reached."}}

            if daily_cost_cap > 0 and int(day_row["cost"]) + est_cost > daily_cost_cap:
                conn.execute(
                    "INSERT INTO ai_usage_logs (id, org_id, group_id, device_id, local_user, model, status, prompt_chars, created_at) VALUES (?, ?, ?, ?, ?, ?, 'quota_cost', ?, ?)",
                    (reservation_id, dev["org_id"], grp["id"], dev["id"], local_user, model_id, len(prompt_text), now_iso()),
                )
                return 429, {"error": {"code": "quota_exceeded", "message": "Daily budget quota reached."}}

            conn.execute(
                """
                INSERT INTO ai_usage_logs
                    (id, org_id, group_id, device_id, local_user, model, status, prompt_chars, reserved_tokens, estimated_cost_microusd, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 'reserved', ?, ?, ?, ?)
                """,
                (reservation_id, dev["org_id"], grp["id"], dev["id"], local_user, model_id, len(prompt_text), est_total_toks, est_cost, now_iso()),
            )

        sys_prompt = str(ai_cfg.get("systemPrompt") or "").strip()
        forwarded_messages = list(messages)
        if sys_prompt:
            forwarded_messages = [{"role": "system", "content": sys_prompt}, *forwarded_messages]

        fwd_payload = dict(body, model=model_id, messages=forwarded_messages, max_tokens=clamped_max_tokens, stream=False)
        req_bytes = json.dumps(fwd_payload, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if upstream_key:
            headers["Authorization"] = f"Bearer {upstream_key}"

        target = upstream_url if upstream_url.endswith("/chat/completions") else f"{upstream_url}/chat/completions"
        req = urllib.request.Request(target, data=req_bytes, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=30.0) as resp:
                resp_json = json.loads(resp.read().decode("utf-8"))
                usage = resp_json.get("usage") if isinstance(resp_json.get("usage"), dict) else {}
                p_tok = int(usage.get("prompt_tokens") or est_prompt_toks)
                c_tok = int(usage.get("completion_tokens") or _estimate_tokens(len(json.dumps(resp_json.get("choices") or []))))
                t_tok = int(usage.get("total_tokens") or (p_tok + c_tok))
                cost_u = _estimate_cost_microusd(p_tok, c_tok)
                self._settle_reservation(reservation_id, "ok", p_tok, c_tok, t_tok, cost_u)
                return 200, resp_json
        except urllib.error.HTTPError as exc:
            err_txt = exc.read().decode("utf-8", errors="replace")
            self._settle_reservation(reservation_id, f"upstream_{exc.code}", 0, 0, 0, 0)
            return exc.code, {"error": {"code": "upstream_error", "message": err_txt[:400]}}
        except Exception as exc:
            self._settle_reservation(reservation_id, "upstream_unreachable", 0, 0, 0, 0)
            return 502, {"error": {"code": "upstream_unreachable", "message": str(exc)}}

    def _settle_reservation(
        self,
        res_id: str,
        status: str,
        prompt_tokens: int,
        completion_tokens: int,
        total_tokens: int,
        cost_microusd: int,
    ) -> None:
        with self.db.tx() as conn:
            conn.execute(
                """
                UPDATE ai_usage_logs
                SET status = ?, prompt_tokens = ?, completion_tokens = ?, total_tokens = ?, reserved_tokens = 0, estimated_cost_microusd = ?
                WHERE id = ?
                """,
                (status, prompt_tokens, completion_tokens, total_tokens, cost_microusd, res_id),
            )

    def _insert_log(
        self,
        org_id: str,
        group_id: str,
        device_id: str,
        local_user: str,
        model: str,
        status: str,
        prompt_chars: int,
    ) -> None:
        with self.db.tx() as conn:
            conn.execute(
                """
                INSERT INTO ai_usage_logs (id, org_id, group_id, device_id, local_user, model, status, prompt_chars, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (f"aiu_{uuid.uuid4().hex[:12]}", org_id, group_id, device_id, local_user, model, status, prompt_chars, now_iso()),
            )
