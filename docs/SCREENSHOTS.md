# Real Screenshots Guide (README & Official Website)

To keep DistroWatch reviewers and new users confident in what NidoOS looks like on real hardware/VMs, capture **4 real, unedited desktop screenshots** at **1920x1080** (or 2560x1440 scaled 1x/2x) and convert them to `.webp` (quality 86, max width 1920px).

## Required Filenames

Save optimized `.webp` captures to `assets/screenshots/` in the [`nidoos-website`](https://github.com/stevedat/nidoos-website) repository (for `https://nidoos.nido-holdings.com`) and optionally copy `desktop.webp` into `branding/` or `docs/` if embedding in `README.md`:

| Filename | What to capture |
| :--- | :--- |
| `desktop.webp` | Clean Nido Calm Shell desktop (Ha Long Jade wallpaper, Top Bar with Nido Menu + NidoBox + SenBoard/Sen Việt badge, floating Nido Stage Capsule) |
| `nidohub-ai.webp` | NidoHub Control Center showing the explicit **AI ON/OFF** toggle / provider setup |
| `nidooffice.webp` | NidoOffice open with a sample `.docx` / `.xlsx` or PDF document |
| `senboard-box.webp` | NidoBox utility window or `Super+Shift+S` Capture/OCR alongside SenBoard (EN) / Sen Việt (VI) input |

## Quick Optimization Command

If you have captured `.png` files in a temporary folder (e.g. `~/Pictures/nidoos-shots/`):

```sh
OUT_DIR=../nidoos-website/assets/screenshots
mkdir -p "$OUT_DIR"
for name in desktop nidohub-ai nidooffice senboard-box; do
  python3 -c "
import os
from PIL import Image
im = Image.open(os.path.expanduser('~/Pictures/nidoos-shots/${name}.png'))
im.thumbnail((1920, 1200))
im.save('${OUT_DIR}/${name}.webp', 'WEBP', quality=86, method=6)
"
done
```

Once those `.webp` files are pushed to `stevedat/nidoos-website`:
1. **Website (`https://nidoos.nido-holdings.com`)** auto-deploys via Vercel and renders the real screenshots inside the hero showcase with zero HTML edits needed.
2. **README (`README.md` & `docs/README.vi.md`)** can reference the verified `.webp` screenshots cleanly (Gate 7 permits `.webp` without orphan `.png`/`.svg` issues).
