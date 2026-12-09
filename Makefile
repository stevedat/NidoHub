.PHONY: help assets packages ime-bridge browser-companion apt-repo dev-apt dev-apt-deploy release-apt release-apt-deploy release-apt-native release-apt-native-deploy apt-check-expiry apt-renew-metadata apt-promote-snapshot check security-audit native-packages native-packages-amd64 native-packages-arm64 iso iso-arm64 iso-arm64-fast docker-iso clean

UBUNTU_VERSION     ?= 26.04
NIDO_VERSION       ?= 0.2.1
DEB_VERSION_SUFFIX ?= +dev$(shell date -u +%Y%m%d%H%M)
APT_GPG_KEY        ?= AC980631CB8BA9D2602A0990528AF2083F61DC2F
# Force exact primary [SC] key (`!`) for local APT Release/InRelease signing so
# pre-0.2.65 clients holding the original ubuntu-nido.asc never hit NO_PUBKEY
# during CI signing-subkey rollout.
APT_RELEASE_SIGN_KEY ?= $(APT_GPG_KEY)!
APT_PAGES_PROJECT  ?= ubuntu-nido-apt
APT_R2_BUCKET      ?= nidoos-apt-pool
APT_WARN_DEB_MB    ?= 200
APT_MAX_DEB_MB     ?= 500
APT_VALID_DAYS     ?= 90
APT_PRIMARY_URL    ?= https://apt.nido-holdings.com
APT_FALLBACK_URL   ?= https://ubuntu-nido-apt.pages.dev
APT_SNAPSHOT_DIR   ?= apt-repo
APT_KEYRING_ASC    ?= packages/nido-desktop-settings/files/etc/apt/keyrings/ubuntu-nido.asc

help:
	@echo "NidoOS (NidoHub) Build & Verification Targets"
	@echo ""
	@echo "  make check              Run full static analysis, packaging, APT repo, and runtime smoke tests"
	@echo "  make assets             Generate NidoOS branding PNG assets (watermark, GRUB splash, wallpaper, logo)"
	@echo "  make packages           Build NidoOS .deb packages into packages/dist/"
	@echo "  make ime-bridge         Build amd64/arm64 nido-ime-bridge (zero-underline Sen Viet) .debs into packages/vendor/"
	@echo "  make apt-repo           Build static APT repository into apt-repo/"
	@echo "  make dev-apt            Build & GPG-sign dev packages (+dev...) in apt-repo/ for fast UTM apt upgrade"
	@echo "  make dev-apt-deploy     Build, sign, and deploy dev apt-repo/ to $(APT_PAGES_PROJECT) via wrangler"
	@echo "  make release-apt        Build & GPG-sign clean release packages (no +dev suffix) in apt-repo/"
	@echo "  make release-apt-deploy Build, sign, and deploy clean release apt-repo/ to $(APT_PAGES_PROJECT)"
	@echo "  make security-audit     Run integrity verification, firewall & distribution hardening self-tests"
	@echo "  make native-packages        Build Stage 2 native Cython/SEA packages for both amd64 & arm64 (Docker)"
	@echo "  make native-packages-amd64  Build Stage 2 native Cython/SEA packages for amd64 (requires Docker)"
	@echo "  make native-packages-arm64  Build Stage 2 native Cython/SEA packages for arm64 (requires Docker)"
	@echo "  make release-apt-native-deploy  Build Stage 1+2 native APT repo (resolute=native, noble=all) & deploy"
	@echo "  make apt-check-expiry   Verify live APT GPG signatures & Valid-Until lifetime across both domains"
	@echo "  make apt-renew-metadata Refresh ONLY Date/Valid-Until (+$(APT_VALID_DAYS)d) on APT_SNAPSHOT_DIR (no /pool/* rebuild), deploy & verify"
	@echo "  make apt-promote-snapshot Verify exact QA snapshot (APT_SNAPSHOT_DIR, 0 prod hash conflicts), deploy to main & verify"
	@echo "  make iso            Build NidoOS amd64 ISO (Linux host/root)"
	@echo "  make iso-arm64      Build NidoOS arm64 ISO (Linux host/root)"
	@echo "  make iso-arm64-fast Build NidoOS arm64 ISO locally (FAST_ISO=1 + ext4 workspace/cache)"
	@echo "  make docker-iso     Build ISO inside Docker container (macOS/Linux)"
	@echo "  make clean          Remove generated artifacts (dist, apt-repo, ISO build dirs)"

assets:
	python3 branding/generate-assets.py

packages: assets
	bash packages/build-all.sh

ime-bridge:
	APT_GPG_KEY="$(APT_GPG_KEY)" bash scripts/build_ime_bridge.sh --arch all --out-dir packages/vendor

