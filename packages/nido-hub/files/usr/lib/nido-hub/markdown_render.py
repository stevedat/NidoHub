#!/usr/bin/env python3
"""Zero-dependency Markdown block & inline renderer for NidoHub GTK4 TextView & plain text."""

from __future__ import annotations

import re
from typing import Any

# Ordered inline tokenizer: code & links take precedence over emphasis so math (2 * 3 * 4),
# globs (*.deb), identifiers (snake_case), and code (`**kwargs`) are never corrupted.
_INLINE_TOKEN_RE = re.compile(
    r"`(?P<code>[^`\n]+)`"
    r"|\[(?P<link_label>[^\]\n]+)\]\((?P<link_url>https?://[^)\s]+)\)"
    r"|\*\*\*(?=\S)(?P<bold_italic>.+?)(?<=\S)\*\*\*"
    r"|\*\*(?=\S)(?P<bold>.+?)(?<=\S)\*\*"
    r"|(?<!\w)__(?=\S)(?P<bold_u>.+?)(?<=\S)__(?!\w)"
    r"|(?<!\*)\*(?=\S)(?!\*)(?P<italic>[^*\n]+?)(?<=\S)\*(?!\*)"
    r"|~~(?=\S)(?P<strike>.+?)(?<=\S)~~"
)

_RICH_INLINE_TOKEN_RE = re.compile(
    r"`(?P<code>[^`\n]+)`"
    r"|\[(?P<link_label>[^\]\n]+)\]\((?P<link_url>https?://[^)\s]+)\)"
    r"|(?P<bare_url>https?://[^\s<>)\"'\]]*[^\s<>)\"'\].,;:!?])"
    r"|(?<!\$)\$(?=\S)(?P<math>[^$\n]+?)(?<=\S)\$(?!\$)"
    r"|\*\*\*(?=\S)(?P<bold_italic>.+?)(?<=\S)\*\*\*"
    r"|\*\*(?=\S)(?P<bold>.+?)(?<=\S)\*\*"
    r"|(?<!\w)__(?=\S)(?P<bold_u>.+?)(?<=\S)__(?!\w)"
    r"|(?<!\*)\*(?=\S)(?!\*)(?P<italic>[^*\n]+?)(?<=\S)\*(?!\*)"
    r"|~~(?=\S)(?P<strike>.+?)(?<=\S)~~"
)
_MATH_TOKEN_CHECK_RE = re.compile(r"[A-Za-z\\^_=]")
_CURRENCY_FAKE_MATH_RE = re.compile(r"^[\d.,]+\s*(?:usd|k|m|b|tr)?$", re.IGNORECASE)

_HEADING_RE = re.compile(r"^(#{1,4})\s+(.*)$")
_BULLET_RE = re.compile(r"^([ \t]*)[*\-+]\s+(.*)$")
_ORDERED_RE = re.compile(r"^([ \t]*)(\d+[.)])\s+(.*)$")
_HR_RE = re.compile(r"^\s*(?:[-*_]\s*){3,}$")
_PIPE_SEP_RE = re.compile(r"^\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{0,}:?\s*$")
_PLACEHOLDER_HDR_RE = re.compile(
    r"^(?:cột|cot|column|col|header|tiêu\s*đề)\s*[a-z0-9]+$",
    re.IGNORECASE,
)
_NUM_CELL_RE = re.compile(
    r"^(?:-?[\d.,]+(?:\s*(?:₫|đ|vnđ|vnd|usd|%))?|\$[\d.,]+)$",
    re.IGNORECASE,
)

_BULLET_GLYPHS = ("•", "◦", "▪")


