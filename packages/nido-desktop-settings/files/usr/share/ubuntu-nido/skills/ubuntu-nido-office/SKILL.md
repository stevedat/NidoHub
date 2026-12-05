---
name: ubuntu-nido-office
description: >-
  Read, inspect, create, format, audit, convert, merge, live-print/PDF, PKCS#11
  USB-Token sign, and visually render Word (.docx), Excel (.xlsx), PowerPoint
  (.pptx), PDF (.pdf), Markdown (.md), and HTML (.html) documents on NidoOS
  using the native nidooffice CLI and MCP server with JSON output and full
  Vietnamese UTF-8 typography.
---

# NidoOS Office CLI (`nidooffice`)

Use `nidooffice` whenever the user asks to inspect, summarize, draft, format, audit, convert, or print Office documents (`.docx`, `.xlsx`, `.pptx`, `.pdf`) from the terminal or CLI agents on NidoOS.

## 1. Preflight & Engine Mode

Check CLI availability and installed capabilities before running commands:

```bash
nidooffice --version
nidooffice capabilities --json
```

`/usr/bin/nidooffice` automatically delegates to the full NidoOffice Desktop CLI at `/opt/NidoOffice/resources/cli/nidooffice` when installed. If Desktop is absent or `NIDOOFFICE_FORCE_PYTHON=1` is set, it falls back to the standalone Python OOXML engine (`/usr/lib/nidooffice-cli/engine.py`, basic commands only).

## 2. Discover Op Schemas First (`guide`)

Never guess op names, parameters, or slide spec geometry—query the live built-in manual:

```bash
nidooffice guide docs --json
nidooffice guide sheets --json
nidooffice guide slides spec
nidooffice guide slides design
nidooffice guide slides table
```

Pass `--index` for a compact listing or a topic/op name to narrow any domain.

## 3. Inspect & Read Existing Files

```bash
nidooffice info <file> --json
nidooffice read <file> --json
nidooffice selection <file> --json
```

Domain readers return block indexes, element IDs, cell coordinates, and text layers:

```bash
nidooffice docs read <file.docx> [--range a-b] [--html] [--full] --json
nidooffice sheet read <file.xlsx> [--sheet <name>] [--range A1:D20] [--stats] [--formats] --json
nidooffice slides read <file.pptx> [--slide <n>] [--units px] [--full] --json
nidooffice pdf read <file.pdf> [--page <n> | --range a-b] [--full] --json
```

## 4. Word (`.docx`) — Create, Format, Compare & Check

Create a document from Markdown (`--from report.md` or `-`) or a restricted-HTML fragment (`fragment.html`):

```bash
nidooffice create --type docx --from <report.md|fragment.html|-> --out <out.docx> [--force] --json
```

- **Restricted HTML allowed tags:** `h1`–`h6`, `p`, `ul`, `ol`, `li`, `strong`, `em`, `u`, `s`, `a`, `br`, `table`, `thead`, `tbody`, `tr`, `th`, `td`, `pre`, `code`, `blockquote`, and `<formula>LaTeX</formula>`. Do **not** include `<html>`, `<body>`, or `<hr/>` (represent horizontal dividers as `<p> </p>` and apply bottom border via `setParagraphFormat`).
- **Format & polish post-create:** read block indexes with `docs read`, then apply batch ops:

```bash
nidooffice docs apply <out.docx> --ops <ops.json|-> [--dry-run] [--force] --json
nidooffice docs check <out.docx> --json
nidooffice docs compare <orig.docx> <rev.docx> --out <redline.docx> --json
```

Common `docs apply` ops: `set_page_setup` (`paper`, `orientation`, `margins`), `setFont` (`Be Vietnam Pro`), `setParagraphFormat` (`lineSpacing`, `borders: "b"`), `setTableCellFormat` (`width`, `fill`, `borders`), `set_header_footer` (`Trang {PAGE} / {NUMPAGES}`), `insert_image`, `insert_chart`, `define_style`, and `add_comment`.

## 5. Excel (`.xlsx`) — Multi-Sheet, Formulas, Styling & Charts

Build workbooks from CSV, Markdown pipe tables, a 2-D array, or a multi-sheet JSON payload (`strings starting with "="` become real formulas):

