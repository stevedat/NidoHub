/**
 * Pure presentation mapper from unified Nido Core / host-bridge `ai-state` &
 * `ai-set` payloads to GNOME Shell Quick Settings toggle & indicator UI state.
 *
 * Intentionally zero `gi://` or GNOME Shell imports so Node.js & parity tests
 * can execute this exact logic directly alongside Python/Gateway tests.
 */

export function mapAiStateToUi(state, isVi = true) {
    if (!state || typeof state !== 'object' || state.bridgeError) {
        return {
            checked: false,
            reactive: false,
            dotState: 'locked',
            subtitle: isVi ? 'Lỗi kết nối' : 'Unavailable',
            reason: state?.reason || 'bridge_error',
            message: String(state?.message || ''),
        };
    }

    const enabled = Boolean(state.enabled);
    const locked = Boolean(state.locked);
    const mode = String(state.mode || 'user-managed').toLowerCase();
    const reason = String(state.reason || '');
    const policyError = String(state.policyError || '');
    const remediation = String(state.remediation || state.message || '');

    let dotState = enabled ? 'on' : 'off';
    if (locked)
        dotState = enabled ? 'managed' : 'locked';

    let subtitle;
    if (reason === 'exam_mode')
        subtitle = isVi ? 'Chế độ thi' : 'Exam mode';
    else if (policyError)
        subtitle = isVi ? 'Lỗi chính sách' : 'Policy error';
    else if (locked && enabled && mode === 'managed-proxy')
        subtitle = isVi ? 'Tổ chức' : 'Managed';
    else if (locked)
        subtitle = isVi ? 'Bị khóa' : 'Locked';
    else
        subtitle = enabled ? (isVi ? 'Bật' : 'On') : (isVi ? 'Tắt' : 'Off');

    return {
        checked: enabled,
        reactive: !locked,
        dotState,
        subtitle,
        reason,
        message: remediation,
    };
}