def parse_inline_spans(text: str) -> list[tuple[str, str]]:
    """Tokenize Markdown inline markup into (kind, plain_text) spans."""
    if not text:
        return []
    spans: list[tuple[str, str]] = []
    pos = 0
    for match in _INLINE_TOKEN_RE.finditer(text):
        start, end = match.span()
        if start > pos:
            spans.append(("text", text[pos:start]))
        if match.group("code") is not None:
            spans.append(("code", match.group("code")))
        elif match.group("link_label") is not None:
            spans.append(("link", match.group("link_label")))
        elif match.group("bold_italic") is not None:
            spans.append(("bold_italic", _strip_nested_code(match.group("bold_italic"))))
        elif match.group("bold") is not None or match.group("bold_u") is not None:
            inner = match.group("bold") if match.group("bold") is not None else match.group("bold_u")
            if "`" in inner:
                for sub_kind, sub_txt in parse_inline_spans(inner):
                    spans.append(("code" if sub_kind == "code" else "bold", sub_txt))
            else:
                spans.append(("bold", inner))
        elif match.group("italic") is not None:
            spans.append(("italic", match.group("italic")))
        elif match.group("strike") is not None:
            spans.append(("strike", match.group("strike")))
        pos = end
    if pos < len(text):
        spans.append(("text", text[pos:]))
    return spans


def _is_valid_inline_math(expr: str) -> bool:
    s = (expr or "").strip()
    if not s or expr != s:
        return False
    if _CURRENCY_FAKE_MATH_RE.match(s):
        return False
    return bool(_MATH_TOKEN_CHECK_RE.search(s))


def parse_inline_rich_spans(text: str) -> list[tuple[str, str, str]]:
    """Tokenize Markdown inline markup into (kind, display_text, meta) spans preserving URLs & math."""
    if not text:
        return []
    spans: list[tuple[str, str, str]] = []
    pos = 0
    for match in _RICH_INLINE_TOKEN_RE.finditer(text):
        start, end = match.span()
        if start > pos:
            spans.append(("text", text[pos:start], ""))
        if match.group("code") is not None:
            spans.append(("code", match.group("code"), ""))
        elif match.group("link_label") is not None:
            spans.append(("link", match.group("link_label"), match.group("link_url")))
        elif match.group("bare_url") is not None:
            url = match.group("bare_url")
            spans.append(("link", url, url))
        elif match.group("math") is not None:
            expr = match.group("math")
            if _is_valid_inline_math(expr):
                spans.append(("math", expr, expr))
            else:
                spans.append(("text", match.group(0), ""))
        elif match.group("bold_italic") is not None:
            spans.append(("bold_italic", _strip_nested_code(match.group("bold_italic")), ""))
        elif match.group("bold") is not None or match.group("bold_u") is not None:
            inner = match.group("bold") if match.group("bold") is not None else match.group("bold_u")
            if "`" in inner:
                for sub_kind, sub_txt, sub_meta in parse_inline_rich_spans(inner):
                    spans.append((sub_kind if sub_kind in {"code", "link", "math"} else "bold", sub_txt, sub_meta))
            else:
                spans.append(("bold", inner, ""))
        elif match.group("italic") is not None:
            spans.append(("italic", match.group("italic"), ""))
        elif match.group("strike") is not None:
            spans.append(("strike", match.group("strike"), ""))
        pos = end
    if pos < len(text):
        spans.append(("text", text[pos:], ""))
    return spans


def _strip_nested_code(text: str) -> str:
    return re.sub(r"`([^`\n]+)`", r"\1", text)


