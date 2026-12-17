(function () {
  "use strict";

  const LATEST_JSON_URL = "https://pub-1972d169061247c2aec05aa7ba69026f.r2.dev/latest.json";

  function formatGiB(bytes) {
    if (!bytes || typeof bytes !== "number") return "";
    return (bytes / (1024 ** 3)).toFixed(2) + " GiB";
  }

  function hydrateFromPointer(ptr) {
    if (!ptr || !ptr.artifacts) return;
    const version = ptr.version || "0.2.1";
    const releaseId = ptr.release_id || ("v" + version);
    const ubuntuVer = ptr.ubuntu_version || "26.04";

    document.querySelectorAll("[data-release-version]").forEach((el) => {
      el.textContent = version;
    });
    document.querySelectorAll("[data-release-id]").forEach((el) => {
      el.textContent = releaseId;
    });
    document.querySelectorAll("[data-ubuntu-version]").forEach((el) => {
      el.textContent = ubuntuVer;
    });

    if (ptr.checksums_url) {
      document.querySelectorAll("[data-checksums-link]").forEach((el) => {
        el.setAttribute("href", ptr.checksums_url);
      });
    }
    if (ptr.manifest_url) {
      document.querySelectorAll("[data-release-manifest-link]").forEach((el) => {
        el.setAttribute("href", ptr.manifest_url);
      });
    }

    ["amd64", "arm64"].forEach((arch) => {
      const art = ptr.artifacts[arch];
      if (!art) return;
      document.querySelectorAll(`[data-iso-link="${arch}"]`).forEach((el) => {
        if (art.url) el.setAttribute("href", art.url);
      });
      document.querySelectorAll(`[data-iso-size="${arch}"]`).forEach((el) => {
        if (art.size_bytes) el.textContent = formatGiB(art.size_bytes);
      });
      document.querySelectorAll(`[data-iso-sha="${arch}"]`).forEach((el) => {
        if (art.sha256) el.textContent = art.sha256;
      });
      document.querySelectorAll(`[data-copy-sha="${arch}"]`).forEach((btn) => {
        if (art.sha256) btn.setAttribute("data-copy-value", art.sha256);
      });
      if (art.package_manifest_url) {
        document.querySelectorAll(`[data-pkg-manifest-link="${arch}"]`).forEach((el) => {
          el.setAttribute("href", art.package_manifest_url);
          el.removeAttribute("hidden");
        });
      }
    });
  }

  function initInteractiveStage() {
    const buttons = document.querySelectorAll(".capsule-btn[data-stage-tab]");
    const panels = document.querySelectorAll("[data-stage-panel]");
    if (!buttons.length || !panels.length) return;

    buttons.forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.getAttribute("data-stage-tab");
        buttons.forEach((b) => b.setAttribute("aria-selected", String(b === btn)));
        panels.forEach((p) => {
          if (p.getAttribute("data-stage-panel") === target) {
            p.removeAttribute("hidden");
          } else {
            p.setAttribute("hidden", "");
          }
        });
      });
    });
  }

  function initCopyButtons() {
    document.querySelectorAll("[data-copy-value]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const val = btn.getAttribute("data-copy-value") || "";
        const orig = btn.getAttribute("data-orig-label") || btn.textContent;
        btn.setAttribute("data-orig-label", orig);
        const copiedLabel = btn.getAttribute("data-copied-label") || "Copied";
        try {
          await navigator.clipboard.writeText(val);
          btn.textContent = copiedLabel;
          window.setTimeout(() => {
            btn.textContent = orig;
          }, 1800);
        } catch {
          // Fallback: ignore if clipboard API unavailable
        }
      });
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    initInteractiveStage();
    initCopyButtons();

    fetch(LATEST_JSON_URL, { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data) hydrateFromPointer(data);
      })
      .catch(() => {
        // Baked-in release metadata remains valid when offline
      });
  });
})();
