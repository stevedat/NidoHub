# DistroWatch Submission & Release Readiness Guide

This guide tracks the final operational steps to deploy the official NidoOS website, publish a tagged release with package manifests, and submit **NidoOS** to DistroWatch (`distro@distrowatch.com`).

## 1. Deploy Official Website (`https://nidoos.nido-holdings.com`)

The static bilingual website lives in `website/` (English primary at `/`, Vietnamese at `/vi/`, RSS feeds at `/en/rss.xml` and `/vi/rss.xml`).

1. In your Vercel dashboard, create/connect a project pointing to `stevedat/NidoHub` with:
   - **Root Directory:** `website`
   - **Framework Preset:** `Other` (no build step required; `website/vercel.json` handles clean URLs, redirects, and RSS headers)
   - **Custom Domain:** `nidoos.nido-holdings.com`
2. Verify live endpoints after deployment:
   ```sh
   curl -fsSI https://nidoos.nido-holdings.com/
   curl -fsSI https://nidoos.nido-holdings.com/vi/
   curl -fsSI https://nidoos.nido-holdings.com/en/rss.xml
   curl -fsSI https://nidoos.nido-holdings.com/sitemap.xml
   ```

## 2. Publish Tagged Release with `.manifest` & Bilingual GRUB ISO

Before emailing DistroWatch, cut a clean tagged release so the live ISO contains:
- `HOME_URL="https://nidoos.nido-holdings.com"` in `/etc/os-release`
- Bilingual GRUB boot menu (`Start NidoOS 0.2.1` English default + `Start NidoOS 0.2.1 (Vietnamese)`)
- Exported Debian package lists (`NidoOS-desktop-amd64.manifest` and `NidoOS-desktop-arm64.manifest`)
- Official GitHub Release entry (`https://github.com/stevedat/NidoHub/releases`)

```sh
git tag -a v0.2.1 -m "NidoOS 0.2.1 (Ubuntu 26.04 LTS Dual-Arch Release)"
git push origin v0.2.1
```

After `build-iso.yml` succeeds and QEMU/VM tests pass on both English (`en_US.UTF-8`) and Vietnamese (`vi_VN.UTF-8`) boot paths:
1. Run the `Promote NidoOS ISO` (`promote-iso.yml`) workflow against the verified release prefix (`releases/v0.2.1`).
2. Re-deploy the static APT repository (`make release-apt-native-deploy`) so `https://apt.nido-holdings.com/` serves the new human-readable `index.html`.
3. *(Optional, recommended)* Upload the same verified ISOs + `SHA256SUMS.txt` + `.manifest` files to a SourceForge mirror (`https://sourceforge.net/projects/nidoos/files/v0.2.1/`) and bind a custom download domain (e.g., `downloads.nido-holdings.com`) to the public ISO bucket.

## 3. Pre-Submission Checklist

- [ ] `https://nidoos.nido-holdings.com/` returns HTTP 200 in English and `/vi/` in Vietnamese.
- [ ] `https://nidoos.nido-holdings.com/en/rss.xml` validates and lists the current release.
- [ ] Direct `amd64` and `arm64` ISO downloads return HTTP 200 and match `SHA256SUMS.txt`.
- [ ] `NidoOS-desktop-amd64.manifest` and `NidoOS-desktop-arm64.manifest` return HTTP 200.
- [ ] Fresh VM test (VirtualBox or QEMU, 6–8 GB RAM, UEFI) boots directly into English via default GRUB entry, completes installation, and allows 1-click **Turn AI OFF** on first login.
- [ ] GitHub Release `v0.2.1` is published with changelog and checksums.

## 4. Submission Email Template

Send to **`distro@distrowatch.com`** (reference: https://distrowatch.com/dwres.php?resource=submit).

> **Important DistroWatch etiquette:** Do **not** run social media campaigns asking users to mass-vote or spam DistroWatch's waiting list. Maintain regular, honest releases and responsive issue tracking instead.

```text
Subject: New Distribution Submission: NidoOS

Dear DistroWatch Team,

I would like to submit NidoOS for consideration on the DistroWatch waiting list.

1. Distribution Name: NidoOS
2. Official Website: https://nidoos.nido-holdings.com
3. Direct ISO Download (v0.2.1):
   - amd64: https://pub-1972d169061247c2aec05aa7ba69026f.r2.dev/releases/v0.2.1/NidoOS-desktop-amd64.iso
   - arm64: https://pub-1972d169061247c2aec05aa7ba69026f.r2.dev/releases/v0.2.1/NidoOS-desktop-arm64.iso
   - SHA256SUMS: https://pub-1972d169061247c2aec05aa7ba69026f.r2.dev/releases/v0.2.1/SHA256SUMS.txt
   - Package Manifest (amd64): https://pub-1972d169061247c2aec05aa7ba69026f.r2.dev/releases/v0.2.1/NidoOS-desktop-amd64.manifest
   - Release Metadata: https://pub-1972d169061247c2aec05aa7ba69026f.r2.dev/latest.json
4. Source Repository, Issue Tracker & Feeds:
   - GitHub: https://github.com/stevedat/NidoHub
   - Releases RSS (English): https://nidoos.nido-holdings.com/en/rss.xml
   - Releases Atom: https://github.com/stevedat/NidoHub/releases.atom
   - Official APT Repository: https://apt.nido-holdings.com/

Description:
NidoOS is an independent desktop Linux distribution originating from Vietnam, built on Ubuntu 26.04 LTS (resolute) with a streamlined GNOME Wayland desktop (Nido Calm Shell) for both amd64 and arm64 architectures. Its focus is local-first, AI-assisted productivity while retaining full standard Ubuntu APT compatibility and security updates.

Key technical components include:
- A loopback-only centralized AI gateway (nidoai-gateway, 127.0.0.1:18090, AppArmor-confined) supporting optional offline Ollama models or cloud providers, paired with an explicit post-install AI ON/OFF choice (suppressed during Live ISO sessions).
- **SenBoard Global Multilingual Keyboard (15+ languages):** Native GNOME IBus input engine with US/EU/JIS keyboard parity on Wayland and X11, paired with English-first GRUB boot (plus secondary locale boot option and full multilingual installer selection).
- Integrated desktop applications (NidoOffice, NidoBox, NidoHub) and lightweight email (Geary + Himalaya CLI), replacing heavy pre-seeded Snaps.
- Open-source OS build recipes (Apache-2.0 under iso-builder/), free end-user desktop distribution terms, and a GPG-signed APT repository with Btrfs snapshot support.

Thank you for your time and consideration. Please let us know if any additional testing notes or package lists would be helpful.

Best regards,
Dat Tran
NidoOS Project
https://nidoos.nido-holdings.com
```