def _indent_level(raw_indent: str) -> int:
    expanded = raw_indent.replace("\t", "  ")
    return min(len(expanded) // 2, 3)


def _is_pipe_row(line: str) -> bool:
    s = line.strip()
    return "|" in s and (s.startswith("|") or s.count("|") >= 2)


def _parse_pipe_cells(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def parse_markdown_blocks(text: str) -> list[dict[str, Any]]:
    """Parse Markdown text into structured blocks preserving fenced code verbatim."""
    blocks: list[dict[str, Any]] = []
    lines = text.splitlines()
    i = 0
    in_code = False
    code_lines: list[str] = []

    while i < len(lines):
        raw = lines[i]
        stripped = raw.strip()

        if stripped.startswith("```"):
            if in_code:
                blocks.append({"type": "code_block", "text": "\n".join(code_lines)})
                code_lines = []
                in_code = False
            else:
                in_code = True
                code_lines = []
            i += 1
            continue

        if in_code:
            code_lines.append(raw)
            i += 1
            continue

        if not stripped:
            if blocks and blocks[-1]["type"] != "blank":
                blocks.append({"type": "blank"})
            i += 1
            continue

        if _HR_RE.match(stripped) and not _BULLET_RE.match(raw):
            blocks.append({"type": "hr"})
            i += 1
            continue

        # Markdown pipe table
        if _is_pipe_row(stripped):
            rows: list[list[str]] = []
            while i < len(lines) and _is_pipe_row(lines[i].strip()):
                cur = lines[i].strip()
                if not _PIPE_SEP_RE.match(cur):
                    rows.append(_parse_pipe_cells(cur))
                i += 1
            if len(rows) >= 3:
                first_plain = ["".join(s for _, s in parse_inline_spans(c)).strip() for c in rows[0]]
                non_empty_first = [c for c in first_plain if c]
                second_plain = ["".join(s for _, s in parse_inline_spans(c)).strip() for c in rows[1]]
                if (
                    non_empty_first
                    and all(_PLACEHOLDER_HDR_RE.match(c) for c in non_empty_first)
                    and any(second_plain)
                    and not any(_NUM_CELL_RE.match(c) for c in second_plain if c)
                ):
                    rows = rows[1:]
            if rows:
                blocks.append({"type": "table", "rows": rows})
            continue

        h_match = _HEADING_RE.match(stripped)
        if h_match:
            level = min(len(h_match.group(1)), 3)
            raw_h = h_match.group(2).strip()
            blocks.append(
                {
                    "type": "heading",
                    "level": level,
                    "raw": raw_h,
                    "spans": parse_inline_spans(raw_h),
                }
            )
            i += 1
            continue

        if stripped.startswith(">"):
            quote_text = stripped.lstrip(">").strip()
            blocks.append({"type": "quote", "raw": quote_text, "spans": parse_inline_spans(quote_text)})
            i += 1
            continue

        b_match = _BULLET_RE.match(raw)
        if b_match:
            lvl = _indent_level(b_match.group(1))
            raw_b = b_match.group(2).strip()
            blocks.append(
                {
                    "type": "bullet",
                    "level": lvl,
                    "glyph": _BULLET_GLYPHS[min(lvl, len(_BULLET_GLYPHS) - 1)],
                    "raw": raw_b,
                    "spans": parse_inline_spans(raw_b),
                }
            )
            i += 1
            continue

        o_match = _ORDERED_RE.match(raw)
        if o_match:
            lvl = _indent_level(o_match.group(1))
            raw_o = o_match.group(3).strip()
            blocks.append(
                {
                    "type": "ordered",
                    "level": lvl,
                    "marker": o_match.group(2),
                    "raw": raw_o,
                    "spans": parse_inline_spans(raw_o),
                }
            )
            i += 1
            continue

        m_indent = re.match(r"^([ \t]+)(.+)$", raw.rstrip())
        if (
            m_indent
            and (m_indent.group(1).startswith("\t") or len(m_indent.group(1).replace("\t", "  ")) >= 2)
            and blocks
            and blocks[-1]["type"] in {"bullet", "ordered", "sub_line"}
        ):
            lvl = _indent_level(m_indent.group(1))
            raw_s = m_indent.group(2).strip()
            blocks.append(
                {
                    "type": "sub_line",
                    "level": lvl,
                    "raw": raw_s,
                    "spans": parse_inline_spans(raw_s),
                }
            )
            i += 1
            continue

        raw_p = raw.rstrip()
        blocks.append({"type": "paragraph", "raw": raw_p, "spans": parse_inline_spans(raw_p)})
        i += 1

    if in_code and code_lines:
        blocks.append({"type": "code_block", "text": "\n".join(code_lines)})

    while blocks and blocks[-1]["type"] == "blank":
        blocks.pop()
    return blocks


def _format_table_display(rows: list[list[str]]) -> tuple[list[str], str]:
    """Compute aligned table lines (header + rows) and separator line with right-aligned numeric cols."""
    clean_rows = [
        ["".join(s for _, s in parse_inline_spans(c)).strip() for c in row]
        for row in rows
    ]
    col_count = max((len(r) for r in clean_rows), default=1)
    widths = [
        max((len(r[col]) for r in clean_rows if col < len(r)), default=0)
        for col in range(col_count)
    ]
    numeric_cols: set[int] = set()
    if len(clean_rows) > 1:
        for col in range(col_count):
            vals = [
                r[col]
                for r in clean_rows[1:]
                if col < len(r) and r[col] and r[col] not in {"—", "–", "-"}
            ]
            if vals and sum(1 for v in vals if _NUM_CELL_RE.match(v)) / len(vals) >= 0.6:
                numeric_cols.add(col)

    formatted_lines: list[str] = []
    for r_idx, row in enumerate(clean_rows):
        cells: list[str] = []
        for c in range(col_count):
            cell_txt = row[c] if c < len(row) else ""
            if r_idx > 0 and c in numeric_cols:
                cells.append(cell_txt.rjust(widths[c]))
            else:
                cells.append(cell_txt.ljust(widths[c]))
        formatted_lines.append(" " + " │ ".join(cells).rstrip() + " ")
    sep_line = " " + "─┼─".join("─" * max(w, 3) for w in widths) + " "
    return formatted_lines, sep_line


def render_markdown_to_plain(text: str) -> str:
    """Render Markdown to clean human-readable plain text with zero raw ** or backticks."""
    out_lines: list[str] = []
    for blk in parse_markdown_blocks(text):
        btype = blk["type"]
        if btype == "blank":
            out_lines.append("")
        elif btype == "hr":
            out_lines.append("─" * 40)
        elif btype == "code_block":
            out_lines.append(blk["text"])
        elif btype == "heading":
            out_lines.append("".join(s for _, s in blk["spans"]))
        elif btype == "quote":
            out_lines.append("│ " + "".join(s for _, s in blk["spans"]))
        elif btype == "bullet":
            pad = "  " * blk["level"]
            out_lines.append(f"{pad}{blk['glyph']} " + "".join(s for _, s in blk["spans"]))
        elif btype == "ordered":
            pad = "  " * blk["level"]
            out_lines.append(f"{pad}{blk['marker']} " + "".join(s for _, s in blk["spans"]))
        elif btype == "sub_line":
            pad = "  " * blk["level"]
            out_lines.append(f"{pad}" + "".join(s for _, s in blk["spans"]))
        elif btype == "table":
            formatted_lines, sep_line = _format_table_display(blk["rows"])
            for r_idx, ln in enumerate(formatted_lines):
                out_lines.append(ln.rstrip())
                if r_idx == 0 and len(formatted_lines) > 1:
                    out_lines.append(sep_line.rstrip())
        else:
            out_lines.append("".join(s for _, s in blk["spans"]))
    return "\n".join(out_lines)


def _ensure_gtk_tags(buf: Any) -> dict[str, Any]:
    from gi.repository import Pango  # type: ignore

    table = buf.get_tag_table()
    specs: dict[str, dict[str, Any]] = {
        "h1": {"weight": Pango.Weight.BOLD, "scale": 1.28, "pixels_above_lines": 8, "pixels_below_lines": 4},
        "h2": {"weight": Pango.Weight.BOLD, "scale": 1.15, "pixels_above_lines": 6, "pixels_below_lines": 3},
        "h3": {"weight": Pango.Weight.BOLD, "scale": 1.06, "pixels_above_lines": 4, "pixels_below_lines": 2},
        "bold": {"weight": Pango.Weight.BOLD},
        "italic": {"style": Pango.Style.ITALIC},
        "bold_italic": {"weight": Pango.Weight.BOLD, "style": Pango.Style.ITALIC},
        "code": {"family": "monospace", "scale": 0.94, "background": "rgba(128,128,128,0.18)"},
        "code_block": {
            "family": "monospace",
            "scale": 0.93,
            "left_margin": 16,
            "paragraph_background": "rgba(128,128,128,0.14)",
        },
        "link": {"underline": Pango.Underline.SINGLE},
        "strike": {"strikethrough": True},
        "quote": {"style": Pango.Style.ITALIC, "left_margin": 16},
        "indent_0": {"left_margin": 6, "indent": -12},
        "indent_1": {"left_margin": 24, "indent": -12},
        "indent_2": {"left_margin": 42, "indent": -12},
        "indent_3": {"left_margin": 60, "indent": -12},
        "table_hdr": {
            "weight": Pango.Weight.BOLD,
            "family": "monospace",
            "scale": 0.93,
            "paragraph_background": "rgba(15,118,110,0.20)",
            "left_margin": 8,
            "pixels_above_lines": 4,
            "pixels_below_lines": 3,
        },
        "table_row": {
            "family": "monospace",
            "scale": 0.93,
            "left_margin": 8,
            "pixels_above_lines": 2,
            "pixels_below_lines": 2,
        },
        "table_row_alt": {
            "family": "monospace",
            "scale": 0.93,
            "paragraph_background": "rgba(128,128,128,0.09)",
            "left_margin": 8,
            "pixels_above_lines": 2,
            "pixels_below_lines": 2,
        },
        "table_sep": {
            "family": "monospace",
            "scale": 0.88,
            "foreground": "#0f766e",
            "left_margin": 8,
        },
    }
    tags: dict[str, Any] = {}
    for name, props in specs.items():
        existing = table.lookup(name)
        if existing is None:
            existing = buf.create_tag(name, **props)
        tags[name] = existing
    return tags


def render_markdown_to_gtk_buffer(buf: Any, text: str) -> None:
    """Render Markdown natively into a GTK4 TextBuffer using Gtk.TextTag styling."""
    buf.set_text("")
    tags = _ensure_gtk_tags(buf)
    blocks = parse_markdown_blocks(text)

    def insert_spans(spans: list[tuple[str, str]], base_tags: list[Any]) -> None:
        for kind, content in spans:
            if not content:
                continue
            applied = list(base_tags)
            if kind in ("bold", "italic", "bold_italic", "code", "link", "strike"):
                applied.append(tags[kind])
            end_iter = buf.get_end_iter()
            if applied:
                buf.insert_with_tags(end_iter, content, *applied)
            else:
                buf.insert(end_iter, content)

    for idx, blk in enumerate(blocks):
        if idx > 0:
            buf.insert(buf.get_end_iter(), "\n")
        btype = blk["type"]
        if btype == "blank":
            continue
        if btype == "hr":
            buf.insert(buf.get_end_iter(), "─" * 44)
        elif btype == "code_block":
            buf.insert_with_tags(buf.get_end_iter(), blk["text"], tags["code_block"])
        elif btype == "heading":
            htag = tags.get(f"h{blk['level']}", tags["h3"])
            insert_spans(blk["spans"], [htag])
        elif btype == "quote":
            buf.insert_with_tags(buf.get_end_iter(), "│ ", tags["quote"])
            insert_spans(blk["spans"], [tags["quote"]])
        elif btype == "bullet":
            itag = tags[f"indent_{min(blk['level'], 3)}"]
            buf.insert_with_tags(buf.get_end_iter(), f"{blk['glyph']} ", itag)
            insert_spans(blk["spans"], [itag])
        elif btype == "ordered":
            itag = tags[f"indent_{min(blk['level'], 3)}"]
            buf.insert_with_tags(buf.get_end_iter(), f"{blk['marker']} ", itag)
            insert_spans(blk["spans"], [itag])
        elif btype == "sub_line":
            itag = tags[f"indent_{min(blk['level'], 3)}"]
            insert_spans(blk["spans"], [itag])
        elif btype == "table":
            formatted_lines, sep_line = _format_table_display(blk["rows"])
            for r_idx, line_txt in enumerate(formatted_lines):
                if r_idx > 0:
                    buf.insert(buf.get_end_iter(), "\n")
                row_tag = (
                    tags["table_hdr"]
                    if r_idx == 0
                    else (tags["table_row_alt"] if r_idx % 2 == 0 else tags["table_row"])
                )
                buf.insert_with_tags(buf.get_end_iter(), line_txt, row_tag)
                if r_idx == 0 and len(formatted_lines) > 1:
                    buf.insert(buf.get_end_iter(), "\n")
                    buf.insert_with_tags(buf.get_end_iter(), sep_line, tags["table_sep"])
        else:
            insert_spans(blk["spans"], [])
