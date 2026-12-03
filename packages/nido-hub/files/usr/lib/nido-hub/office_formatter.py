#!/usr/bin/env python3
"""Zero-dependency Office formatting, unwrapping, and NidoOffice CLI op-builder for NidoHub."""

from __future__ import annotations

import html
import math
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import markdown_render
from i18n import is_en

_VN_DOC_DIACRITIC_RE = re.compile(
    r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ"
    r"ÀÁẠẢÃÂẦẤẬẨẪĂẰẮẶẲẴÈÉẸẺẼÊỀẾỆỂỄÌÍỊỈĨÒÓỌỎÕÔỒỐỘỔỖƠỜỚỢỞỠÙÚỤỦŨƯỪỨỰỬỮỲÝỴỶỸĐ]"
)


def _doc_is_en(hint_text: str = "") -> bool:
    """Return True when generated office structure labels should use English."""
    if hint_text and _VN_DOC_DIACRITIC_RE.search(hint_text):
        return False
    return is_en()


def _dtx(vi: str, en: str, hint_text: str = "") -> str:
    """Select Vietnamese or English office document chrome text."""
    return en if _doc_is_en(hint_text) else vi


_GENERIC_TITLES = {
    "nidohub xlsx",
    "nidohub docx",
    "nidohub pptx",
    "nidohub spreadsheet",
    "nidohub presentation",
    "nidohub document",
    "tai lieu nidohub",
    "tài liệu nidohub",
    "bao cao",
    "báo cáo",
    "report",
    "tài liệu mới",
    "tai lieu moi",
    "new document",
    "bảng tính mới",
    "bang tinh moi",
    "new spreadsheet",
    "tiêu đề ngắn",
    "tieu de ngan",
    "tiêu đề phù hợp yêu cầu",
    "title",
    "document",
    "spreadsheet",
    "presentation",
    "cuộc trò chuyện mới",
    "new conversation",
}

_PLACEHOLDER_HEADER_RE = re.compile(
    r"^(?:cột|cot|column|col|header|tiêu\s*đề)\s*[a-z0-9]+$",
    re.IGNORECASE,
)
_CURRENCY_HEADER_RE = re.compile(
    r"(?:tiền|chi\s*tiêu|chi\s*phí|giá|doanh\s*thu|lương|ngân\s*sách|tổng|thu\s*nhập|vnđ|vnd|đồng|₫|cost|price|amount|budget|revenue|fee|expense)",
    re.IGNORECASE,
)
_NO_SUM_HEADER_RE = re.compile(
    r"^(?:stt|#|no\.?|mã|ma|id|năm|nam|year|tháng|thang|ngày|ngay|date|sđt|điện\s*thoại|phone|tỷ\s*lệ|ty\s*le|%|phần\s*trăm|đơn\s*giá|don\s*gia)$",
    re.IGNORECASE,
)
_STT_HEADER_RE = re.compile(r"^(?:stt|#|no\.?)$", re.IGNORECASE)
_YEAR_HEADER_RE = re.compile(r"^(?:năm|nam|year)$", re.IGNORECASE)
_ID_HEADER_RE = re.compile(r"^(?:mã|ma|id|sđt|điện\s*thoại|phone|code)\b", re.IGNORECASE)
_TOTAL_ROW_RE = re.compile(
    r"^(?:tổng|tổng\s+cộng|tổng\s+kết|cộng|total|sum|grand\s+total)\b",
    re.IGNORECASE,
)

_LEADING_ZERO_RE = re.compile(r"^0\d+$")
_DATE_RE = re.compile(r"^(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4})$")
_VND_SUFFIX_RE = re.compile(r"^(.+?)\s*(?:₫|vnđ|vnd|đồng|đ)\s*$", re.IGNORECASE)
_USD_PREFIX_RE = re.compile(r"^\$\s*(.+)$")
_USD_SUFFIX_RE = re.compile(r"^(.+?)\s*usd\s*$", re.IGNORECASE)
_PERCENT_RE = re.compile(r"^(.+?)\s*%$")
_GROUPED_DOT_RE = re.compile(r"^-?\d{1,3}(?:\.\d{3})+$")
_GROUPED_COMMA_RE = re.compile(r"^-?\d{1,3}(?:,\d{3})+$")
_GROUPED_DOT_DEC_RE = re.compile(r"^-?\d{1,3}(?:\.\d{3})+,\d+$")
_GROUPED_COMMA_DEC_RE = re.compile(r"^-?\d{1,3}(?:,\d{3})+\.\d+$")
_PLAIN_INT_RE = re.compile(r"^-?\d+$")
_PLAIN_DEC_RE = re.compile(r"^-?\d+[.,]\d+$")

_WRAPPER_FENCE_OPEN_RE = re.compile(
    r"^```(?:markdown|md|text|txt|csv|tsv|table)[ \t]*\n",
    re.IGNORECASE,
)
_BOILERPLATE_LEAD_RE = re.compile(
    r"^(?:Dữ liệu bảng dưới dạng Markdown chuẩn|Dưới đây là (?:bảng|nội dung|tệp|file)(?: dữ liệu)?(?: dưới dạng Markdown)?|Bảng dữ liệu(?: dưới dạng Markdown)?|Here (?:is|are) (?:the )?(?:table|data|content|file)(?: in Markdown)?|Markdown table)\s*:?\s*\n+",
    re.IGNORECASE,
)
_KEY_VAL_LINE_RE = re.compile(
    r"^(?:[-*•]\s+|\d+[.)]\s+)?([^:\n]{2,50}):\s+(.+)$"
)
_URL_LINE_RE = re.compile(r"^\s*(?:https?|ftp)://", re.IGNORECASE)
_PIPE_SEP_RE = re.compile(r"^\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-{0,}:?\s*$")

_RICH_CAPABILITIES_CACHE: dict[tuple[str, int], bool] = {}


def _col_letter(index: int) -> str:
    """Convert 0-based column index to Excel column letters (0 -> 'A')."""
    n = index + 1
    parts: list[str] = []
    while n > 0:
        n, rem = divmod(n - 1, 26)
        parts.append(chr(65 + rem))
    return "".join(reversed(parts))


def _strip_inline_markdown(text: str) -> str:
    """Strip Markdown inline formatting markers cleanly via markdown_render."""
    raw = (text or "").strip()
    if not raw:
        return ""
    spans = markdown_render.parse_inline_spans(raw)
    cleaned = "".join(s for _, s in spans).strip()
    return re.sub(r"[*_`]+", "", cleaned).strip() if not cleaned else cleaned


def _is_generic_title(title: str) -> bool:
    s = (title or "").strip().lower()
    return not s or s in _GENERIC_TITLES


def _parse_number_token(token: str) -> int | float | None:
    """Parse plain or thousands-grouped integer/decimal tokens cleanly."""
    s = (token or "").strip().replace(" ", "")
    if not s or _LEADING_ZERO_RE.match(s) or _DATE_RE.match(s):
        return None
    try:
        if _GROUPED_DOT_RE.match(s):
            return int(s.replace(".", ""))
        if _GROUPED_COMMA_RE.match(s):
            return int(s.replace(",", ""))
        if _GROUPED_DOT_DEC_RE.match(s):
            return float(s.replace(".", "").replace(",", "."))
        if _GROUPED_COMMA_DEC_RE.match(s):
            return float(s.replace(",", ""))
        if _PLAIN_INT_RE.match(s):
            return int(s)
        if _PLAIN_DEC_RE.match(s):
            return float(s.replace(",", "."))
    except ValueError:
        return None
    return None


_LITERAL_ESC_RE = re.compile(r"(?:\\+[nrt])+")
_PROMPT_PREFIX_RE = re.compile(
    r"^(?:(?:hãy|vui\s+lòng|please)\s+)?(?:giúp\s+(?:tôi|mình)\s+|help\s+me\s+)?"
    r"(?:tạo|xuất|lập|viết|soạn|làm|chuyển\s+thành|create|export|generate|make|build|write)\s+"
    r"(?:cho\s+(?:tôi|mình)\s+|for\s+me\s+)?(?:1\s+|một\s+|a\s+|an\s+)?"
    r"(?:file|tệp|tài\s+liệu|văn\s+bản|bài\s+trình\s+chiếu|bài\s+thuyết\s+trình|document|spreadsheet|deck|presentation|slide|slides)?\s*"
    r"(?:excel|word|powerpoint|pptx|ppt|slide|slides|xlsx|docx|pdf)?\s*(?:về|cho|about|for|on)?\s*",
    re.IGNORECASE,
)
_PROMPT_SUFFIX_RE = re.compile(
    r"\s*(?:,?\s*(?:gồm|với)\s+\d+\s+(?:hạng\s+mục|mục|dòng|bảng)\s*(?:mẫu)?|"
    r",?\s*(?:và|rồi)\s+mở(?:\s+(?:nó|file|tệp))?(?:\s+(?:trong|bằng))?\s+nidooffice|"
    r",?\s*mở(?:\s+(?:trong|bằng))?\s+nidooffice|"
    r",?\s*(?:and\s+)?open(?:\s+(?:it|file))?(?:\s+(?:in|with))?\s+nidooffice|"
    r"\s+(?:bằng|with|in)\s+nidooffice)\b.*$",
    re.IGNORECASE,
)
_REC_GROUP_HDR_RE = re.compile(
    r"^(?:[-*•]\s+|\d+[.)]\s+|#{1,4}\s+)?\*{0,2}([^:\n*]{1,60}?)\*{0,2}\s*:\s*\*{0,2}\s*$"
)
_REC_FIELD_RE = re.compile(
    r"^[ \t]*(?:[-*•]\s+)?\*{0,2}([^:\n*]{1,40}?)\*{0,2}\s*:\*{0,2}[ \t]*(.*)$"
)
_REC_GENERIC_HDR_RE = re.compile(r"^(?:bảng|bang|mẫu|mau|table|item|mục|muc|record|row)\s*\d*$", re.IGNORECASE)
_OUTRO_LINE_RE = re.compile(
    r"^(?:Tương tự,\s*bạn có thể|Nếu bạn cần|Bạn có muốn|Hy vọng|Hãy cho tôi biết|Cho tôi biết nếu|Bạn có thể chia sẻ thêm|Similarly,\s*you can|If you need|Would you like|Hope this|Let me know|Feel free to)\b",
    re.IGNORECASE,
)
_LEAD_IN_LINE_RE = re.compile(
    r"^(?:Chắc chắn rồi|Dưới đây là|Sau đây là|Tôi đã tạo|Sure(?: thing)?|Certainly|Here (?:is|are)|I(?:'ve| have) created)\b[^.\n]{0,120}:\s*$",
    re.IGNORECASE,
)


def _clean_cell_text(text: str) -> str:
    raw = str(text or "")
    raw = _LITERAL_ESC_RE.sub(" ", raw)
    return _strip_inline_markdown(raw)