browser-companion:
	APT_GPG_KEY="$(APT_GPG_KEY)" bash scripts/build_browser_companion.sh --arch all --out-dir packages/vendor

apt-repo: packages
	python3 scripts/build_apt_repo.py --dist-dir packages/dist --vendor-dir packages/vendor --valid-days "$(APT_VALID_DAYS)" --out-dir apt-repo

dev-apt:
	@test -n "$(DEB_VERSION_SUFFIX)" || { echo "DEB_VERSION_SUFFIX must be non-empty"; exit 1; }
	DEB_VERSION_SUFFIX="$(DEB_VERSION_SUFFIX)" bash packages/build-all.sh
	python3 scripts/build_apt_repo.py --dist-dir packages/dist --vendor-dir packages/vendor --valid-days "$(APT_VALID_DAYS)" --warn-size-mb "$(APT_WARN_DEB_MB)" --max-size-mb "$(APT_MAX_DEB_MB)" --out-dir apt-repo
	cp packages/nido-desktop-settings/files/etc/apt/keyrings/ubuntu-nido.asc apt-repo/ubuntu-nido.asc
	@if command -v gpg >/dev/null 2>&1 && gpg --list-secret-keys "$(APT_RELEASE_SIGN_KEY)" >/dev/null 2>&1; then \
		for suite in resolute noble; do \
			rel="apt-repo/dists/$${suite}/Release"; \
			gpg --batch --yes -u "$(APT_RELEASE_SIGN_KEY)" -abs -o "apt-repo/dists/$${suite}/Release.gpg" "$$rel"; \
			gpg --batch --yes -u "$(APT_RELEASE_SIGN_KEY)" --clearsign -o "apt-repo/dists/$${suite}/InRelease" "$$rel"; \
		done; \
		echo "Signed apt-repo Release metadata with $(APT_RELEASE_SIGN_KEY)."; \
	else \
		echo "WARN: GPG secret key $(APT_RELEASE_SIGN_KEY) not found; apt-repo left unsigned." >&2; \
	fi

dev-apt-deploy: dev-apt
	python3 scripts/deploy_apt_r2.py --repo-dir apt-repo --project-name "$(APT_PAGES_PROJECT)" --r2-bucket "$(APT_R2_BUCKET)" --branch main --skip-existing-url "$(APT_PRIMARY_URL)"

release-apt:
	@command -v gpg >/dev/null 2>&1 && gpg --batch --list-secret-keys "$(APT_RELEASE_SIGN_KEY)" >/dev/null 2>&1 || { \
		echo "ERROR: GPG secret key $(APT_RELEASE_SIGN_KEY) not found; refusing to build unsigned release APT repo." >&2; \
		exit 1; \
	}
	NIDO_REQUIRE_SIGNED_MANIFEST=1 APT_GPG_KEY="$(APT_RELEASE_SIGN_KEY)" DEB_VERSION_SUFFIX="" bash packages/build-all.sh
	python3 scripts/build_apt_repo.py --dist-dir packages/dist --vendor-dir packages/vendor --valid-days "$(APT_VALID_DAYS)" --warn-size-mb "$(APT_WARN_DEB_MB)" --max-size-mb "$(APT_MAX_DEB_MB)" --out-dir apt-repo
	cp "$(APT_KEYRING_ASC)" apt-repo/ubuntu-nido.asc
	@for suite in resolute noble; do \
		rel="apt-repo/dists/$${suite}/Release"; \
		gpg --batch --yes -u "$(APT_RELEASE_SIGN_KEY)" -abs -o "apt-repo/dists/$${suite}/Release.gpg" "$$rel"; \
		gpg --batch --yes -u "$(APT_RELEASE_SIGN_KEY)" --clearsign -o "apt-repo/dists/$${suite}/InRelease" "$$rel"; \
	done
	python3 scripts/manage_apt_snapshot.py verify-snapshot --repo-dir apt-repo --keyring "$(APT_KEYRING_ASC)" --max-size-mb "$(APT_MAX_DEB_MB)"
	@echo "Signed and verified clean release apt-repo Release metadata with $(APT_RELEASE_SIGN_KEY)."

release-apt-deploy: release-apt
	python3 scripts/manage_apt_snapshot.py verify-snapshot --repo-dir apt-repo --keyring "$(APT_KEYRING_ASC)" --prod-url "$(APT_PRIMARY_URL)" --min-days 21 --max-size-mb "$(APT_MAX_DEB_MB)"
	python3 scripts/deploy_apt_r2.py --repo-dir apt-repo --project-name "$(APT_PAGES_PROJECT)" --r2-bucket "$(APT_R2_BUCKET)" --branch main --skip-existing-url "$(APT_PRIMARY_URL)"
	$(MAKE) apt-check-expiry

