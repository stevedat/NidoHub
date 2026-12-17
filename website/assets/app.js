(function () {
  "use strict";

  const LATEST_JSON_URL = "https://pub-1972d169061247c2aec05aa7ba69026f.r2.dev/latest.json";

  const state = {
    arch: "amd64",
    releaseId: "v0.2.1-20261217-7284aae",
    version: "0.2.1",
    ubuntuVersion: "26.04",
    checksumsUrl: "https://pub-1972d169061247c2aec05aa7ba69026f.r2.dev/releases/v0.2.1-20261217-7284aae/SHA256SUMS.txt",
    manifestUrl: "https://pub-1972d169061247c2aec05aa7ba69026f.r2.dev/releases/v0.2.1-20261217-7284aae/release-manifest.json",
    artifacts: {
      amd64: {
        url: "https://pub-1972d169061247c2aec05aa7ba69026f.r2.dev/releases/v0.2.1-20261217-7284aae/NidoOS-desktop-amd64.iso",
        sizeBytes: 5636988928,
        sha256: "2df3638d7a50f96e6ee7c5bd0a3e6e0e42b74930452653c02ce3f0d6a701abd8",
        pkgManifestUrl: "",
      },
      arm64: {
        url: "https://pub-1972d169061247c2aec05aa7ba69026f.r2.dev/releases/v0.2.1-20261217-7284aae/NidoOS-desktop-arm64.iso",
        sizeBytes: 3760740352,
        sha256: "09467cc3076688fa2be702d643e6d63882067d4193b3c24022656beead7f803b",
        pkgManifestUrl: "",
      },
    },
  };

  function formatGiB(bytes) {
    return bytes ? (bytes / 1024 ** 3).toFixed(2) + " GiB" : "";
  }

  function renderDownloadState() {
    const art = state.artifacts[state.arch] || state.artifacts.amd64;
    const dl = document.querySelector("[data-primary-download]");
    const sizeEl = document.querySelector("[data-primary-size]");
    const shaEl = document.querySelector("[data-active-sha]");
    const copyShaBtn = document.querySelector("[data-copy-active-sha]");
    const pkgMfLink = document.querySelector("[data-active-pkg-manifest]");

    document.querySelectorAll("[data-release-version]").forEach((el) => {
      el.textContent = state.version;
    });
    document.querySelectorAll("[data-ubuntu-version]").forEach((el) => {
      el.textContent = state.ubuntuVersion;
    });
    document.querySelectorAll("[data-checksums-link]").forEach((el) => {
      el.setAttribute("href", state.checksumsUrl);
    });
    document.querySelectorAll("[data-release-manifest-link]").forEach((el) => {
      el.setAttribute("href", state.manifestUrl);
    });

    if (dl && art.url) dl.setAttribute("href", art.url);
    if (sizeEl && art.sizeBytes) sizeEl.textContent = formatGiB(art.sizeBytes);
    if (shaEl && art.sha256) shaEl.textContent = art.sha256;
    if (copyShaBtn && art.sha256) copyShaBtn.setAttribute("data-copy-value", art.sha256);

    if (pkgMfLink) {
      if (art.pkgManifestUrl) {
        pkgMfLink.setAttribute("href", art.pkgManifestUrl);
        pkgMfLink.removeAttribute("hidden");
      } else {
        pkgMfLink.setAttribute("hidden", "");
      }
    }
  }

  function initArchSwitch() {
    const buttons = document.querySelectorAll(".arch-btn[data-arch]");
    buttons.forEach((btn) => {
      btn.addEventListener("click", () => {
        state.arch = btn.getAttribute("data-arch") || "amd64";
        buttons.forEach((b) => b.setAttribute("aria-pressed", String(b === btn)));
        renderDownloadState();
      });
    });
  }

  function initThemeToggle() {
    const root = document.documentElement;
    const btn = document.querySelector("[data-theme-toggle]");
    if (!btn) return;

    const saved = window.localStorage.getItem("nidoos-theme");
    if (saved === "light" || saved === "dark") {
      root.setAttribute("data-theme", saved);
    }

    function syncIcon() {
      const isLight = root.getAttribute("data-theme") === "light";
      btn.setAttribute("aria-pressed", String(isLight));
      const moon = btn.querySelector("[data-icon-moon]");
      const sun = btn.querySelector("[data-icon-sun]");
      if (moon && sun) {
        moon.hidden = !isLight;
        sun.hidden = isLight;
      }
    }

    syncIcon();
    btn.addEventListener("click", () => {
      const next = root.getAttribute("data-theme") === "light" ? "dark" : "light";
      root.setAttribute("data-theme", next);
      window.localStorage.setItem("nidoos-theme", next);
      syncIcon();
    });
  }

  function initShowcase() {
    const buttons = document.querySelectorAll(".tab-btn[data-shot]");
    const cards = document.querySelectorAll("[data-shot-panel]");
    const realImg = document.querySelector("[data-real-screenshot]");
    const fallbackUi = document.querySelector("[data-fallback-ui]");
    const noteEl = document.querySelector("[data-showcase-note]");
    const assetBase = document.body.getAttribute("data-asset-base") || "./assets";

    function loadShot(name) {
      cards.forEach((c) => {
        c.hidden = c.getAttribute("data-shot-panel") !== name;
      });
      if (!realImg || !fallbackUi) return;

      const probe = new Image();
      const src = `${assetBase}/screenshots/${name}.webp`;
      probe.onload = () => {
        realImg.src = src;
        realImg.hidden = false;
        fallbackUi.hidden = true;
        if (noteEl && noteEl.getAttribute("data-real-note")) {
          noteEl.textContent = noteEl.getAttribute("data-real-note");
        }
      };
      probe.onerror = () => {
        realImg.hidden = true;
        fallbackUi.hidden = false;
      };
      probe.src = src;
    }

    buttons.forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.getAttribute("data-shot");
        buttons.forEach((b) => b.setAttribute("aria-selected", String(b === btn)));
        if (target) loadShot(target);
      });
    });

    loadShot("desktop");
  }

  function initCopyButtons() {
    document.querySelectorAll("[data-copy-value]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const val = btn.getAttribute("data-copy-value") || "";
        const orig = btn.getAttribute("data-orig") || btn.textContent;
        btn.setAttribute("data-orig", orig);
        const done = btn.getAttribute("data-copied-label") || "Copied";
        try {
          await navigator.clipboard.writeText(val);
          btn.textContent = done;
          window.setTimeout(() => {
            btn.textContent = orig;
          }, 1600);
        } catch {
          // Clipboard unavailable
        }
      });
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    initThemeToggle();
    initArchSwitch();
    initShowcase();
    initCopyButtons();
    renderDownloadState();

    fetch(LATEST_JSON_URL, { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((ptr) => {
        if (!ptr || !ptr.artifacts) return;
        state.version = ptr.version || state.version;
        state.ubuntuVersion = ptr.ubuntu_version || state.ubuntuVersion;
        state.releaseId = ptr.release_id || state.releaseId;
        state.checksumsUrl = ptr.checksums_url || state.checksumsUrl;
        state.manifestUrl = ptr.manifest_url || state.manifestUrl;
        ["amd64", "arm64"].forEach((arch) => {
          const a = ptr.artifacts[arch];
          if (!a) return;
          state.artifacts[arch] = {
            url: a.url || state.artifacts[arch].url,
            sizeBytes: a.size_bytes || state.artifacts[arch].sizeBytes,
            sha256: a.sha256 || state.artifacts[arch].sha256,
            pkgManifestUrl: a.package_manifest_url || "",
          };
        });
        renderDownloadState();
      })
      .catch(() => {
        // Fallback baked metadata stays valid
      });
  });
})();