def coerce_cell_value(raw: str, col_hint: str = "") -> tuple[Any, str]:
    """Coerce raw cell string into a typed spreadsheet value and semantic kind."""
    s = _clean_cell_text(str(raw or ""))
    if not s or s in {"—", "–"}:
        return "", "text"

    hint = (col_hint or "").strip()
    if hint and _ID_HEADER_RE.match(hint):
        return s, "text"
    if _LEADING_ZERO_RE.match(s) or _DATE_RE.match(s):
        return s, "text"

    m_vnd = _VND_SUFFIX_RE.match(s)
    if m_vnd:
        num = _parse_number_token(m_vnd.group(1))
        if num is not None:
            return num, "currency_vnd"

    m_usd_pre = _USD_PREFIX_RE.match(s)
    if m_usd_pre:
        num = _parse_number_token(m_usd_pre.group(1))
        if num is not None:
            return num, "currency_usd"

    m_usd_suf = _USD_SUFFIX_RE.match(s)
    if m_usd_suf:
        num = _parse_number_token(m_usd_suf.group(1))
        if num is not None:
            return num, "currency_usd"

    m_pct = _PERCENT_RE.match(s)
    if m_pct:
        num = _parse_number_token(m_pct.group(1))
        if num is not None:
            return float(num) / 100.0, "percent"

    if _GROUPED_DOT_RE.match(s) or _GROUPED_COMMA_RE.match(s):
        num = _parse_number_token(s)
        if num is not None:
            kind = "currency_vnd" if _CURRENCY_HEADER_RE.search(hint) else "int"
            return num, kind

    if _GROUPED_DOT_DEC_RE.match(s) or _GROUPED_COMMA_DEC_RE.match(s):
        num = _parse_number_token(s)
        if num is not None:
            kind = "currency_vnd" if _CURRENCY_HEADER_RE.search(hint) else "float"
            return num, kind

    if _PLAIN_INT_RE.match(s):
        val = int(s)
        if _STT_HEADER_RE.match(hint):
            return val, "stt"
        if _YEAR_HEADER_RE.match(hint) and 1900 <= val <= 2100:
            return val, "year"
        if _CURRENCY_HEADER_RE.search(hint):
            return val, "currency_vnd"
        return val, "int"

    if _PLAIN_DEC_RE.match(s):
        val_f = float(s.replace(",", "."))
        if math.isfinite(val_f):
            kind = "currency_vnd" if _CURRENCY_HEADER_RE.search(hint) else "float"
            return val_f, kind

    return s, "text"


def strip_placeholder_table_header(rows: list[list[str]]) -> list[list[str]]:
    """Drop synthetic 'Cột A | Cột B' headers when followed by a real non-numeric header row."""
    if len(rows) < 3:
        return rows
    first = [_strip_inline_markdown(c) for c in rows[0]]
    non_empty_first = [c for c in first if c]
    if not non_empty_first:
        return rows
    if not all(_PLACEHOLDER_HEADER_RE.match(c) for c in non_empty_first):
        return rows
    second = [_strip_inline_markdown(c) for c in rows[1]]
    if not any(second):
        return rows
    for cell in second:
        if cell and coerce_cell_value(cell)[1] != "text":
            return rows
    return rows[1:]


def _strip_placeholder_pipe_tables_in_text(text: str) -> str:
    """Remove placeholder header row ('| Cột A | Cột B |') inside inline Markdown pipe tables."""
    lines = text.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        cur = lines[i].strip()
        if markdown_render._is_pipe_row(cur) and not _PIPE_SEP_RE.match(cur):
            block_lines: list[str] = []
            j = i
            while j < len(lines) and markdown_render._is_pipe_row(lines[j].strip()):
                block_lines.append(lines[j])
                j += 1
            data_rows = [
                markdown_render._parse_pipe_cells(ln.strip())
                for ln in block_lines
                if not _PIPE_SEP_RE.match(ln.strip())
            ]
            cleaned_rows = strip_placeholder_table_header(data_rows)
            if len(cleaned_rows) < len(data_rows) and len(cleaned_rows) >= 2:
                width = max(len(r) for r in cleaned_rows)
                hdr = cleaned_rows[0] + [""] * (width - len(cleaned_rows[0]))
                out.append("| " + " | ".join(hdr) + " |")
                out.append("|" + "|".join(["---"] * width) + "|")
                for dr in cleaned_rows[1:]:
                    padded = dr + [""] * (width - len(dr))
                    out.append("| " + " | ".join(padded) + " |")
            else:
                out.extend(block_lines)
            i = j
            continue
        out.append(lines[i])
        i += 1
    return "\n".join(out)


def clean_markdown_table_boilerplate(text: str) -> str:
    """Strip outer wrapper fences, stray nido-action tags, lead-in boilerplate, and placeholder headers."""
    raw = (text or "").strip()
    if not raw:
        return ""

    raw = re.sub(r"```nido-action\b[^\n]*", "", raw, flags=re.IGNORECASE).strip()

    if _WRAPPER_FENCE_OPEN_RE.match(raw):
        raw = _WRAPPER_FENCE_OPEN_RE.sub("", raw, count=1).strip()
        raw = re.sub(r"\n?```\s*$", "", raw).strip()
    elif raw.startswith("```") and "\n" in raw:
        first_nl = raw.find("\n")
        if first_nl > 0 and raw[:first_nl].strip() == "```":
            candidate_inner = raw[first_nl + 1 :].strip()
            candidate_inner = re.sub(r"\n?```\s*$", "", candidate_inner).strip()
            if "```" not in candidate_inner:
                raw = candidate_inner

    if raw.count("```") % 2 == 1:
        raw = re.sub(r"\n?```\s*$", "", raw).strip()

    raw = _BOILERPLATE_LEAD_RE.sub("", raw).strip()
    raw = _strip_placeholder_pipe_tables_in_text(raw).strip()
    return raw


def extract_topic_from_user_prompt(prompt: str) -> str:
    """Extract a clean short document topic from a natural Vietnamese/English request."""
    raw = (prompt or "").strip()
    if not raw:
        return ""
    s = raw
    for _ in range(2):
        prev = s
        s = _PROMPT_PREFIX_RE.sub("", s).strip()
        s = _PROMPT_SUFFIX_RE.sub("", s).strip()
        if s == prev:
            break
    s = re.sub(r"\s+", " ", s).strip(" .,:;-–—\"'")
    if len(s) < 3 or _is_generic_title(s):
        return ""
    s = s[0].upper() + s[1:]
    return s[:70].rstrip(" .,:;-–—")


def _clean_literal_escapes_in_line(line: str) -> str:
    s = re.sub(r"(?<=[:|\s])(?:\\+[nrt])+(?=\s*$|\s*\|)", "", line)
    s = re.sub(r"(?:\\+[nrt])+$", "", s)
    s = re.sub(r"\s+\\+[nrt]\s+", " ", s)
    return s.rstrip()


def _clean_rec_value(val: str) -> str:
    s = _LITERAL_ESC_RE.sub(" ", val or "")
    return _strip_inline_markdown(s)


def extract_repeated_records_table(text: str) -> tuple[list[list[str]], tuple[int, int]] | None:
    """Pivot repeated bullet/heading Key: Value record groups into a normalized table."""
    lines = (text or "").splitlines()
    if len(lines) < 4:
        return None

    # Track which lines sit inside fenced code blocks so we never mutate code examples.
    in_code = [False] * len(lines)
    fence_open = False
    for idx, ln in enumerate(lines):
        if ln.strip().startswith("```"):
            in_code[idx] = True
            fence_open = not fence_open
        else:
            in_code[idx] = fence_open

    candidates: list[tuple[list[dict[str, Any]], int, int]] = []
    i = 0
    while i < len(lines):
        if in_code[i] or not lines[i].strip():
            i += 1
            continue

        records: list[dict[str, Any]] = []
        cur: dict[str, Any] | None = None
        run_start = i
        run_end = i
        j = i
        while j < len(lines):
            if in_code[j]:
                break
            raw = lines[j]
            st = raw.strip()
            if not st:
                j += 1
                continue
            if markdown_render._is_pipe_row(st):
                break

            m_hdr = _REC_GROUP_HDR_RE.match(st)
            raw_indent = len(raw) - len(raw.lstrip(" \t"))
            is_indented_empty_field = bool(
                m_hdr
                and raw_indent >= 2
                and not re.match(r"^[ \t]*(?:[-*•]\s+|\d+[.)]\s+|#{1,4}\s+)", raw)
                and cur is not None
                and cur["fields"]
            )
            if m_hdr and not is_indented_empty_field and not _LEAD_IN_LINE_RE.match(st):
                hdr_label = _clean_rec_value(m_hdr.group(1))
                if hdr_label and not _URL_LINE_RE.match(hdr_label):
                    if cur is not None and (cur["fields"] or cur["header"]):
                        records.append(cur)
                    cur = {"header": hdr_label, "fields": {}, "order": []}
                    if not records:
                        run_start = j
                    run_end = j
                    j += 1
                    continue

            m_fld = _REC_FIELD_RE.match(raw)
            if m_fld:
                raw_k = _clean_rec_value(m_fld.group(1))
                raw_v = m_fld.group(2).strip()
                if (
                    raw_k
                    and not _URL_LINE_RE.match(st)
                    and not _LEAD_IN_LINE_RE.match(st)
                    and not raw_v.lstrip().startswith("//")
                    and (raw_v or is_indented_empty_field)
                ):
                    val = _clean_rec_value(raw_v)
                    canon = raw_k.lower()
                    if cur is None:
                        cur = {"header": "", "fields": {}, "order": []}
                        run_start = j
                    elif canon in cur["fields"]:
                        records.append(cur)
                        cur = {"header": "", "fields": {}, "order": []}
                    cur["fields"][canon] = (raw_k, val)
                    cur["order"].append(canon)
                    run_end = j
                    j += 1
                    continue
            break

        if cur is not None and cur["fields"]:
            records.append(cur)

        valid_recs = [r for r in records if len(r["fields"]) >= 2]
        if len(valid_recs) >= 2:
            candidates.append((records, run_start, run_end))
            i = run_end + 1
        else:
            i += 1

    best_table: tuple[list[list[str]], tuple[int, int]] | None = None
    best_score = 0
    for records, run_start, run_end in candidates:
        recs = [r for r in records if len(r["fields"]) >= 2]
        if len(recs) < 2:
            continue
        key_counts: dict[str, int] = {}
        key_labels: dict[str, str] = {}
        key_order: list[str] = []
        for r in recs:
            for ck in r["order"]:
                lbl, _ = r["fields"][ck]
                key_counts[ck] = key_counts.get(ck, 0) + 1
                key_labels.setdefault(ck, lbl)
                if ck not in key_order:
                    key_order.append(ck)

        min_req = max(2, math.ceil(len(recs) * 0.5))
        kept_keys = [ck for ck in key_order if key_counts.get(ck, 0) >= min_req]
        if len(kept_keys) < 2:
            continue

        non_empty_hdrs = [r["header"] for r in recs if r["header"] and not _REC_GENERIC_HDR_RE.match(r["header"])]
        use_group_hdr = len(non_empty_hdrs) >= 2
        if use_group_hdr:
            # Drop redundant field column whose single non-empty value repeats identically across all rows.
            final_keys: list[str] = []
            dropped = 0
            for ck in kept_keys:
                vals = [r["fields"].get(ck, ("", ""))[1] for r in recs]
                non_empty_vals = {v.lower() for v in vals if v}
                if (
                    len(non_empty_vals) == 1
                    and len([v for v in vals if v]) == len(recs)
                    and (len(kept_keys) - dropped) > 2
                ):
                    dropped += 1
                    continue
                final_keys.append(ck)
            kept_keys = final_keys

        headers = ([_dtx("Danh mục", "Category", text)] if use_group_hdr else []) + [key_labels[ck] for ck in kept_keys]
        rows: list[list[str]] = [headers]
        for r in recs:
            row = ([r["header"]] if use_group_hdr else []) + [r["fields"].get(ck, ("", ""))[1] for ck in kept_keys]
            rows.append(row)
        score = len(recs) * len(headers)
        if score > best_score:
            best_score = score
            best_table = (rows, (run_start, run_end))

    return best_table