check:
	bash tests/verify_repo.sh

security-audit:
	python3 packages/nido-desktop-settings/files/usr/bin/nido-security-verify --self-test
	python3 packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/fix-offline-netplan --self-test
	bash packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/configure-firewall --self-test
	python3 scripts/manage_apt_snapshot.py --self-test
	python3 scripts/deploy_apt_r2.py --self-test
	node --check scripts/apt-pages/_worker.js
	python3 scripts/harden_dist.py --self-test
	node scripts/harden_js.mjs --self-test
	bash scripts/native-build/build_native_debs.sh --dry-run

native-packages:
	APT_GPG_KEY="$(APT_GPG_KEY)" bash scripts/native-build/build_native_debs.sh --arch all

native-packages-amd64:
	APT_GPG_KEY="$(APT_GPG_KEY)" bash scripts/native-build/build_native_debs.sh --arch amd64

native-packages-arm64:
	APT_GPG_KEY="$(APT_GPG_KEY)" bash scripts/native-build/build_native_debs.sh --arch arm64

release-apt-native:
	@command -v gpg >/dev/null 2>&1 && gpg --batch --list-secret-keys "$(APT_RELEASE_SIGN_KEY)" >/dev/null 2>&1 || { \
		echo "ERROR: GPG secret key $(APT_RELEASE_SIGN_KEY) not found; refusing to build unsigned native release APT repo." >&2; \
		exit 1; \
	}
	NIDO_REQUIRE_SIGNED_MANIFEST=1 APT_GPG_KEY="$(APT_RELEASE_SIGN_KEY)" DEB_VERSION_SUFFIX="" bash packages/build-all.sh
	@if [ ! -f packages/dist/native/nidoai-gateway_0.2.14_arm64.deb ] || [ ! -f packages/dist/native/nidoai-gateway_0.2.14_amd64.deb ] || [ ! -f packages/dist/native/nido-hub_0.3.20_arm64.deb ] || [ ! -f packages/dist/native/nido-hub_0.3.20_amd64.deb ] || [ ! -f packages/dist/native/nidoagent-cli_0.2.17_arm64.deb ] || [ ! -f packages/dist/native/nidoagent-cli_0.2.17_amd64.deb ] || [ ! -f packages/dist/native/nido-fleet-agent_0.1.6_arm64.deb ] || [ ! -f packages/dist/native/nido-fleet-agent_0.1.6_amd64.deb ] || [ ! -f packages/dist/native/nido-desktop-settings_0.2.69_arm64.deb ] || [ ! -f packages/dist/native/nido-desktop-settings_0.2.69_amd64.deb ] || [ ! -f packages/dist/native/nidooffice-cli_0.2.5_arm64.deb ] || [ ! -f packages/dist/native/nidooffice-cli_0.2.5_amd64.deb ]; then \
		NIDO_REQUIRE_SIGNED_MANIFEST=1 APT_GPG_KEY="$(APT_RELEASE_SIGN_KEY)" DEB_VERSION_SUFFIX="" bash scripts/native-build/build_native_debs.sh --arch all; \
	fi
	python3 scripts/audit_closed_source.py --native-dir packages/dist/native
	python3 scripts/build_apt_repo.py --dist-dir packages/dist --vendor-dir packages/vendor --native-dir packages/dist/native --valid-days "$(APT_VALID_DAYS)" --warn-size-mb "$(APT_WARN_DEB_MB)" --max-size-mb "$(APT_MAX_DEB_MB)" --out-dir apt-repo
	cp "$(APT_KEYRING_ASC)" apt-repo/ubuntu-nido.asc
	@for suite in resolute noble; do \
		rel="apt-repo/dists/$${suite}/Release"; \
		gpg --batch --yes -u "$(APT_RELEASE_SIGN_KEY)" -abs -o "apt-repo/dists/$${suite}/Release.gpg" "$$rel"; \
		gpg --batch --yes -u "$(APT_RELEASE_SIGN_KEY)" --clearsign -o "apt-repo/dists/$${suite}/InRelease" "$$rel"; \
	done
	python3 scripts/manage_apt_snapshot.py verify-snapshot --repo-dir apt-repo --keyring "$(APT_KEYRING_ASC)" --max-size-mb "$(APT_MAX_DEB_MB)"
	@echo "Signed and verified Stage 2 native release apt-repo Release metadata with $(APT_RELEASE_SIGN_KEY)."