```json
{
  "sheets": [
    {
      "name": "Doanh thu",
      "rows": [
        ["Hạng mục", "Số tiền"],
        ["Dịch vụ", 5000000],
        ["Tổng cộng", "=SUM(B2:B2)"]
      ]
    }
  ]
}
```

```bash
nidooffice create --type xlsx --from <table.json|data.csv|table.md|-> [--header] [--decimal ,] --out <out.xlsx> [--force] --json
nidooffice sheet apply <out.xlsx> --ops <ops.json|-> [--dry-run] [--force] --json
nidooffice sheet check <out.xlsx> --json
nidooffice sheet links <out.xlsx> --json
```

`sheet apply` supports workbook ops (`merge_cells`, `format_range`, `set_col_width`, `set_row_height`, `set_freeze`, `set_filter`, `add_chart`, `set_page_setup`) as well as `--cells <cells.json>` for direct cell writes.

## 6. PowerPoint (`.pptx`) — Spec Decks, Native Tables & Layout Audit

Build 16:9 presentations (`1280x720` px canvas) from a deck spec JSON (`pages` array), a folder of per-page specs (`--outline outline.json`), or slide ops JSON:

```bash
nidooffice create --type pptx --spec <deck.json|pages_dir|-> [--outline <outline.json>] --out <out.pptx> [--audit] [--render <dir>] [--force] --json
nidooffice create --type pptx --ops <ops.json|-> --out <out.pptx> [--force] --json
```

- **Native tables & charts:** a `--spec` page has no native table element—insert real tables/charts via `nidooffice slides apply` (`addTable`, `addChart`), inspect `detail.pages[].elements[]` in `slides read` to get `e_*` element IDs, then populate/style them with `setTableStyle` and `setTableCell` (avoid drawing fake tables out of shapes).
- **Audit & targeted rebuild:**

```bash
nidooffice slides check <outline.json|page.json> --json
nidooffice slides audit <out.pptx> --json
nidooffice slides apply <out.pptx> --ops <ops.json|-> [--force] --json
nidooffice slides replace <out.pptx> --slide <n> --spec <page.json> --json
```

## 7. PDF (`.pdf`), Convert, Merge, Visual Render & GUI Open

For rich PDFs, generate and style a `.docx` first, then print it through the NidoOffice renderer:

```bash
nidooffice create --type pdf --from <source.docx|.xlsx|.pptx|.md|.html> --out <out.pdf> [--force] --json
nidooffice pdf compress <in.pdf> --out <out.pdf> [--max-mb <n>] [--quality 75] [--force] --json
nidooffice convert <file> --to <pdf|docx|xlsx|pptx|md|html|csv> [--out <path>] [--force] --json
nidooffice merge <template.docx|pptx|xlsx> --data <values.json|-> --out <out> [--strict] [--force] --json
```

Verify layout visually before finishing important deliverables, and open in NidoOffice Desktop (all 6 apps: Docs, Sheets, Slides, PDF with PKCS#11 USB Token signing, Markdown, and HTML, with Live Print Preview & CUPS/Print-to-PDF) only when requested:

```bash
nidooffice render <file> --out <png_dir> [--page <n>] [--scale 2] [--grid] --json
nidooffice open <file> [--slide <n> [--el <id>] | --block <n> | --range Sheet!A1:D5 | --page <n>]
nidooffice mcp   # Expose NidoOffice CLI as a local stdio MCP server
```

## 8. Guardrails & Standalone Fallback

- **Always pass `--json`** when automating. Exit codes: `0` ok, `1` usage/rejected op, `2` file missing/exists/open in GUI, `3` conversion failed, `4` app not available. Inspect `status`, `error`, `suggestion`, and `detail.failures[]`.
- **`apply` batches are atomic by default:** use `--dry-run` to validate, `--best-effort` / `--stop-on-error` when partial writes are acceptable, and `--force` if overwriting or editing a file open in the GUI.
- **Vietnamese typography:** prefer `Be Vietnam Pro` or `Noto Sans` in Word/PowerPoint ops for consistent diacritics on NidoOS.
- **Standalone Python fallback (`NIDOOFFICE_FORCE_PYTHON=1` or Desktop absent):** supports `info`, `read`, and basic `create --type docx|xlsx --from -` only. `.pptx`, `.pdf`, `apply`, `convert`, `merge`, `slides`, `sheet`, `docs`, and `render` require NidoOffice Desktop installed.