def _format_table_display_cell(raw_val: str, col_header: str) -> str:
    s = _clean_rec_value(raw_val)
    if not s:
        return "—"
    if _CURRENCY_HEADER_RE.search(col_header or ""):
        num, kind = coerce_cell_value(s, col_header)
        if kind == "currency_vnd" and isinstance(num, (int, float)):
            if isinstance(num, float) and not num.is_integer():
                formatted = f"{num:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
            else:
                formatted = f"{int(num):,}".replace(",", ".")
            return f"{formatted} ₫"
    return s


def _format_pipe_table_currency_in_text(text: str) -> str:
    """Format bare VND integer cells cleanly in existing pipe tables outside code fences."""
    lines = text.splitlines()
    out: list[str] = []
    i = 0
    fence_open = False
    while i < len(lines):
        st = lines[i].strip()
        if st.startswith("```"):
            fence_open = not fence_open
            out.append(lines[i])
            i += 1
            continue
        if not fence_open and markdown_render._is_pipe_row(st) and not _PIPE_SEP_RE.match(st):
            block_lines: list[str] = []
            j = i
            while j < len(lines) and markdown_render._is_pipe_row(lines[j].strip()):
                block_lines.append(lines[j])
                j += 1
            data_rows = [
                markdown_render._parse_pipe_cells(ln.strip())
                for ln in block_lines
                if not _PIPE_SEP_RE.match(ln.strip())
            ]
            if len(data_rows) >= 2:
                hdrs = data_rows[0]
                width = max(len(r) for r in data_rows)
                currency_cols = {
                    c for c, h in enumerate(hdrs) if _CURRENCY_HEADER_RE.search(_strip_inline_markdown(h))
                }
                if currency_cols:
                    out.append(block_lines[0])
                    out.append("|" + "|".join(["---"] * width) + "|")
                    for dr in data_rows[1:]:
                        formatted_row: list[str] = []
                        for c in range(width):
                            cell = dr[c] if c < len(dr) else ""
                            if c in currency_cols and cell.strip():
                                plain_c = _clean_rec_value(cell)
                                if _PLAIN_INT_RE.match(plain_c) or _GROUPED_DOT_RE.match(plain_c) or _GROUPED_COMMA_RE.match(plain_c):
                                    formatted_row.append(_format_table_display_cell(plain_c, hdrs[c]))
                                else:
                                    formatted_row.append(cell)
                            else:
                                formatted_row.append(cell)
                        out.append("| " + " | ".join(formatted_row) + " |")
                    i = j
                    continue
            out.extend(block_lines)
            i = j
            continue
        out.append(lines[i])
        i += 1
    return "\n".join(out)


def normalize_assistant_markdown(text: str, convert_records: bool = True) -> str:
    """Clean wrapper fences, stray literal escapes, placeholder headers, and repeated Key: Value cards."""
    raw = (text or "").strip()
    if not raw:
        return ""

    if _WRAPPER_FENCE_OPEN_RE.match(raw):
        raw = _WRAPPER_FENCE_OPEN_RE.sub("", raw, count=1).strip()
        if raw.count("```") == 1:
            raw = re.sub(r"(?m)^[ \t]*```[ \t]*$", "", raw, count=1).strip()
        elif raw.count("```") % 2 == 1 and re.search(r"\n?```\s*$", raw):
            raw = re.sub(r"\n?```\s*$", "", raw).strip()
    elif raw.count("```") % 2 == 1 and re.match(r"^```[ \t]*\n", raw):
        raw = re.sub(r"^```[ \t]*\n", "", raw, count=1).strip()

    lines = raw.splitlines()
    out_lines: list[str] = []
    fence_open = False
    for ln in lines:
        if ln.strip().startswith("```"):
            fence_open = not fence_open
            out_lines.append(ln)
        elif fence_open:
            out_lines.append(ln)
        else:
            out_lines.append(_clean_literal_escapes_in_line(ln))

    cleaned = "\n".join(out_lines)
    cleaned = _strip_placeholder_pipe_tables_in_text(cleaned).strip()
    cleaned = _format_pipe_table_currency_in_text(cleaned).strip()

    if convert_records:
        blocks = markdown_render.parse_markdown_blocks(cleaned)
        has_table = any(b.get("type") == "table" for b in blocks)
        if not has_table:
            extracted = extract_repeated_records_table(cleaned)
            if extracted is not None:
                rows, (start_idx, end_idx) = extracted
                hdrs = rows[0]
                disp_rows = [hdrs] + [
                    [_format_table_display_cell(r[c] if c < len(r) else "", hdrs[c]) for c in range(len(hdrs))]
                    for r in rows[1:]
                ]
                tbl_lines = [
                    "| " + " | ".join(hdrs) + " |",
                    "|" + "|".join(["---"] * len(hdrs)) + "|",
                ]
                for dr in disp_rows[1:]:
                    tbl_lines.append("| " + " | ".join(dr) + " |")
                src_lines = cleaned.splitlines()
                merged = src_lines[:start_idx] + tbl_lines + src_lines[end_idx + 1 :]
                cleaned = "\n".join(merged)

    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned


def clean_office_document_body(text: str) -> str:
    """Remove chat-only status lines, conversational filler, and stray escapes from Office body."""
    raw = clean_markdown_table_boilerplate(text)
    if not raw:
        return ""
    raw = normalize_assistant_markdown(raw, convert_records=False)

    # Strip NidoHub's own status / error lines appended in chat bubbles
    kept_lines: list[str] = []
    for ln in raw.splitlines():
        st = ln.strip()
        if re.match(r"^Đã tạo tệp\s+.*$", st) or re.match(r"^⚠️\s+_.*_$", st):
            continue
        kept_lines.append(ln)

    # Trim up to 3 trailing conversational outro lines if enough content remains before them
    for _ in range(3):
        while kept_lines and not kept_lines[-1].strip():
            kept_lines.pop()
        if len(kept_lines) >= 3 and _OUTRO_LINE_RE.match(kept_lines[-1].strip()):
            kept_lines.pop()
        else:
            break

    while kept_lines and not kept_lines[0].strip():
        kept_lines.pop(0)

    if len(kept_lines) >= 2 and _LEAD_IN_LINE_RE.match(kept_lines[0].strip()):
        rest_txt = "\n".join(kept_lines[1:]).strip()
        if (
            any(b.get("type") in {"table", "heading"} for b in markdown_render.parse_markdown_blocks(rest_txt))
            or extract_repeated_records_table(rest_txt) is not None
        ):
            kept_lines.pop(0)

    res = "\n".join(kept_lines).strip()
    res = re.sub(r"\n{3,}", "\n\n", res)
    return res


def infer_document_title(
    body: str,
    explicit_title: str = "",
    recovered_title: str = "",
    fallback_title: str = "",
    doc_type: str = "docx",
) -> str:
    """Select the clearest document title across explicit, JSON-recovered, heading, fallback, and default."""
    if not _is_generic_title(explicit_title):
        return explicit_title.strip()[:80]
    if not _is_generic_title(recovered_title):
        return recovered_title.strip()[:80]
    for ln in (body or "").splitlines():
        m = re.match(r"^\s*#{1,2}\s+(.+)$", ln)
        if m:
            heading_txt = _strip_inline_markdown(m.group(1))
            if heading_txt and not _is_generic_title(heading_txt):
                return heading_txt[:80]
    if not _is_generic_title(fallback_title):
        return fallback_title.strip()[:80]
    low_t = (doc_type or "").lower()
    if low_t == "xlsx":
        return _dtx("Bảng tính NidoHub", "NidoHub Spreadsheet", body)
    if low_t == "pptx":
        return _dtx("Bản trình bày NidoHub", "NidoHub Presentation", body)
    return _dtx("Tài liệu NidoHub", "NidoHub Document", body)


def _extract_primary_raw_table(body: str) -> list[list[str]]:
    """Extract raw string grid from Markdown pipe tables, repeated records, Key: Value lines, TSV, or plain lines."""
    blocks = markdown_render.parse_markdown_blocks(body)
    tables = [b["rows"] for b in blocks if b.get("type") == "table" and b.get("rows")]
    if tables:
        best = max(tables, key=lambda r: len(r) * max((len(x) for x in r), default=0))
        cleaned = strip_placeholder_table_header(best)
        if cleaned:
            return cleaned

    rec_tbl = extract_repeated_records_table(body)
    if rec_tbl is not None:
        return rec_tbl[0]

    kv_rows: list[list[str]] = []
    for ln in body.splitlines():
        s = ln.strip()
        if not s or _URL_LINE_RE.match(s):
            continue
        m_kv = _KEY_VAL_LINE_RE.match(s)
        if m_kv and not m_kv.group(2).lstrip().startswith("//"):
            k_txt = _strip_inline_markdown(m_kv.group(1))
            v_txt = _strip_inline_markdown(m_kv.group(2))
            if k_txt and v_txt:
                kv_rows.append([k_txt, v_txt])
    if len(kv_rows) >= 2:
        return [[_dtx("Hạng mục", "Item", body), _dtx("Giá trị", "Value", body)], *kv_rows]

    non_empty = [ln.strip() for ln in body.splitlines() if ln.strip()]
    if len(non_empty) >= 2 and all("\t" in ln for ln in non_empty):
        tsv_rows = [[c.strip() for c in ln.split("\t")] for ln in non_empty]
        widths = {len(r) for r in tsv_rows}
        if len(widths) == 1 and next(iter(widths)) >= 2:
            return tsv_rows

    fallback_rows: list[list[str]] = [[_dtx("STT", "No.", body), _dtx("Nội dung", "Content", body)]]
    idx = 1
    for ln in non_empty:
        clean_ln = re.sub(r"^(?:#{1,4}\s+|[-*•]\s+|\d+[.)]\s+)", "", ln).strip()
        clean_ln = _strip_inline_markdown(clean_ln)
        if clean_ln:
            fallback_rows.append([str(idx), clean_ln])
            idx += 1
    if len(fallback_rows) == 1:
        fallback_rows.append(["1", ""])
    return fallback_rows


def _estimate_display_len(val: Any, kind: str) -> int:
    if val is None or val == "":
        return 0
    if kind == "currency_vnd" and isinstance(val, (int, float)):
        return len(f"{val:,.0f} ₫")
    if kind == "currency_usd" and isinstance(val, (int, float)):
        return len(f"${val:,.2f}")
    if kind == "percent" and isinstance(val, (int, float)):
        return len(f"{val * 100:.1f}%")
    if kind in {"int", "float"} and isinstance(val, (int, float)):
        return len(f"{val:,.2f}" if isinstance(val, float) else f"{val:,}")
    if isinstance(val, str) and val.startswith("=SUM("):
        return 14
    return len(str(val))