release-apt-native-deploy: release-apt-native
	python3 scripts/manage_apt_snapshot.py verify-snapshot --repo-dir apt-repo --keyring "$(APT_KEYRING_ASC)" --prod-url "$(APT_PRIMARY_URL)" --min-days 21 --max-size-mb "$(APT_MAX_DEB_MB)"
	python3 scripts/deploy_apt_r2.py --repo-dir apt-repo --project-name "$(APT_PAGES_PROJECT)" --r2-bucket "$(APT_R2_BUCKET)" --branch main --skip-existing-url "$(APT_PRIMARY_URL)"
	$(MAKE) apt-check-expiry

apt-check-expiry:
	python3 scripts/check_apt_expiry.py --url "$(APT_PRIMARY_URL)" --url "$(APT_FALLBACK_URL)" --keyring "$(APT_KEYRING_ASC)" --verify-gpg --warn-days 21 --min-days 7

apt-renew-metadata:
	@test -d "$(APT_SNAPSHOT_DIR)/dists" || { \
		echo "ERROR: APT_SNAPSHOT_DIR='$(APT_SNAPSHOT_DIR)' missing dists/. Point APT_SNAPSHOT_DIR at the exact immutable APT snapshot (never rebuild /pool/*)." >&2; \
		exit 1; \
	}
	python3 scripts/manage_apt_snapshot.py renew-metadata \
		--repo-dir "$(APT_SNAPSHOT_DIR)" \
		--gpg-key "$(APT_RELEASE_SIGN_KEY)" \
		--keyring "$(APT_KEYRING_ASC)" \
		--valid-days "$(APT_VALID_DAYS)"
	python3 scripts/manage_apt_snapshot.py verify-snapshot \
		--repo-dir "$(APT_SNAPSHOT_DIR)" \
		--keyring "$(APT_KEYRING_ASC)" \
		--prod-url "$(APT_PRIMARY_URL)" \
		--min-days 21 \
		--max-size-mb "$(APT_MAX_DEB_MB)" \
		--require-exact-pool-match
	python3 scripts/deploy_apt_r2.py --repo-dir "$(APT_SNAPSHOT_DIR)" --project-name "$(APT_PAGES_PROJECT)" --r2-bucket "$(APT_R2_BUCKET)" --branch main --skip-existing-url "$(APT_PRIMARY_URL)"
	$(MAKE) apt-check-expiry

apt-promote-snapshot:
	@test -d "$(APT_SNAPSHOT_DIR)/dists" || { \
		echo "ERROR: Pass APT_SNAPSHOT_DIR=/path/to/qa-verified-apt-snapshot (missing dists/)." >&2; \
		exit 1; \
	}
	python3 scripts/manage_apt_snapshot.py verify-snapshot \
		--repo-dir "$(APT_SNAPSHOT_DIR)" \
		--keyring "$(APT_KEYRING_ASC)" \
		--prod-url "$(APT_PRIMARY_URL)" \
		--min-days 21 \
		--max-size-mb "$(APT_MAX_DEB_MB)"
	python3 scripts/deploy_apt_r2.py --repo-dir "$(APT_SNAPSHOT_DIR)" --project-name "$(APT_PAGES_PROJECT)" --r2-bucket "$(APT_R2_BUCKET)" --branch main --skip-existing-url "$(APT_PRIMARY_URL)"
	$(MAKE) apt-check-expiry

iso: assets packages
	cd iso-builder && sudo TARGET_ARCH=amd64 UBUNTU_VERSION=$(UBUNTU_VERSION) NIDO_VERSION=$(NIDO_VERSION) NIDO_SKIP_PACKAGE_BUILD=1 ./build.sh

iso-arm64: assets packages
	cd iso-builder && sudo TARGET_ARCH=arm64 UBUNTU_VERSION=$(UBUNTU_VERSION) NIDO_VERSION=$(NIDO_VERSION) NIDO_SKIP_PACKAGE_BUILD=1 ./build.sh

iso-arm64-fast:
	UBUNTU_VERSION=$(UBUNTU_VERSION) NIDO_VERSION=$(NIDO_VERSION) bash iso-builder/scripts/local-arm64.sh --fast

docker-iso: assets packages
	cd iso-builder && docker compose run --rm builder ./build.sh

clean:
	rm -rf packages/dist packages/*/stage apt-repo
	rm -f iso-builder/config/includes.chroot/usr/share/backgrounds/ubuntu-nido/*.png iso-builder/config/includes.chroot/usr/share/backgrounds/ubuntu-nido/*.jpg
	rm -rf iso-builder/build iso-builder/Ubuntu-Nido-*.iso iso-builder/NidoOS-*.iso
