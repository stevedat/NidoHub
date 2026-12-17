<p align="center">
  <img src="branding/logo-nidoos.svg" width="96" alt="NidoOS" />
</p>

<h1 align="center">NidoOS</h1>

<p align="center">
  <strong>English</strong> · <a href="docs/README.vi.md">Tiếng Việt</a> · <a href="https://nidoos.nido-holdings.com">Website</a> · <a href="CHANGELOG.md">Changelog</a> · <a href="https://nidoos.nido-holdings.com/en/rss.xml">RSS</a>
</p>

**NidoOS** is a free-to-use, global AI-native Linux desktop operating system built on Ubuntu 26.04 LTS with **GNOME Wayland (Nido Calm Shell)**, **SenBoard** global multilingual keyboard (15+ languages on native IBus), **NidoOffice**, **NidoBox**, **Geary + Himalaya AI Email**, and **NidoAgent** built in.

- **Official Website:** [nidoos.nido-holdings.com](https://nidoos.nido-holdings.com) ([Tiếng Việt](https://nidoos.nido-holdings.com/vi/))
- **Official APT Repository:** [apt.nido-holdings.com](https://apt.nido-holdings.com/) (GPG-signed `resolute` & `noble`, `amd64` & `arm64`)
- **Release Feeds:** [English RSS](https://nidoos.nido-holdings.com/en/rss.xml) · [GitHub Releases Atom](https://github.com/stevedat/NidoHub/releases.atom)
- **Community & Support:** [GitHub Issues](https://github.com/stevedat/NidoHub/issues) · [GitHub Discussions](https://github.com/stevedat/NidoHub/discussions)

<p align="center">
  <img src="docs/screenshots/en/desktop.webp" alt="NidoOS 0.2.1 LTS — Nido Calm Shell Desktop" width="900" />
</p>

<table>
  <tr>
    <td align="center"><img src="docs/screenshots/en/nidohub-ai.webp" alt="NidoHub — Explicit AI ON/OFF &amp; Offline Ollama + Cloud Accounts" width="290" /><br /><sub>NidoHub — Explicit AI ON/OFF</sub></td>
    <td align="center"><img src="docs/screenshots/en/nidooffice.webp" alt="NidoOffice — Native OOXML Editor with Integrated Nido AI" width="290" /><br /><sub>NidoOffice — Integrated Nido AI</sub></td>
    <td align="center"><img src="docs/screenshots/en/about.webp" alt="Settings — About NidoOS 0.2.1 LTS" width="290" /><br /><sub>NidoOS 0.2.1 LTS System Details</sub></td>
  </tr>
</table>

## Downloads

| Architecture | Installer (Fast Edge CDN) | Target Hardware |
| :--- | :--- | :--- |
| **`amd64` (`x86_64`)** | [**NidoOS-desktop-amd64.iso**](https://pub-1972d169061247c2aec05aa7ba69026f.r2.dev/latest/NidoOS-desktop-amd64.iso) | Intel / AMD PCs & Laptops (Recommended) |
| **`arm64` (`aarch64`)** | [**NidoOS-desktop-arm64.iso**](https://pub-1972d169061247c2aec05aa7ba69026f.r2.dev/latest/NidoOS-desktop-arm64.iso) | Apple Silicon VMs & ARM64 systems (Beta) |

Verify checksums with [`SHA256SUMS.txt`](https://pub-1972d169061247c2aec05aa7ba69026f.r2.dev/latest/SHA256SUMS.txt):

```sh
sha256sum -c SHA256SUMS.txt
```

> **Release metadata & package lists:** Atomic dual-arch release pointer (version, commit SHA, immutable URLs, checksums, and Debian package manifest links): [`latest.json`](https://pub-1972d169061247c2aec05aa7ba69026f.r2.dev/latest.json).

## Installation & VM Quickstart

1. **Flash or attach ISO:** Write the ISO to an 8 GB+ USB drive using Ventoy, BalenaEtcher, Rufus (DD mode), or `dd`. For virtual machines (QEMU/KVM, VirtualBox, VMware, UTM), allocate at least **6 GB RAM** (8 GB recommended), **25 GB disk**, and **UEFI**.
2. **Choose boot language:** GRUB boots **English** (`Start NidoOS`) by default for international testers and VMs, with **`Start NidoOS (Vietnamese)`** directly beneath it. You can also switch languages on the first screen of the graphical installer.
3. **First-login AI choice:** Live ISO sessions skip onboarding so you can test or install immediately. After installation, NidoHub prompts once to turn **AI ON** (local Ollama or cloud accounts) or **AI OFF** completely.
4. **Stay updated:** System security updates come from official Ubuntu LTS archives and NidoOS packages update via `apt.nido-holdings.com` (`sudo apt update && sudo apt upgrade`).

## System Requirements

| Component | Official Minimum | Recommended |
| :--- | :--- | :--- |
| **Intel CPU** | Core i3/i5/i7 Gen 6 (Skylake)+ | Core i Gen 8+ / Core Ultra |
| **AMD CPU** | Ryzen 1000+ | Ryzen 2000+ |
| **RAM** | 6 GB (4 GB experimental only) | 8–16 GB+ |
| **Storage** | 25 GB SSD | 64 GB+ SSD |
| **Graphics** | Compatible integrated GPU | Hardware-accelerated GPU |
| **Architecture & Firmware** | 64-bit `x86_64` or standard UEFI `ARM64` (Apple Silicon VM, Snapdragon X) | UEFI + TPM 2.0 |

- **NidoOS Standard (`Gen 6+ / Ryzen 1000+`, `6–8 GB RAM`):** Designed for offices, schools, NidoOffice, Geary Email, and everyday desktop workflows — includes full Cloud AI (`NidoAgent`, `NidoOffice AI`, `NidoBox OCR`) via OAuth/API.
- **NidoOS AI — Local Offline (`Gen 8+ / Ryzen 2000+`, `16 GB+ RAM`):** Recommended for running local Ollama models offline (model size and speed depend on available RAM and GPU/NPU).
- **Older `x86_64` CPUs:** Intel Core i Gen 1–4 are not officially supported; Gen 5 is experimental only.

## Highlights

- **NidoOS Minimal Desktop (Nido Calm Shell):** Clean GNOME Wayland desktop (floating bottom Stage Capsule, 1-page organized App Grid, adaptive Obsidian/Mist Jade themes, GDM, Nautilus, PipeWire) with crisp static `Be Vietnam Pro` + `Noto Sans` typography, zero Canonical/Ubuntu desktop branding or telemetry clutter, and full package compatibility via `nido-desktop`.
- **SenBoard Global Multilingual Keyboard (IBus):** Built-in multilingual input engine ([senboard.app](https://senboard.app)) supporting 15+ languages with US/EU/JIS keyboard parity across Wayland and X11 on first login (`Super+Space`) — zero manual configuration required.
- **Mandatory AI ON/OFF Setup:** First-login guided onboarding (runs automatically after installation, staying unobtrusive during the Live ISO installer) lets users turn AI ON (signing in to at least one provider: Google/Gemini, ChatGPT, or Claude, plus optional API keys) or turn AI OFF completely.
- **Lightweight AI-Ready Email (`Geary` + `Himalaya CLI`):** Replaces heavy Thunderbird Snap with native GTK **Geary** plus the **Himalaya CLI** and `ubuntu-nido-email` OS skill so NidoAgent can summarize inboxes, inspect attachments with NidoOffice, and prepare safe Drafts.
- **NidoOffice Suite:** Pre-installed default AI-native office suite for Word (`.docx`), Excel (`.xlsx`), PowerPoint (`.pptx`), PDF (including PAdES PKCS#11 USB Token signing), and Markdown — replacing LibreOffice out of the box.
- **NidoBox Suite:** Native GTK4/Libadwaita & Rust utilities (`Super+Shift+S` Capture Studio + offline OCR, NidoDrop LAN QR transfer, Batch Image, UTF-8/CJK-safe Archive, and 1-click NTFS dirty-bit unlock).
- **NidoAgent:** Trigger AI-assisted tasks from keyboard (`Super+Shift+A`), terminal (`nidoagent`), dock/hub, or Files.

## Build

```sh
make check && make packages && make iso
# Fast local ARM64 build (cached base ISO + ext4 workspace + zstd level 1)
EXT_DIR=/path/to/external-workspace make iso-arm64-fast
```

## Trademark & License

- **Free Desktop Distribution & Dual-Layer Terms:** Governed by [LICENSE](LICENSE). NidoOS desktop ISOs are free to download, verify, boot, install, use, and update worldwide; OS build recipes under [`iso-builder/`](iso-builder/LICENSE) are open-source under the **Apache License 2.0**; first-party compiled Nido applications remain proprietary to Nido Holdings (`All Rights Reserved`, free for desktop use on NidoOS).
- **Third-Party Provenance:** All aggregated open-source packages remain governed by their original upstream licenses as documented in [THIRD_PARTY_PROVENANCE.md](THIRD_PARTY_PROVENANCE.md).
- **Security & Releases:** [docs/SECURITY.md](docs/SECURITY.md) · [CHANGELOG.md](CHANGELOG.md) · [Website Repo](https://github.com/stevedat/nidoos-website).
- NidoOS is an independent distribution built on Ubuntu LTS packages and is not affiliated with or endorsed by Canonical Ltd. Ubuntu is a registered trademark of Canonical Ltd.