def _build_sheet_structure_from_grid(
    raw_grid: list[list[str]],
    title: str = "",
    sheet_name: str = "",
) -> dict[str, Any]:
    """Build typed spreadsheet rows, totals, widths, and layout metadata from a 2-D string grid."""
    if len(raw_grid) == 1:
        raw_grid = [*raw_grid, [""] * len(raw_grid[0])]

    col_count = max(max((len(r) for r in raw_grid), default=1), 1)
    grid_hint = " ".join([title or "", *(str(c) for r in raw_grid[:5] for c in r[:4])])
    col_word = _dtx("Cột", "Column", grid_hint)
    headers = [
        _strip_inline_markdown(raw_grid[0][c]) if c < len(raw_grid[0]) else f"{col_word} {c + 1}"
        for c in range(col_count)
    ]
    headers = [h or f"{col_word} {idx + 1}" for idx, h in enumerate(headers)]

    raw_data = [
        [(r[c] if c < len(r) else "") for c in range(col_count)]
        for r in raw_grid[1:]
    ]

    existing_total_row: list[str] | None = None
    existing_total_label = ""
    if len(raw_data) >= 2:
        first_non_empty = next((_strip_inline_markdown(c) for c in raw_data[-1] if _strip_inline_markdown(c)), "")
        if first_non_empty and _TOTAL_ROW_RE.match(first_non_empty):
            existing_total_row = raw_data.pop()
            existing_total_label = first_non_empty

    coerced_data: list[list[Any]] = []
    cell_kinds: list[list[str]] = [[] for _ in range(col_count)]
    for row in raw_data:
        out_row: list[Any] = []
        for c in range(col_count):
            val, kind = coerce_cell_value(row[c], headers[c])
            out_row.append(val)
            if row[c] and str(row[c]).strip():
                cell_kinds[c].append(kind)
        coerced_data.append(out_row)

    col_kinds: list[str] = []
    for c in range(col_count):
        kinds = cell_kinds[c]
        if not kinds:
            col_kinds.append("text")
            continue
        numeric_kinds = [k for k in kinds if k != "text"]
        if len(numeric_kinds) / len(kinds) < 0.6:
            col_kinds.append("text")
            continue
        if "currency_vnd" in numeric_kinds:
            col_kinds.append("currency_vnd")
        elif "currency_usd" in numeric_kinds:
            col_kinds.append("currency_usd")
        elif "percent" in numeric_kinds:
            col_kinds.append("percent")
        elif all(k == "stt" for k in numeric_kinds):
            col_kinds.append("stt")
        elif all(k == "year" for k in numeric_kinds):
            col_kinds.append("year")
        elif "float" in numeric_kinds:
            col_kinds.append("float")
        else:
            col_kinds.append("int")

    summable_cols = [
        c
        for c in range(col_count)
        if col_kinds[c] in {"int", "float", "currency_vnd", "currency_usd"}
        and not _NO_SUM_HEADER_RE.match(headers[c].strip())
    ]

    clean_title = (title or "").strip()[:80]
    title_banner = clean_title if clean_title else ""
    header_row_idx = 2 if title_banner else 1
    data_start_idx = header_row_idx + 1
    data_end_idx = data_start_idx + len(coerced_data) - 1

    total_row_idx: int | None = None
    total_row_vals: list[Any] | None = None
    if summable_cols and (existing_total_label or len(coerced_data) >= 2):
        label_col = next((c for c in range(col_count) if c not in summable_cols), 0)
        total_row_vals = [""] * col_count
        total_row_vals[label_col] = existing_total_label or _dtx("Tổng cộng", "Total", grid_hint)
        for c in summable_cols:
            col_l = _col_letter(c)
            total_row_vals[c] = f"=SUM({col_l}{data_start_idx}:{col_l}{data_end_idx})"
        total_row_idx = data_end_idx + 1
    elif existing_total_row is not None:
        restored: list[Any] = []
        for c in range(col_count):
            val, _ = coerce_cell_value(existing_total_row[c], headers[c])
            restored.append(val)
        coerced_data.append(restored)
        data_end_idx = data_start_idx + len(coerced_data) - 1

    all_rows: list[list[Any]] = []
    if title_banner:
        all_rows.append([title_banner] + [""] * (col_count - 1))
    all_rows.append(headers)
    all_rows.extend(coerced_data)
    if total_row_vals is not None:
        all_rows.append(total_row_vals)

    col_widths_px: list[int] = []
    for c in range(col_count):
        max_chars = len(headers[c])
        kind = col_kinds[c]
        for row in coerced_data:
            max_chars = max(max_chars, _estimate_display_len(row[c], kind))
        if total_row_vals is not None:
            if c in summable_cols:
                col_sum = sum(
                    r[c] for r in coerced_data if isinstance(r[c], (int, float))
                )
                max_chars = max(max_chars, _estimate_display_len(col_sum, kind))
            else:
                max_chars = max(max_chars, len(str(total_row_vals[c])))
        if kind in {"stt", "year"}:
            w = max(64, min(92, max_chars * 10 + 32))
        elif kind != "text":
            w = max(135, min(230, max_chars * 9 + 38))
        else:
            w = max(130, min(380, max_chars * 9 + 40))
        col_widths_px.append(w)

    if title_banner:
        needed_total_px = len(title_banner) * 10 + 48
        cur_total_px = sum(col_widths_px)
        if cur_total_px < needed_total_px:
            extra = needed_total_px - cur_total_px
            text_cols = [c for c, k in enumerate(col_kinds) if k == "text"]
            target_col = max(text_cols, key=lambda c: col_widths_px[c]) if text_cols else 0
            col_widths_px[target_col] = min(460, col_widths_px[target_col] + extra)

    md_lines = [
        "| " + " | ".join(headers) + " |",
        "|" + "|".join(["---"] * col_count) + "|",
    ]
    for row in coerced_data:
        md_lines.append("| " + " | ".join(str(x) for x in row) + " |")
    clean_markdown_table = "\n".join(md_lines)

    sheet_raw = sheet_name or clean_title or "Bang-tinh"
    clean_sheet_name = re.sub(r"[:\\/?*\[\]]", "-", sheet_raw).strip()[:31] or "Bang-tinh"

    return {
        "sheet_name": clean_sheet_name,
        "title_banner": title_banner,
        "headers": headers,
        "col_count": col_count,
        "col_kinds": col_kinds,
        "col_widths_px": col_widths_px,
        "header_row_idx": header_row_idx,
        "data_start_idx": data_start_idx,
        "data_end_idx": data_end_idx,
        "total_row_idx": total_row_idx,
        "all_rows": all_rows,
        "coerced_data": coerced_data,
        "clean_markdown_table": clean_markdown_table,
    }


def parse_xlsx_structure(body: str, title: str = "") -> dict[str, Any]:
    """Convert raw text/Markdown into structured typed rows and layout metadata for Excel."""
    raw_grid = _extract_primary_raw_table(body)
    return _build_sheet_structure_from_grid(raw_grid, title=title)


def _unique_sheet_name(raw_name: str, used: set[str], fallback_idx: int, sheet_word: str | None = None) -> str:
    sw = sheet_word or _dtx("Bảng", "Sheet", raw_name)
    base = re.sub(r"[:\\/?*\[\]]", "-", (raw_name or "").strip())
    base = re.sub(r"\s+", " ", base).strip() or f"{sw} {fallback_idx}"
    cand = base[:31].rstrip()
    if cand.lower() not in used:
        used.add(cand.lower())
        return cand
    for suffix_num in range(2, 50):
        suf = f" ({suffix_num})"
        short = base[: 31 - len(suf)].rstrip() + suf
        if short.lower() not in used:
            used.add(short.lower())
            return short
    fallback = f"{sw} {fallback_idx}"
    used.add(fallback.lower())
    return fallback


def parse_xlsx_workbook(body: str, title: str = "") -> dict[str, Any]:
    """Parse Markdown into a single or multi-sheet Excel workbook structure."""
    blocks = markdown_render.parse_markdown_blocks(body or "")
    collected: list[tuple[str, list[list[str]]]] = []
    last_heading = ""
    for blk in blocks:
        btype = blk.get("type")
        if btype == "heading":
            htxt = _strip_inline_markdown("".join(s for _, s in (blk.get("spans") or [])))
            if htxt:
                last_heading = htxt
        elif btype == "table" and blk.get("rows"):
            cleaned = strip_placeholder_table_header(list(blk["rows"]))
            if len(cleaned) >= 2:
                collected.append((last_heading, cleaned))

    if len(collected) >= 2:
        used_names: set[str] = set()
        sheets: list[dict[str, Any]] = []
        for idx, (heading, grid) in enumerate(collected, 1):
            sheet_word = _dtx("Bảng", "Sheet", body)
            s_title = heading or f"{sheet_word} {idx}"
            s_name = _unique_sheet_name(s_title, used_names, idx, sheet_word=sheet_word)
            sheets.append(_build_sheet_structure_from_grid(grid, title=s_title, sheet_name=s_name))
        return {
            "sheets": sheets,
            "multi_sheet": True,
            "clean_markdown_table": sheets[0]["clean_markdown_table"],
        }

    single = parse_xlsx_structure(body, title=title)
    return {
        "sheets": [single],
        "multi_sheet": False,
        "clean_markdown_table": single["clean_markdown_table"],
    }


_TIME_SERIES_RE = re.compile(
    r"^(?:tháng|quý|năm|tuần|ngày|month|quarter|year|q[1-4]|t\d+|w\d+)\b",
    re.IGNORECASE,
)
_PIE_TOPIC_RE = re.compile(
    r"(?:chi\s*tiêu|tỷ\s*trọng|cơ\s*cấu|phân\s*bổ|ngân\s*sách|share|breakdown|budget|expense)",
    re.IGNORECASE,
)


