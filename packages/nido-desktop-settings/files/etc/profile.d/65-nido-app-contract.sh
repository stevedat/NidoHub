# NidoOS App Integration Contract (v1) session environment fallback for non-systemd shells.
# shellcheck shell=sh

if [ -f "${NIDO_HOST_CONTRACT_FILE:-/usr/share/nido-app-contract/host.json}" ]; then
  _nido_home="${HOME:-/root}"
  : "${NIDO_HOST_CONTRACT_VERSION:=1}"
  : "${NIDO_HOST_CONTRACT_FILE:=/usr/share/nido-app-contract/host.json}"
  : "${NIDO_HOST_NAME:=NidoOS}"
  : "${NIDO_HOST_UI_NAME:=NidoHub}"
  : "${NIDO_HOST_BRIDGE_BIN:=/usr/libexec/ubuntu-nido/nido-host-bridge}"
  : "${NIDO_HOST_AI_POLICY_FILE:=${_nido_home}/.config/ubuntu-nido/ai-policy.json}"
  : "${NIDO_HOST_AI_ENV_FILE:=${_nido_home}/.nidoai/.env.local}"
  : "${NIDO_HOST_AI_RUNTIME_FILE:=${_nido_home}/.nidoai/runtime.json}"
  : "${NIDO_HOST_AI_WAKE_CMD:=/usr/libexec/ubuntu-nido/nido-host-bridge wake-ai}"
  : "${NIDO_HOST_AI_SETTINGS_CMD:=/usr/libexec/ubuntu-nido/nido-host-bridge open-ai-settings}"
  : "${NIDO_HOST_UPDATES_STATUS_FILE:=${_nido_home}/.cache/ubuntu-nido/update-status.json}"
  : "${NIDO_HOST_UPDATES_CMD:=/usr/libexec/ubuntu-nido/nido-host-bridge open-updates {app}}"
  : "${NIDO_HOST_CRASH_HOOK_CMD:=/usr/libexec/ubuntu-nido/nido-host-bridge report-crash}"
  : "${NIDO_HOST_NIDOBOX_TRAY_BIN:=/usr/libexec/ubuntu-nido/nidobox-tray}"
  : "${NIDO_HOST_NIDOBOX_TRAY_DBUS:=com.nidoholdings.NidoBoxTray}"
  export \
    NIDO_HOST_CONTRACT_VERSION \
    NIDO_HOST_CONTRACT_FILE \
    NIDO_HOST_NAME \
    NIDO_HOST_UI_NAME \
    NIDO_HOST_BRIDGE_BIN \
    NIDO_HOST_AI_POLICY_FILE \
    NIDO_HOST_AI_ENV_FILE \
    NIDO_HOST_AI_RUNTIME_FILE \
    NIDO_HOST_AI_WAKE_CMD \
    NIDO_HOST_AI_SETTINGS_CMD \
    NIDO_HOST_UPDATES_STATUS_FILE \
    NIDO_HOST_UPDATES_CMD \
    NIDO_HOST_CRASH_HOOK_CMD \
    NIDO_HOST_NIDOBOX_TRAY_BIN \
    NIDO_HOST_NIDOBOX_TRAY_DBUS
  unset _nido_home
fi