def build_xlsx_style_ops(struct: dict[str, Any], sheet_name: str | None = None) -> list[dict[str, Any]]:
    """Build verified nidooffice sheet apply --ops styling directives with filter and auto-chart."""
    col_count = int(struct["col_count"])
    last_col = _col_letter(col_count - 1)
    hdr = int(struct["header_row_idx"])
    ds = int(struct["data_start_idx"])
    de = int(struct["data_end_idx"])
    tr = struct.get("total_row_idx")
    headers: list[str] = list(struct["headers"])
    title_banner = str(struct.get("title_banner") or "")
    col_kinds: list[str] = list(struct["col_kinds"])
    col_widths_px: list[int] = list(struct["col_widths_px"])
    coerced_data: list[list[Any]] = list(struct["coerced_data"])

    ops: list[dict[str, Any]] = []

    if title_banner:
        if col_count >= 2:
            ops.append({"op": "merge_cells", "range": f"A1:{last_col}1"})
        ops.append(
            {
                "op": "format_range",
                "range": f"A1:{last_col}1",
                "format": {
                    "bold": True,
                    "fontFamily": "Be Vietnam Pro",
                    "fontSize": 14,
                    "fontColor": "#FFFFFF",
                    "fillColor": "#0F766E",
                    "horizontalAlign": "left",
                    "verticalAlign": "center",
                    "indent": 1,
                },
            }
        )
        ops.append({"op": "set_row_height", "row": 1, "heightPoints": 34})

    ops.append(
        {
            "op": "format_range",
            "range": f"A{hdr}:{last_col}{hdr}",
            "format": {
                "bold": True,
                "fontFamily": "Be Vietnam Pro",
                "fontSize": 11,
                "fontColor": "#134E4A",
                "fillColor": "#CCFBF1",
                "horizontalAlign": "center",
                "verticalAlign": "center",
                "wrapText": True,
                "border": {"type": "all", "color": "#5EEAD4"},
            },
        }
    )
    ops.append({"op": "set_row_height", "row": hdr, "heightPoints": 26})

    if de >= ds:
        ops.append(
            {
                "op": "format_range",
                "range": f"A{ds}:{last_col}{de}",
                "format": {
                    "fontFamily": "Be Vietnam Pro",
                    "fontSize": 11,
                    "fontColor": "#1E293B",
                    "verticalAlign": "center",
                    "wrapText": True,
                    "border": {"type": "all", "color": "#CBD5E1"},
                },
            }
        )
        for offset, row in enumerate(coerced_data):
            r_idx = ds + offset
            if offset % 2 == 1:
                ops.append(
                    {
                        "op": "format_range",
                        "range": f"A{r_idx}:{last_col}{r_idx}",
                        "format": {"fillColor": "#F8FAFC"},
                    }
                )
            max_lines = 1
            for c, val in enumerate(row):
                if col_kinds[c] == "text" and isinstance(val, str) and val:
                    approx_chars_per_line = max(12, int((col_widths_px[c] - 24) / 8))
                    max_lines = max(max_lines, math.ceil(len(val) / approx_chars_per_line))
            row_h = max(22, min(64, 14 + max_lines * 14))
            ops.append({"op": "set_row_height", "row": r_idx, "heightPoints": row_h})

    if tr is not None:
        ops.append(
            {
                "op": "format_range",
                "range": f"A{tr}:{last_col}{tr}",
                "format": {
                    "bold": True,
                    "fontFamily": "Be Vietnam Pro",
                    "fontSize": 11,
                    "fontColor": "#0F766E",
                    "fillColor": "#F0FDFA",
                    "verticalAlign": "center",
                    "border": {"type": "all", "color": "#0F766E"},
                },
            }
        )
        ops.append({"op": "set_row_height", "row": tr, "heightPoints": 26})

    last_body_row = int(tr) if tr is not None else de
    if last_body_row >= ds:
        for c, kind in enumerate(col_kinds):
            col_l = _col_letter(c)
            rng = f"{col_l}{ds}:{col_l}{last_body_row}"
            cell_fmt: dict[str, Any] = {}
            if kind == "currency_vnd":
                cell_fmt["horizontalAlign"] = "right"
                cell_fmt["numberFormat"] = '#,##0" ₫"'
            elif kind == "currency_usd":
                cell_fmt["horizontalAlign"] = "right"
                cell_fmt["numberFormat"] = '"$"#,##0.##'
            elif kind == "percent":
                cell_fmt["horizontalAlign"] = "right"
                cell_fmt["numberFormat"] = "0.0%"
            elif kind == "int":
                cell_fmt["horizontalAlign"] = "right"
                cell_fmt["numberFormat"] = "#,##0"
            elif kind == "float":
                cell_fmt["horizontalAlign"] = "right"
                cell_fmt["numberFormat"] = "#,##0.##"
            elif kind in {"stt", "year"}:
                cell_fmt["horizontalAlign"] = "center"
                cell_fmt["numberFormat"] = "0"
            else:
                cell_fmt["horizontalAlign"] = "left"
            ops.append({"op": "format_range", "range": rng, "format": cell_fmt})

    for c, w_px in enumerate(col_widths_px):
        ops.append({"op": "set_col_width", "column": _col_letter(c), "widthPx": int(w_px)})

    ops.append({"op": "set_freeze", "rows": hdr, "columns": 0})
    if len(coerced_data) >= 2 and de >= ds:
        ops.append({"op": "set_filter", "range": f"A{hdr}:{last_col}{de}"})

    has_chart = False
    if 2 <= len(coerced_data) <= 12 and col_count >= 2:
        cat_col = next(
            (c for c in range(col_count) if col_kinds[c] == "text" and not _STT_HEADER_RE.match(headers[c].strip())),
            None,
        )
        if cat_col is None:
            cat_col = next(
                (c for c in range(col_count) if col_kinds[c] == "year" and not _STT_HEADER_RE.match(headers[c].strip())),
                None,
            )
        num_cols = [
            c
            for c in range(col_count)
            if c != cat_col
            and col_kinds[c] in {"currency_vnd", "currency_usd", "int", "float", "percent"}
            and not _STT_HEADER_RE.match(headers[c].strip())
            and not _YEAR_HEADER_RE.match(headers[c].strip())
        ][:3]
        if cat_col is not None and num_cols:
            first_vals = [
                r[num_cols[0]]
                for r in coerced_data
                if isinstance(r[num_cols[0]], (int, float))
            ]
            if sum(1 for v in first_vals if v != 0) >= 2:
                cat_samples = [str(r[cat_col]).strip() for r in coerced_data if str(r[cat_col]).strip()]
                if _TIME_SERIES_RE.match(headers[cat_col].strip()) or (
                    cat_samples and sum(1 for cs in cat_samples if _TIME_SERIES_RE.match(cs)) >= max(2, len(cat_samples) // 2)
                ):
                    chart_type = "line"
                elif (
                    len(num_cols) == 1
                    and 2 <= len(coerced_data) <= 6
                    and len(first_vals) == len(coerced_data)
                    and all(v > 0 for v in first_vals)
                    and _PIE_TOPIC_RE.search(f"{headers[cat_col]} {title_banner}")
                ):
                    chart_type = "pie"
                else:
                    chart_type = "column"

                ops.append(
                    {
                        "op": "add_chart",
                        "chartType": chart_type,
                        "dataRange": f"A{hdr}:{last_col}{de}",
                        "columns": [_col_letter(cat_col), *[_col_letter(c) for c in num_cols]],
                        "title": (title_banner or headers[num_cols[0]])[:80],
                        "anchorCell": f"{_col_letter(col_count + 1)}2",
                    }
                )
                has_chart = True

    ops.append(
        {
            "op": "set_page_setup",
            "paperSize": 9,
            "orientation": "landscape" if (col_count >= 5 or has_chart) else "portrait",
            "fitToWidth": 1,
            "fitToHeight": 0,
            "printGridlines": True,
        }
    )

    if sheet_name:
        for op in ops:
            op.setdefault("sheet", sheet_name)
    return ops


def build_xlsx_workbook_style_ops(wb_struct: dict[str, Any]) -> list[dict[str, Any]]:
    """Build sheet apply --ops batch for single-sheet or multi-sheet Excel workbooks."""
    multi = bool(wb_struct.get("multi_sheet"))
    ops: list[dict[str, Any]] = []
    for s in wb_struct.get("sheets") or []:
        ops.extend(build_xlsx_style_ops(s, sheet_name=s["sheet_name"] if multi else None))
    return ops


def _spans_to_restricted_html_rich(text: str) -> str:
    """Render Markdown inline markup to restricted HTML preserving links and formulas."""
    spans = markdown_render.parse_inline_rich_spans(text or "")
    parts: list[str] = []
    for kind, txt, meta in spans:
        esc = html.escape(txt, quote=False)
        if kind == "bold":
            parts.append(f"<strong>{esc}</strong>")
        elif kind == "italic":
            parts.append(f"<em>{esc}</em>")
        elif kind == "bold_italic":
            parts.append(f"<strong><em>{esc}</em></strong>")
        elif kind == "code":
            parts.append(f"<code>{esc}</code>")
        elif kind == "strike":
            parts.append(f"<s>{esc}</s>")
        elif kind == "link" and meta.lower().startswith(("http://", "https://")):
            parts.append(f'<a href="{html.escape(meta, quote=True)}">{esc}</a>')
        elif kind == "math":
            parts.append(f"<formula>{html.escape(meta, quote=False)}</formula>")
        else:
            parts.append(esc)
    return "".join(parts)


def _collapse_display_math_blocks(text: str) -> str:
    """Collapse standalone multi-line $$ ... $$ math blocks onto single lines outside code blocks."""
    lines = (text or "").splitlines()
    out: list[str] = []
    i = 0
    fence_open = False
    while i < len(lines):
        st = lines[i].strip()
        if st.startswith("```"):
            fence_open = not fence_open
            out.append(lines[i])
            i += 1
            continue
        if not fence_open and st == "$$":
            j = i + 1
            math_lines: list[str] = []
            found_close = False
            while j < len(lines):
                if lines[j].strip() == "$$":
                    found_close = True
                    break
                math_lines.append(lines[j].strip())
                j += 1
            if found_close and math_lines:
                out.append("$$" + " ".join(math_lines) + "$$")
                i = j + 1
                continue
        out.append(lines[i])
        i += 1
    return "\n".join(out)


def _format_docx_total_value(val: float | int, kind: str) -> str:
    if kind == "currency_vnd":
        if isinstance(val, float) and not val.is_integer():
            s = f"{val:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
        else:
            s = f"{int(round(val)):,}".replace(",", ".")
        return f"{s} ₫"
    if kind == "currency_usd":
        return f"${val:,.2f}" if isinstance(val, float) and not val.is_integer() else f"${int(val):,}"
    if isinstance(val, float) and not val.is_integer():
        return f"{val:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"{int(round(val)):,}".replace(",", ".")


def _prepare_docx_table(raw_rows: list[list[str]]) -> tuple[list[list[str]], dict[str, Any]]:
    rows = strip_placeholder_table_header(raw_rows)
    col_count = max((len(r) for r in rows), default=1)
    tbl_hint = " ".join(str(c) for r in rows[:5] for c in r[:4])
    col_word = _dtx("Cột", "Column", tbl_hint)
    headers = [_clean_cell_text(rows[0][c] if c < len(rows[0]) else "") or f"{col_word} {c + 1}" for c in range(col_count)]
    data_rows = [[_clean_cell_text(r[c] if c < len(r) else "") for c in range(col_count)] for r in rows[1:]]

    has_existing_total = bool(
        len(data_rows) >= 2
        and next((c for c in data_rows[-1] if c), "")
        and _TOTAL_ROW_RE.match(next(c for c in data_rows[-1] if c))
    )

    body_data = data_rows[:-1] if has_existing_total else data_rows
    col_kinds: list[str] = []
    coerced_cols: list[list[Any]] = [[] for _ in range(col_count)]
    for c in range(col_count):
        kinds_c: list[str] = []
        for r in body_data:
            val, kind = coerce_cell_value(r[c], headers[c])
            coerced_cols[c].append(val)
            if r[c].strip():
                kinds_c.append(kind)
        num_k = [k for k in kinds_c if k != "text"]
        if not kinds_c or len(num_k) / len(kinds_c) < 0.6:
            col_kinds.append("text")
        elif "currency_vnd" in num_k:
            col_kinds.append("currency_vnd")
        elif "currency_usd" in num_k:
            col_kinds.append("currency_usd")
        elif all(k == "stt" for k in num_k):
            col_kinds.append("stt")
        elif all(k == "year" for k in num_k):
            col_kinds.append("year")
        elif "percent" in num_k:
            col_kinds.append("percent")
        elif "float" in num_k:
            col_kinds.append("float")
        else:
            col_kinds.append("int")

    summable = [
        c for c in range(col_count)
        if col_kinds[c] in {"int", "float", "currency_vnd", "currency_usd"}
        and not _NO_SUM_HEADER_RE.match(headers[c].strip())
    ]

    added_total = False
    if not has_existing_total and len(body_data) >= 2 and summable:
        label_col = next((c for c in range(col_count) if c not in summable), 0)
        tot_row = [""] * col_count
        tot_row[label_col] = _dtx("Tổng cộng", "Total", tbl_hint)
        for c in summable:
            s_val = sum(v for v in coerced_cols[c] if isinstance(v, (int, float)))
            tot_row[c] = _format_docx_total_value(s_val, col_kinds[c])
        data_rows.append(tot_row)
        added_total = True

    total_printable_cm = 25.2 if col_count >= 6 else 16.5
    max_lens = [len(headers[c]) for c in range(col_count)]
    for r in data_rows:
        for c in range(col_count):
            max_lens[c] = max(max_lens[c], len(r[c]))

    raw_weights: list[float] = []
    for c in range(col_count):
        k = col_kinds[c]
        if k in {"stt", "year"}:
            raw_weights.append(max(1.4, min(2.0, max_lens[c] * 0.25 + 0.8)))
        elif k != "text":
            raw_weights.append(max(2.6, min(4.2, max_lens[c] * 0.24 + 1.1)))
        else:
            raw_weights.append(max(2.6, min(9.5, max_lens[c] * 0.22 + 1.2)))
    w_sum = sum(raw_weights) or 1.0
    col_widths_cm = [max(1.4, round(w * total_printable_cm / w_sum, 2)) for w in raw_weights]
    # Re-normalize so sum stays close to total_printable_cm
    scale = total_printable_cm / (sum(col_widths_cm) or 1.0)
    col_widths_cm = [round(w * scale, 2) for w in col_widths_cm]

    norm_rows = [headers, *data_rows]
    meta = {
        "rows": len(norm_rows),
        "cols": col_count,
        "has_total": has_existing_total or added_total,
        "col_widths_cm": col_widths_cm,
        "col_kinds": col_kinds,
    }
    return norm_rows, meta


def prepare_docx_payload(body: str, title: str = "") -> dict[str, Any]:
    """Build restricted HTML fragment plus structured table & orientation metadata for Word."""
    normalized = normalize_assistant_markdown(body or "", convert_records=True)
    normalized = _collapse_display_math_blocks(normalized)
    blocks = markdown_render.parse_markdown_blocks(normalized)
    out: list[str] = []
    table_meta: list[dict[str, Any]] = []
    landscape = False

    clean_title = (title or "").strip()[:80]
    first_non_blank = next((b for b in blocks if b.get("type") != "blank"), None)
    if clean_title and not (
        first_non_blank
        and first_non_blank.get("type") == "heading"
        and first_non_blank.get("level") == 1
    ):
        out.append(f"<h1>{html.escape(clean_title, quote=False)}</h1>")

    i = 0
    while i < len(blocks):
        blk = blocks[i]
        btype = blk.get("type")
        if btype == "blank":
            i += 1
            continue
        if btype == "hr":
            out.append("<p>\u00a0</p>")
            i += 1
            continue
        if btype == "heading":
            lvl = max(1, min(3, int(blk.get("level", 1))))
            raw_h = blk.get("raw") if blk.get("raw") is not None else "".join(s for _, s in (blk.get("spans") or []))
            inner = _spans_to_restricted_html_rich(str(raw_h))
            if inner:
                out.append(f"<h{lvl}>{inner}</h{lvl}>")
            i += 1
            continue
        if btype in {"paragraph", "sub_line"}:
            raw_p = blk.get("raw") if blk.get("raw") is not None else "".join(s for _, s in (blk.get("spans") or []))
            joined = str(raw_p).strip()
            m_disp = re.fullmatch(r"\$\$\s*(.+?)\s*\$\$", joined, flags=re.DOTALL)
            if m_disp and _MATH_TOKEN_CHECK_RE.search(m_disp.group(1)):
                out.append(f"<formula>{html.escape(m_disp.group(1), quote=False)}</formula>")
            else:
                inner = _spans_to_restricted_html_rich(str(raw_p)) if blk.get("raw") is not None else _spans_to_restricted_html(blk.get("spans") or [])
                if inner:
                    out.append(f"<p>{inner}</p>")
            i += 1
            continue
        if btype == "quote":
            inner = _spans_to_restricted_html_rich(str(blk["raw"])) if blk.get("raw") is not None else _spans_to_restricted_html(blk.get("spans") or [])
            if inner:
                out.append(f"<blockquote><p>{inner}</p></blockquote>")
            i += 1
            continue
        if btype == "code_block":
            code_txt = html.escape(str(blk.get("text") or ""), quote=False)
            out.append(f"<pre><code>{code_txt}</code></pre>")
            i += 1
            continue
        if btype in {"bullet", "ordered"}:
            tag = "ul" if btype == "bullet" else "ol"
            items: list[str] = []
            while i < len(blocks) and blocks[i].get("type") == btype:
                cur_b = blocks[i]
                inner = _spans_to_restricted_html_rich(str(cur_b["raw"])) if cur_b.get("raw") is not None else _spans_to_restricted_html(cur_b.get("spans") or [])
                if inner:
                    items.append(f"<li>{inner}</li>")
                i += 1
            if items:
                out.append(f"<{tag}>{''.join(items)}</{tag}>")
            continue
        if btype == "table":
            raw_rows = list(blk.get("rows") or [])
            if raw_rows:
                norm_rows, tmeta = _prepare_docx_table(raw_rows)
                if tmeta["cols"] >= 6:
                    landscape = True
                table_meta.append(tmeta)
                esc_rows = [[html.escape(c, quote=False) for c in row] for row in norm_rows]
                thead = "<thead><tr>" + "".join(f"<th>{c}</th>" for c in esc_rows[0]) + "</tr></thead>"
                tbody_rows = ["<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in esc_rows[1:]]
                tbody = f"<tbody>{''.join(tbody_rows)}</tbody>" if tbody_rows else "<tbody></tbody>"
                out.append(f"<table>{thead}{tbody}</table>")
            i += 1
            continue
        i += 1

    html_str = "\n".join(out) if out else f"<p>{_dtx('Được tạo bởi Trợ lý NidoHub.', 'Generated by NidoHub Assistant.', body)}</p>"
    return {"html": html_str, "table_meta": table_meta, "landscape": landscape}


def markdown_to_nidooffice_html(body: str, title: str = "") -> str:
    """Render Markdown to NidoOffice's restricted HTML fragment format."""
    return prepare_docx_payload(body, title=title)["html"]


_MATH_TOKEN_CHECK_RE = re.compile(r"[A-Za-z\\^_=]")


def _spans_to_restricted_html(spans: list[tuple[str, str]]) -> str:
    """Fallback span renderer that also upgrades links and valid inline math tokens inside text spans."""
    parts: list[str] = []
    for kind, txt in spans:
        if kind == "text":
            parts.append(_spans_to_restricted_html_rich(txt))
            continue
        esc = html.escape(txt, quote=False)
        if kind == "bold":
            parts.append(f"<strong>{esc}</strong>")
        elif kind == "italic":
            parts.append(f"<em>{esc}</em>")
        elif kind == "bold_italic":
            parts.append(f"<strong><em>{esc}</em></strong>")
        elif kind == "code":
            parts.append(f"<code>{esc}</code>")
        elif kind == "strike":
            parts.append(f"<s>{esc}</s>")
        else:
            parts.append(esc)
    return "".join(parts)


def build_docx_style_ops(
    doc_items: list[dict[str, Any]],
    doc_meta: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Build verified nidooffice docs apply --ops directives scoped to existing blocks."""
    has_para = any(it.get("type") in {"paragraph", "docParagraph"} for it in doc_items)
    has_list = any(it.get("type") in {"listitem", "list_item", "docListItem"} for it in doc_items)
    heading_levels: set[int] = set()
    for it in doc_items:
        if it.get("type") in {"heading", "docHeading"}:
            lvl = it.get("level") if it.get("level") is not None else it.get("headingLevel")
            if isinstance(lvl, int):
                heading_levels.add(lvl)
    tables = [
        it for it in doc_items
        if it.get("type") in {"table", "docTable"} and isinstance(it.get("index"), int)
    ]
    meta_tables = list((doc_meta or {}).get("table_meta") or [])

    page_setup_op: dict[str, Any] = {
        "op": "set_page_setup",
        "paper": "A4",
        "margins": {"top": "2.2cm", "bottom": "2.2cm", "left": "2.5cm", "right": "2.0cm"},
    }
    if (doc_meta or {}).get("landscape"):
        page_setup_op["orientation"] = "landscape"

    ops: list[dict[str, Any]] = [page_setup_op]

    if has_para:
        target_p = {"nodeType": "docParagraph"}
        ops.append({"op": "setFont", "target": target_p, "fontFamily": "Be Vietnam Pro", "fontSize": 11, "color": "#1E293B"})
        ops.append({"op": "setParagraphFormat", "target": target_p, "lineSpacing": 1.35, "spaceAfter": 120})

    for it in doc_items:
        if it.get("type") in {"paragraph", "docParagraph"} and it.get("text") in {"\u00a0", " "} and isinstance(it.get("index"), int):
            hr_target = {"blockIndexes": [int(it["index"])]}
            ops.append({"op": "setFont", "target": hr_target, "fontSize": 4})
            ops.append({"op": "setParagraphFormat", "target": hr_target, "spaceBefore": 60, "spaceAfter": 120, "borders": "b"})

    if has_list:
        target_l = {"nodeType": "docListItem"}
        ops.append({"op": "setFont", "target": target_l, "fontFamily": "Be Vietnam Pro", "fontSize": 11, "color": "#1E293B"})
        ops.append({"op": "setParagraphFormat", "target": target_l, "lineSpacing": 1.3, "spaceAfter": 80})

    if 1 in heading_levels:
        t1 = {"nodeType": "docHeading", "headingLevel": 1}
        ops.append({"op": "setFont", "target": t1, "fontFamily": "Be Vietnam Pro", "fontSize": 18, "bold": True, "color": "#0F766E"})
        ops.append({"op": "setParagraphFormat", "target": t1, "spaceBefore": 0, "spaceAfter": 200, "borders": "b"})

    if 2 in heading_levels:
        t2 = {"nodeType": "docHeading", "headingLevel": 2}
        ops.append({"op": "setFont", "target": t2, "fontFamily": "Be Vietnam Pro", "fontSize": 14, "bold": True, "color": "#0F766E"})
        ops.append({"op": "setParagraphFormat", "target": t2, "spaceBefore": 240, "spaceAfter": 120})

    if 3 in heading_levels:
        t3 = {"nodeType": "docHeading", "headingLevel": 3}
        ops.append({"op": "setFont", "target": t3, "fontFamily": "Be Vietnam Pro", "fontSize": 12, "bold": True, "color": "#134E4A"})
        ops.append({"op": "setParagraphFormat", "target": t3, "spaceBefore": 160, "spaceAfter": 80})

    for t_i, tbl in enumerate(tables):
        idx = int(tbl["index"])
        t_meta_cli = tbl.get("table") or {}
        rows = int(t_meta_cli.get("rows") or 0)
        cols = int(t_meta_cli.get("cols") or 0)
        if rows < 1 or cols < 1:
            continue
        extra_meta = meta_tables[t_i] if t_i < len(meta_tables) else {}
        ops.append(
            {
                "op": "setFont",
                "target": {"blockIndexes": [idx]},
                "fontFamily": "Be Vietnam Pro",
                "fontSize": 10.5,
                "color": "#1E293B",
            }
        )
        ops.append(
            {
                "op": "setTableCellFormat",
                "target": {"blockIndexes": [idx]},
                "vAlign": "center",
                "borders": {"all": {"style": "single", "width": 0.5, "color": "#CBD5E1"}},
            }
        )
        widths_cm = list(extra_meta.get("col_widths_cm") or [])
        if len(widths_cm) == cols:
            for c_idx, w_cm in enumerate(widths_cm):
                ops.append(
                    {
                        "op": "setTableCellFormat",
                        "target": {"blockIndexes": [idx]},
                        "range": {"row": 0, "col": c_idx, "rowEnd": rows - 1, "colEnd": c_idx},
                        "width": f"{float(w_cm):.2f}cm",
                    }
                )
        ops.append(
            {
                "op": "setTableCellFormat",
                "target": {"blockIndexes": [idx]},
                "range": {"row": 0, "col": 0, "rowEnd": 0, "colEnd": cols - 1},
                "fill": "#CCFBF1",
                "vAlign": "center",
                "borders": {"bottom": {"style": "single", "width": 1.0, "color": "#0F766E"}},
            }
        )
        has_total = bool(extra_meta.get("has_total")) and rows >= 3
        zebra_end = rows - 1 if has_total else rows
        for r in range(2, zebra_end, 2):
            ops.append(
                {
                    "op": "setTableCellFormat",
                    "target": {"blockIndexes": [idx]},
                    "range": {"row": r, "col": 0, "rowEnd": r, "colEnd": cols - 1},
                    "fill": "#F8FAFC",
                }
            )
        if has_total:
            ops.append(
                {
                    "op": "setTableCellFormat",
                    "target": {"blockIndexes": [idx]},
                    "range": {"row": rows - 1, "col": 0, "rowEnd": rows - 1, "colEnd": cols - 1},
                    "fill": "#F0FDFA",
                    "borders": {
                        "top": {"style": "single", "width": 1.0, "color": "#0F766E"},
                        "bottom": {"style": "single", "width": 1.0, "color": "#0F766E"},
                    },
                }
            )

    doc_hint = " ".join(str(it.get("text") or "") for it in doc_items[:10])
    footer_txt = _dtx("Trang {PAGE} / {NUMPAGES}", "Page {PAGE} / {NUMPAGES}", doc_hint)
    ops.append({"op": "set_header_footer", "kind": "footer", "text": footer_txt})
    return ops


_EMU_PER_PX = 9525
_SLIDE_CLOSING_RE = re.compile(
    r"^(?:kết\s+luận|tổng\s+kết|cảm\s+ơn|conclusion|summary|thank)",
    re.IGNORECASE,
)


def _slide_text_el(
    x: int,
    y: int,
    w: int,
    h: int,
    paragraphs: list[dict[str, Any]],
    valign: str = "top",
) -> dict[str, Any]:
    return {
        "type": "text",
        "x": int(x),
        "y": int(y),
        "w": int(w),
        "h": int(h),
        "valign": valign,
        "paragraphs": paragraphs,
    }


def _spans_to_pptx_runs(spans: list[tuple[str, str]], size_pt: int = 18, color: str = "#1E293B") -> list[dict[str, Any]]:
    runs: list[dict[str, Any]] = []
    for kind, txt in spans:
        if not txt:
            continue
        run: dict[str, Any] = {"text": txt, "sizePt": size_pt, "color": color, "font": "Be Vietnam Pro"}
        if kind in {"bold", "bold_italic"}:
            run["bold"] = True
        if kind in {"italic", "bold_italic"}:
            run["italic"] = True
        if kind == "code":
            run["font"] = "monospace"
            run["color"] = "#0F766E"
        runs.append(run)
    return runs or [{"text": "", "sizePt": size_pt, "color": color, "font": "Be Vietnam Pro"}]


def markdown_to_pptx_deck(body: str, title: str = "") -> dict[str, Any]:
    """Convert Markdown into a 16:9 NidoOS-styled PowerPoint deck spec plus native table post-ops."""
    clean_body = clean_office_document_body(body or "")
    normalized = normalize_assistant_markdown(clean_body, convert_records=True)
    blocks = markdown_render.parse_markdown_blocks(normalized)

    deck_title = infer_document_title(normalized, explicit_title=title, doc_type="pptx")
    sections: list[dict[str, Any]] = []
    cur_sec: dict[str, Any] | None = None
    intro_subtitle = ""

    def _start_sec(sec_title: str) -> dict[str, Any]:
        nonlocal cur_sec
        cur_sec = {"title": sec_title, "blocks": []}
        sections.append(cur_sec)
        return cur_sec

    for idx_b, blk in enumerate(blocks):
        btype = blk.get("type")
        if btype == "blank":
            continue
        if btype == "hr":
            if cur_sec is not None and cur_sec["blocks"]:
                cur_sec = None
            continue
        if btype == "heading":
            lvl = int(blk.get("level", 2))
            htxt = _strip_inline_markdown("".join(s for _, s in (blk.get("spans") or [])))
            if not htxt:
                continue
            if idx_b == 0 and lvl == 1 and htxt.lower() == deck_title.lower():
                continue
            _start_sec(htxt[:90])
            continue
        if cur_sec is None:
            if not intro_subtitle and not sections and btype == "paragraph":
                p_txt = _strip_inline_markdown("".join(s for _, s in (blk.get("spans") or [])))
                if p_txt and len(p_txt) <= 180 and any(b.get("type") == "heading" for b in blocks[idx_b + 1 :]):
                    intro_subtitle = p_txt
                    continue
            _start_sec(deck_title)
        if btype == "table":
            if cur_sec["blocks"]:
                tbl_suf = _dtx("Bảng dữ liệu", "Data Table", normalized)
                _start_sec(cur_sec["title"] if cur_sec["title"] != deck_title else f"{deck_title} ({tbl_suf})")
            cur_sec["blocks"].append(blk)
            cur_sec = None
            continue
        cur_sec["blocks"].append(blk)

    cont_suf = _dtx("tiếp", "cont.", normalized)
    expanded_slides: list[dict[str, Any]] = []
    for sec in sections:
        blks = list(sec["blocks"])
        if not blks:
            continue
        if len(blks) == 1 and blks[0].get("type") == "table":
            rows, tmeta = _prepare_docx_table(list(blks[0]["rows"]))
            max_data = 9
            if len(rows) - 1 > max_data:
                hdr_row = rows[0]
                body_rows = rows[1:]
                for start in range(0, len(body_rows), max_data):
                    chunk = [hdr_row, *body_rows[start : start + max_data]]
                    chunk_title = sec["title"] if start == 0 else f"{sec['title']} ({cont_suf})"
                    expanded_slides.append(
                        {"kind": "table", "title": chunk_title, "rows": chunk, "has_total": tmeta["has_total"] and (start + max_data >= len(body_rows))}
                    )
            else:
                expanded_slides.append({"kind": "table", "title": sec["title"], "rows": rows, "has_total": tmeta["has_total"]})
            continue

        # Chunk long bullet/paragraph slides cleanly to guarantee zero 720px overflow
        list_count = sum(1 for b in blks if b.get("type") in {"bullet", "ordered"})
        if list_count > 8 or (list_count > 5 and any(b.get("type") in {"quote", "code_block"} for b in blks)):
            chunk: list[dict[str, Any]] = []
            items_in_chunk = 0
            part_no = 1
            for b in blks:
                is_item = b.get("type") in {"bullet", "ordered"}
                if chunk and ((items_in_chunk >= 5 and is_item) or len(chunk) >= 6):
                    s_t = sec["title"] if part_no == 1 else f"{sec['title']} ({cont_suf})"
                    expanded_slides.append({"kind": "content", "title": s_t, "blocks": chunk})
                    chunk = []
                    items_in_chunk = 0
                    part_no += 1
                chunk.append(b)
                if is_item:
                    items_in_chunk += 1
            if chunk:
                s_t = sec["title"] if part_no == 1 else f"{sec['title']} ({cont_suf})"
                expanded_slides.append({"kind": "content", "title": s_t, "blocks": chunk})
        else:
            expanded_slides.append({"kind": "content", "title": sec["title"], "blocks": blks})

    expanded_slides = expanded_slides[:23]
    if not expanded_slides:
        empty_deck_msg = _dtx("Được tạo bởi Trợ lý NidoHub.", "Generated by NidoHub Assistant.", normalized)
        expanded_slides = [{"kind": "content", "title": deck_title, "blocks": [{"type": "paragraph", "spans": [("text", empty_deck_msg)]}]}]

    if not intro_subtitle:
        sec_titles = [s["title"] for s in expanded_slides if s["title"] and s["title"].lower() != deck_title.lower()]
        unique_sub: list[str] = []
        for st in sec_titles:
            base_st = re.sub(r"\s*\((?:tiếp|cont\.)\)$", "", st)
            if base_st not in unique_sub:
                unique_sub.append(base_st)
        intro_subtitle = " · ".join(unique_sub[:4])[:160] or _dtx(
            "Tài liệu trình bày tự động từ NidoHub Assistant",
            "Presentation generated by NidoHub Assistant",
            normalized,
        )

    add_closing = len(expanded_slides) >= 3 and not _SLIDE_CLOSING_RE.match(expanded_slides[-1]["title"].strip())
    total_pages = 1 + len(expanded_slides) + (1 if add_closing else 0)

    pages: list[dict[str, Any]] = []
    post_tables: list[dict[str, Any]] = []
    badge_txt = _dtx("NidoOffice · Bản trình bày", "NidoOffice · Presentation", normalized)
    footer_meta_txt = _dtx(
        f"{total_pages} trang · NidoHub Assistant",
        f"{total_pages} slides · NidoHub Assistant",
        normalized,
    )

    # Page 0: Cover slide (1280 x 720, dark Teal-Slate)
    title_pt = 42 if len(deck_title) <= 42 else 34
    pages.append(
        {
            "title": deck_title,
            "type": "cover",
            "layout": "cover_typography_hero",
            "background": "#0F172A",
            "elements": [
                {"type": "shape", "shape": "rect", "x": 1256, "y": 0, "w": 24, "h": 720, "fill": "#0F766E"},
                {
                    "type": "shape",
                    "shape": "roundRect",
                    "x": 88,
                    "y": 96,
                    "w": 244,
                    "h": 38,
                    "fill": "#134E4A",
                    "valign": "middle",
                    "paragraphs": [{"align": "center", "runs": [{"text": badge_txt, "sizePt": 13, "bold": True, "color": "#FFFFFF", "font": "Be Vietnam Pro"}]}],
                },
                _slide_text_el(88, 178, 1080, 170, [{"align": "left", "lineSpacingPct": 115, "runs": [{"text": deck_title, "sizePt": title_pt, "bold": True, "color": "#FFFFFF", "font": "Be Vietnam Pro"}]}]),
                {"type": "shape", "shape": "rect", "x": 88, "y": 374, "w": 112, "h": 6, "fill": "#14B8A6"},
                _slide_text_el(88, 404, 1020, 130, [{"align": "left", "lineSpacingPct": 135, "runs": [{"text": intro_subtitle, "sizePt": 20, "color": "#CBD5E1", "font": "Be Vietnam Pro"}]}]),
                _slide_text_el(88, 650, 420, 32, [{"align": "left", "runs": [{"text": footer_meta_txt, "sizePt": 12, "color": "#64748B", "font": "Be Vietnam Pro"}]}]),
            ],
        }
    )

    for s_idx, sl in enumerate(expanded_slides, 1):
        p_num = s_idx + 1
        elements: list[dict[str, Any]] = [
            {"type": "shape", "shape": "rect", "x": 0, "y": 0, "w": 1280, "h": 6, "fill": "#0F766E"},
            _slide_text_el(72, 34, 1136, 56, [{"align": "left", "runs": [{"text": sl["title"], "sizePt": 26, "bold": True, "color": "#0F172A", "font": "Be Vietnam Pro"}]}]),
            {"type": "shape", "shape": "rect", "x": 72, "y": 98, "w": 1136, "h": 2, "fill": "#E2E8F0"},
        ]

        if sl["kind"] == "table":
            rows = sl["rows"]
            row_n = len(rows)
            col_n = len(rows[0])
            tx, ty, tw = 72, 126, 1136
            th = min(490, max(180, row_n * 48))
            total_px_chars = [max(len(str(r[c])) for r in rows) for c in range(col_n)]
            w_sum = sum(max(4, ch) for ch in total_px_chars) or 1
            col_widths_emu = [int(tw * _EMU_PER_PX * max(4, ch) / w_sum) for ch in total_px_chars]
            # Adjust last column to match tw * _EMU_PER_PX exactly
            col_widths_emu[-1] += tw * _EMU_PER_PX - sum(col_widths_emu)
            row_h_emu = int((th * _EMU_PER_PX) / max(1, row_n))
            post_tables.append(
                {
                    "slide_idx": s_idx,
                    "rows": rows,
                    "cols": col_n,
                    "has_total": bool(sl.get("has_total")),
                    "offset": {"x": tx * _EMU_PER_PX, "y": ty * _EMU_PER_PX, "cx": tw * _EMU_PER_PX, "cy": row_h_emu * row_n},
                    "colWidthsEmu": col_widths_emu,
                    "rowHeightsEmu": [row_h_emu] * row_n,
                }
            )
        else:
            blks = sl["blocks"]
            pure_bullets = [b for b in blks if b.get("type") in {"bullet", "ordered"}]
            has_special = any(b.get("type") in {"quote", "code_block"} for b in blks)
            card_pairs: list[tuple[str, str]] = []
            if len(blks) == len(pure_bullets) and 2 <= len(pure_bullets) <= 4 and not has_special:
                for b in pure_bullets:
                    txt_full = _strip_inline_markdown("".join(s for _, s in (b.get("spans") or [])))
                    if ":" in txt_full and len(txt_full) <= 170:
                        lbl, desc = txt_full.split(":", 1)
                        if lbl.strip() and desc.strip():
                            card_pairs.append((lbl.strip(), desc.strip()))

            if len(card_pairs) == len(pure_bullets) and len(card_pairs) >= 2:
                # KPI / Card Grid Layout
                gap = 24
                n_cards = len(card_pairs)
                cw = (1136 - gap * (n_cards - 1)) // n_cards
                cy, ch = 132, 470
                for c_i, (lbl, desc) in enumerate(card_pairs):
                    cx = 72 + c_i * (cw + gap)
                    elements.append({"type": "shape", "shape": "roundRect", "x": cx, "y": cy, "w": cw, "h": ch, "fill": "#F8FAFC", "stroke": {"color": "#CBD5E1", "widthPt": 1}})
                    elements.append({"type": "shape", "shape": "rect", "x": cx + 16, "y": cy + 20, "w": 48, "h": 5, "fill": "#0F766E"})
                    elements.append(_slide_text_el(cx + 20, cy + 42, cw - 40, 88, [{"align": "left", "lineSpacingPct": 120, "runs": [{"text": lbl, "sizePt": 18, "bold": True, "color": "#0F766E", "font": "Be Vietnam Pro"}]}]))
                    elements.append(_slide_text_el(cx + 20, cy + 136, cw - 40, ch - 156, [{"align": "left", "lineSpacingPct": 135, "runs": [{"text": desc, "sizePt": 16, "color": "#1E293B", "font": "Be Vietnam Pro"}]}]))
            elif len(blks) == len(pure_bullets) and 6 <= len(pure_bullets) <= 8 and not has_special:
                # Two-column bullet layout
                mid = (len(pure_bullets) + 1) // 2
                for col_x, subset in ((72, pure_bullets[:mid]), (668, pure_bullets[mid:])):
                    paras = [
                        {"align": "left", "bullet": True, "lineSpacingPct": 135, "spaceAfterPt": 14, "runs": _spans_to_pptx_runs(b.get("spans") or [], size_pt=17)}
                        for b in subset
                    ]
                    elements.append(_slide_text_el(col_x, 128, 540, 510, paras))
            else:
                # Standard stacked content layout with quote callout & dark code cards
                cur_y = 124
                para_group: list[dict[str, Any]] = []

                def _flush_paras() -> None:
                    nonlocal cur_y, para_group
                    if not para_group:
                        return
                    est_lines = sum(((max(1, len("".join(r["text"] for r in p["runs"]))) - 1) // 68) + 1 for p in para_group)
                    bh = min(max(48, est_lines * 38 + len(para_group) * 18 + 16), max(48, 646 - cur_y))
                    elements.append(_slide_text_el(72, cur_y, 1136, bh, para_group))
                    cur_y += bh + 18
                    para_group = []

                for b in blks:
                    if cur_y >= 630:
                        break
                    bt = b.get("type")
                    if bt in {"paragraph", "sub_line"}:
                        para_group.append({"align": "left", "lineSpacingPct": 135, "spaceAfterPt": 10, "runs": _spans_to_pptx_runs(b.get("spans") or [], size_pt=18)})
                    elif bt in {"bullet", "ordered"}:
                        para_group.append({"align": "left", "bullet": True, "lineSpacingPct": 135, "spaceAfterPt": 10, "runs": _spans_to_pptx_runs(b.get("spans") or [], size_pt=18)})
                    elif bt == "quote":
                        _flush_paras()
                        if cur_y + 76 <= 648:
                            qh = 84
                            elements.append({"type": "shape", "shape": "roundRect", "x": 72, "y": cur_y, "w": 1136, "h": qh, "fill": "#F0FDFA"})
                            elements.append({"type": "shape", "shape": "rect", "x": 72, "y": cur_y, "w": 6, "h": qh, "fill": "#0F766E"})
                            elements.append(_slide_text_el(94, cur_y + 14, 1094, qh - 24, [{"align": "left", "lineSpacingPct": 130, "runs": _spans_to_pptx_runs(b.get("spans") or [], size_pt=17, color="#134E4A")}], valign="middle"))
                            cur_y += qh + 14
                    elif bt == "code_block":
                        _flush_paras()
                        code_txt = str(b.get("text") or "").strip()[:500]
                        n_lines = min(8, max(2, len(code_txt.splitlines())))
                        ch = min(max(72, n_lines * 24 + 28), max(72, 646 - cur_y))
                        elements.append({"type": "shape", "shape": "roundRect", "x": 72, "y": cur_y, "w": 1136, "h": ch, "fill": "#0F172A"})
                        elements.append(_slide_text_el(94, cur_y + 14, 1092, ch - 28, [{"align": "left", "lineSpacingPct": 125, "runs": [{"text": code_txt, "sizePt": 14, "color": "#E2E8F0", "font": "monospace"}]}]))
                        cur_y += ch + 14
                _flush_paras()

        # Consistent clean footer
        elements.extend(
            [
                {"type": "shape", "shape": "rect", "x": 72, "y": 668, "w": 1136, "h": 1, "fill": "#E2E8F0"},
                _slide_text_el(72, 676, 820, 28, [{"align": "left", "runs": [{"text": deck_title[:65], "sizePt": 11, "color": "#64748B", "font": "Be Vietnam Pro"}]}]),
                _slide_text_el(960, 676, 248, 28, [{"align": "right", "runs": [{"text": f"{p_num:02d} / {total_pages:02d}", "sizePt": 11, "color": "#64748B", "font": "Be Vietnam Pro"}]}]),
            ]
        )

        pages.append(
            {
                "title": sl["title"],
                "type": "data" if sl["kind"] == "table" else "content",
                "layout": "content_auto",
                "background": "#FFFFFF",
                "elements": elements,
            }
        )

    if add_closing:
        closing_title = _dtx("Cảm ơn đã theo dõi", "Thank you", normalized)
        closing_heading = _dtx("Cảm ơn đã theo dõi!", "Thank you!", normalized)
        pages.append(
            {
                "title": closing_title,
                "type": "closing",
                "layout": "closing_centered",
                "background": "#0F172A",
                "elements": [
                    {"type": "shape", "shape": "rect", "x": 0, "y": 0, "w": 1280, "h": 10, "fill": "#0F766E"},
                    _slide_text_el(120, 240, 1040, 90, [{"align": "center", "runs": [{"text": closing_heading, "sizePt": 40, "bold": True, "color": "#FFFFFF", "font": "Be Vietnam Pro"}]}]),
                    {"type": "shape", "shape": "rect", "x": 584, "y": 350, "w": 112, "h": 5, "fill": "#14B8A6"},
                    _slide_text_el(160, 382, 960, 70, [{"align": "center", "runs": [{"text": deck_title, "sizePt": 18, "color": "#94A3B8", "font": "Be Vietnam Pro"}]}]),
                    _slide_text_el(960, 676, 248, 28, [{"align": "right", "runs": [{"text": f"{total_pages:02d} / {total_pages:02d}", "sizePt": 11, "color": "#64748B", "font": "Be Vietnam Pro"}]}]),
                ],
            }
        )

    return {"spec": {"pages": pages}, "tables": post_tables}


def nidooffice_supports_rich_ops(office_bin: str) -> bool:
    """Detect whether the target nidooffice CLI supports Desktop JSON/HTML create & apply ops."""
    if (
        office_bin in {"nidooffice", "/usr/bin/nidooffice"}
        and os.environ.get("NIDOOFFICE_FORCE_PYTHON") != "1"
    ):
        desktop_cli = Path("/opt/NidoOffice/resources/cli/nidooffice")
        if desktop_cli.is_file() and os.access(desktop_cli, os.X_OK):
            return True

    resolved = str(Path(office_bin).resolve()) if "/" in office_bin else office_bin
    try:
        mtime_ns = Path(resolved).stat().st_mtime_ns if "/" in resolved and Path(resolved).exists() else 0
    except OSError:
        mtime_ns = 0
    cache_key = (resolved, mtime_ns)
    if cache_key in _RICH_CAPABILITIES_CACHE:
        return _RICH_CAPABILITIES_CACHE[cache_key]

    supported = False
    try:
        res = subprocess.run(
            [office_bin, "capabilities", "--json"],
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
        )
        if res.returncode == 0 and '"capabilities"' in (res.stdout or ""):
            supported = True
    except (OSError, subprocess.TimeoutExpired):
        supported = False

    _RICH_CAPABILITIES_CACHE[cache_key] = supported
    return supported
