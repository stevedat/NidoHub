/*
 * NidoOS Zero-Underline IBus Bridge for SenBoard (VieLotusIM v2.0.11+ Global 8-Language)
 *
 * Dynamically loads libVieLotusCAPI.so.0 from the upstream `vielotus`
 * package and commits Vietnamese & 7 global Latin languages directly without
 * ever invoking IBus preedit APIs, achieving 0% preedit underline across GTK4,
 * Firefox, Chromium, Electron (NidoOffice), and terminals on both Wayland and X11.
 *
 * Includes full SenBoard (VieLotusIM v2.0.11 Global Keyboard) feature parity
 * (8-language typing: VI/EN/ES/PT/FR/DE/ID/IT, 1-key BackSpace undo, language-
 * filtered Clipboard conversion, localized IBus menu, two-way Telex/VNI sync,
 * mid-word zero-underline surrounding adoption, VNI Numpad literal digits, XKB
 * combining-mark NFD->NFC normalization, per-app typing-modes.yml passthrough,
 * inline + fenced Developer Mode FSM) alongside NidoOS customizations
 * (post-commit BackSpace rehydration, mouse-click surrounding cursor-jump guard,
 * and verified 0ms Tier-1 surrounding replacement + /dev/uinput Tier-2 fallback).
 *
 * SPDX-License-Identifier: MIT
 */

#include <ctype.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <gio/gio.h>
#include <glib.h>
#include <ibus.h>
#include <linux/input-event-codes.h>
#include <linux/uinput.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#define NIDO_IME_VERSION "0.2.18"
#define NIDO_COMPONENT_XML "/usr/share/ibus/component/nido-vielotus.xml"
#define NIDO_BUS_NAME "org.nidoos.IBus.VieLotus"
#define NIDO_SHADOW_MAX 512
#define NIDO_KEY_QUEUE_CAP 64
#define NIDO_BS_KEYCODE_EVDEV 14u
#define NIDO_DEFAULT_BS_DELAY_US 22000u
#define NIDO_MAX_BS_DELAY_US 100000u
#define NIDO_MULTI_BS_STEP_MS 6u
#define NIDO_PRE_BS_SETTLE_US 30000
#define NIDO_SPACE_CLEAR_SETTLE_MS 25u
#define NIDO_SURROUNDING_SYNC_GRACE_US 350000
#define NIDO_TRANSIENT_SINK_WIPE_WINDOW_US 250000
#define NIDO_SYNTHETIC_BS_RESET_GUARD_EXTRA_MS 60u
#define NIDO_TIER1_PROBE_TTL_US 1500000
#define NIDO_POST_COMMIT_FORWARD_DELAY_MS 6u
#define NIDO_UINPUT_WARMUP_US 200000
#define NIDO_UINPUT_RETRY_US 5000000
#define NIDO_UINPUT_POST_BARRIER_BASE_MS 14u
#define NIDO_UINPUT_POST_BARRIER_STEP_MS 4u
#define NIDO_UINPUT_POST_BARRIER_MAX_MS 35u
#define NIDO_UINPUT_ECHO_SAFETY_MS 120u
#define NIDO_UINPUT_PRESS_ONLY_EXTRA_MS 12u
#define NIDO_UINPUT_FWD_GUARD_US 250000
#define NIDO_CONFIG_POLL_INTERVAL_US 500000
#define NIDO_MAX_PRESENTATION_RULES 128
#define NIDO_MAX_RULE_KEY_LEN 96

/* ============================================================================
 * Upstream libVieLotusCAPI.so.0 ABI (from /usr/include/vielotus.h)
 * ============================================================================ */

typedef void *vielotus_session_t;

typedef enum {
    VIELOTUS_INPUT_TELEX = 0,
    VIELOTUS_INPUT_VNI = 1
} vielotus_input_method_t;

typedef enum {
    VIELOTUS_GRAMMAR_CLASSIC = 0,
    VIELOTUS_GRAMMAR_SEN_FLEX = 1
} vielotus_grammar_profile_t;

typedef enum {
    VIELOTUS_LANG_VIETNAMESE = 0,
    VIELOTUS_LANG_ENGLISH = 1,
    VIELOTUS_LANG_SPANISH = 2,
    VIELOTUS_LANG_PORTUGUESE = 3,
    VIELOTUS_LANG_FRENCH = 4,
    VIELOTUS_LANG_GERMAN = 5,
    VIELOTUS_LANG_INDONESIAN = 6,
    VIELOTUS_LANG_ITALIAN = 7
} vielotus_typing_language_t;

typedef enum {
    VIELOTUS_CLIPBOARD_NFD_TO_NFC = 0,
    VIELOTUS_CLIPBOARD_TCVN3_TO_UNICODE = 1,
    VIELOTUS_CLIPBOARD_VNI_TO_UNICODE = 2
} vielotus_clipboard_mode_t;

typedef enum {
    VIELOTUS_ACTION_PASSTHROUGH = 0,
    VIELOTUS_ACTION_CONSUMED = 1,
    VIELOTUS_ACTION_REPLACE = 2,
    VIELOTUS_ACTION_COMMIT = 3,
    VIELOTUS_ACTION_RESET = 4
} vielotus_action_t;

typedef struct {
    void *handle;
    vielotus_session_t (*create_session)(void);
    void (*destroy_session)(vielotus_session_t);
    void (*reset_session)(vielotus_session_t);
    void (*clear_context)(vielotus_session_t);
    void (*set_input_method)(vielotus_session_t, vielotus_input_method_t);
    void (*set_grammar_profile)(vielotus_session_t, int32_t);
    int32_t (*get_grammar_profile)(vielotus_session_t);
    void (*set_macro_enabled)(vielotus_session_t, bool);
    bool (*load_macros_json)(const char *);
    void (*reset_default_macros)(void);
    void (*set_smart_bilingual)(vielotus_session_t, bool);
    void (*set_modern_orthography)(vielotus_session_t, bool);
    void (*set_quick_telex)(vielotus_session_t, bool);
    void (*set_extended_telex_w)(vielotus_session_t, bool);
    void (*set_relaxed_coda)(vielotus_session_t, bool);
    void (*set_typing_language)(vielotus_session_t, vielotus_typing_language_t);
    vielotus_typing_language_t (*get_typing_language)(vielotus_session_t);
    void (*set_latin_auto_accent)(vielotus_session_t, bool);
    bool (*get_latin_auto_accent)(vielotus_session_t);
    bool (*has_latin_pending_undo)(vielotus_session_t);
    uint32_t (*supported_clipboard_modes)(vielotus_typing_language_t);
    bool (*convert_text_charset)(
        const char *,
        vielotus_clipboard_mode_t,
        vielotus_typing_language_t,
        char *,
        int32_t,
        int32_t *
    );
    int32_t (*feed_char)(vielotus_session_t, uint32_t);
    int32_t (*feed_char_ex)(vielotus_session_t, uint32_t, int32_t *, const char **);
    int32_t (*feed_backspace)(vielotus_session_t);
    int32_t (*commit_word)(vielotus_session_t);
    int32_t (*get_last_backspaces)(vielotus_session_t);
    const char *(*get_last_text)(vielotus_session_t);
    bool (*get_last_is_override)(vielotus_session_t);
    bool (*is_composing)(vielotus_session_t);
    const char *(*get_composing_text)(vielotus_session_t);
    const char *(*get_raw_text)(vielotus_session_t);
    void (*append_context)(vielotus_session_t, const char *);
    void (*sync_armed_word)(vielotus_session_t, const char *);
    const char *(*get_version)(void);
} VieLotusApi;

static VieLotusApi g_vl = {0};

static bool load_sym_req(void *h, const char *name, void **out) {
    *out = dlsym(h, name);
    if (!*out) {
        g_warning("nido-ibus-vielotus: missing required symbol %s in libVieLotusCAPI", name);
        return false;
    }
    return true;
}

static void load_sym_opt(void *h, const char *name, void **out) {
    *out = dlsym(h, name);
}

static bool vielotus_api_load(const char *override_path) {
    if (g_vl.handle) {
        return true;
    }

    const char *candidates[4] = {
        override_path,
        "libVieLotusCAPI.so.0",
        "/usr/lib/libVieLotusCAPI.so.0",
        "/usr/lib/libVieLotusCAPI.so"
    };

    void *h = NULL;
    for (size_t i = 0; i < 4; i++) {
        if (!candidates[i] || !*candidates[i]) {
            continue;
        }
        h = dlopen(candidates[i], RTLD_NOW | RTLD_LOCAL);
        if (h) {
            break;
        }
    }
    if (!h) {
        g_warning("nido-ibus-vielotus: failed to dlopen libVieLotusCAPI.so.0: %s", dlerror());
        return false;
    }

    bool ok = true;
    ok &= load_sym_req(h, "vielotus_create_session", (void **)&g_vl.create_session);
    ok &= load_sym_req(h, "vielotus_destroy_session", (void **)&g_vl.destroy_session);
    ok &= load_sym_req(h, "vielotus_reset_session", (void **)&g_vl.reset_session);
    ok &= load_sym_req(h, "vielotus_set_input_method", (void **)&g_vl.set_input_method);
    ok &= load_sym_req(h, "vielotus_feed_char", (void **)&g_vl.feed_char);
    ok &= load_sym_req(h, "vielotus_feed_backspace", (void **)&g_vl.feed_backspace);
    ok &= load_sym_req(h, "vielotus_commit_word", (void **)&g_vl.commit_word);
    ok &= load_sym_req(h, "vielotus_get_last_backspaces", (void **)&g_vl.get_last_backspaces);
    ok &= load_sym_req(h, "vielotus_get_last_text", (void **)&g_vl.get_last_text);
    ok &= load_sym_req(h, "vielotus_is_composing", (void **)&g_vl.is_composing);
    ok &= load_sym_req(h, "vielotus_get_composing_text", (void **)&g_vl.get_composing_text);

    if (!ok) {
        dlclose(h);
        memset(&g_vl, 0, sizeof(g_vl));
        return false;
    }

    load_sym_opt(h, "vielotus_feed_char_ex", (void **)&g_vl.feed_char_ex);
    load_sym_opt(h, "vielotus_set_grammar_profile", (void **)&g_vl.set_grammar_profile);
    load_sym_opt(h, "vielotus_get_grammar_profile", (void **)&g_vl.get_grammar_profile);
    load_sym_opt(h, "vielotus_set_macro_enabled", (void **)&g_vl.set_macro_enabled);
    load_sym_opt(h, "vielotus_load_macros_json", (void **)&g_vl.load_macros_json);
    load_sym_opt(h, "vielotus_reset_default_macros", (void **)&g_vl.reset_default_macros);
    load_sym_opt(h, "vielotus_set_smart_bilingual", (void **)&g_vl.set_smart_bilingual);
    load_sym_opt(h, "vielotus_set_modern_orthography", (void **)&g_vl.set_modern_orthography);
    load_sym_opt(h, "vielotus_set_quick_telex", (void **)&g_vl.set_quick_telex);
    load_sym_opt(h, "vielotus_set_extended_telex_w", (void **)&g_vl.set_extended_telex_w);
    load_sym_opt(h, "vielotus_clear_context", (void **)&g_vl.clear_context);
    load_sym_opt(h, "vielotus_set_relaxed_coda", (void **)&g_vl.set_relaxed_coda);
    load_sym_opt(h, "vielotus_set_typing_language", (void **)&g_vl.set_typing_language);
    load_sym_opt(h, "vielotus_get_typing_language", (void **)&g_vl.get_typing_language);
    load_sym_opt(h, "vielotus_set_latin_auto_accent", (void **)&g_vl.set_latin_auto_accent);
    load_sym_opt(h, "vielotus_get_latin_auto_accent", (void **)&g_vl.get_latin_auto_accent);
    load_sym_opt(h, "vielotus_has_latin_pending_undo", (void **)&g_vl.has_latin_pending_undo);
    load_sym_opt(h, "vielotus_supported_clipboard_modes", (void **)&g_vl.supported_clipboard_modes);
    load_sym_opt(h, "vielotus_convert_text_charset", (void **)&g_vl.convert_text_charset);
    load_sym_opt(h, "vielotus_get_last_is_override", (void **)&g_vl.get_last_is_override);
    load_sym_opt(h, "vielotus_get_raw_text", (void **)&g_vl.get_raw_text);
    load_sym_opt(h, "vielotus_append_context", (void **)&g_vl.append_context);
    load_sym_opt(h, "vielotus_sync_armed_word", (void **)&g_vl.sync_armed_word);
    load_sym_opt(h, "vielotus_get_version", (void **)&g_vl.get_version);

    g_vl.handle = h;
    return true;
}

static int32_t vl_feed_char(vielotus_session_t session, uint32_t cp, int32_t *out_bs, const char **out_txt) {
    if (g_vl.feed_char_ex) {
        return g_vl.feed_char_ex(session, cp, out_bs, out_txt);
    }
    int32_t act = g_vl.feed_char(session, cp);
    if (out_bs) {
        *out_bs = g_vl.get_last_backspaces(session);
    }
    if (out_txt) {
        *out_txt = g_vl.get_last_text(session);
    }
    return act;
}

/* ============================================================================
 * Clean-Room VieLotusIM v2.0.11 Shared Helpers (NFC Reconstruction, Numpad,
 * XKB Combining Marks, UI Localization, Presentation Rules & Dev Code FSM)
 * ============================================================================ */

typedef struct {
    const char *lower_utf8;
    const char *upper_utf8;
    char lower_base;
    char upper_base;
    uint8_t mod;  /* 0=none, 1=d-stroke, 2=circumflex(^), 3=breve(ă), 4=horn(ư/ơ) */
    uint8_t tone; /* 0=none, 1=grave(f/2), 2=acute(s/1), 3=hook(r/3), 4=tilde(x/4), 5=dot(j/5) */
} VlUtf8CharMap;

static const VlUtf8CharMap kVlVnUtf8Map[] = {
    { "đ", "Đ", 'd', 'D', 1, 0 },
    { "à", "À", 'a', 'A', 0, 1 }, { "á", "Á", 'a', 'A', 0, 2 }, { "ả", "Ả", 'a', 'A', 0, 3 }, { "ã", "Ã", 'a', 'A', 0, 4 }, { "ạ", "Ạ", 'a', 'A', 0, 5 },
    { "ă", "Ă", 'a', 'A', 3, 0 }, { "ằ", "Ằ", 'a', 'A', 3, 1 }, { "ắ", "Ắ", 'a', 'A', 3, 2 }, { "ẳ", "Ẳ", 'a', 'A', 3, 3 }, { "ẵ", "Ẵ", 'a', 'A', 3, 4 }, { "ặ", "Ặ", 'a', 'A', 3, 5 },
    { "â", "Â", 'a', 'A', 2, 0 }, { "ầ", "Ầ", 'a', 'A', 2, 1 }, { "ấ", "Ấ", 'a', 'A', 2, 2 }, { "ẩ", "Ẩ", 'a', 'A', 2, 3 }, { "ẫ", "Ẫ", 'a', 'A', 2, 4 }, { "ậ", "Ậ", 'a', 'A', 2, 5 },
    { "è", "È", 'e', 'E', 0, 1 }, { "é", "É", 'e', 'E', 0, 2 }, { "ẻ", "Ẻ", 'e', 'E', 0, 3 }, { "ẽ", "Ẽ", 'e', 'E', 0, 4 }, { "ẹ", "Ẹ", 'e', 'E', 0, 5 },
    { "ê", "Ê", 'e', 'E', 2, 0 }, { "ề", "Ề", 'e', 'E', 2, 1 }, { "ế", "Ế", 'e', 'E', 2, 2 }, { "ể", "Ể", 'e', 'E', 2, 3 }, { "ễ", "Ễ", 'e', 'E', 2, 4 }, { "ệ", "Ệ", 'e', 'E', 2, 5 },
    { "ì", "Ì", 'i', 'I', 0, 1 }, { "í", "Í", 'i', 'I', 0, 2 }, { "ỉ", "Ỉ", 'i', 'I', 0, 3 }, { "ĩ", "Ĩ", 'i', 'I', 0, 4 }, { "ị", "Ị", 'i', 'I', 0, 5 },
    { "ò", "Ò", 'o', 'O', 0, 1 }, { "ó", "Ó", 'o', 'O', 0, 2 }, { "ỏ", "Ỏ", 'o', 'O', 0, 3 }, { "õ", "Õ", 'o', 'O', 0, 4 }, { "ọ", "Ọ", 'o', 'O', 0, 5 },
    { "ô", "Ô", 'o', 'O', 2, 0 }, { "ồ", "Ồ", 'o', 'O', 2, 1 }, { "ố", "Ố", 'o', 'O', 2, 2 }, { "ổ", "Ổ", 'o', 'O', 2, 3 }, { "ỗ", "Ỗ", 'o', 'O', 2, 4 }, { "ộ", "Ộ", 'o', 'O', 2, 5 },
    { "ơ", "Ơ", 'o', 'O', 4, 0 }, { "ờ", "Ờ", 'o', 'O', 4, 1 }, { "ớ", "Ớ", 'o', 'O', 4, 2 }, { "ở", "Ở", 'o', 'O', 4, 3 }, { "ỡ", "Ỡ", 'o', 'O', 4, 4 }, { "ợ", "Ợ", 'o', 'O', 4, 5 },
    { "ù", "Ù", 'u', 'U', 0, 1 }, { "ú", "Ú", 'u', 'U', 0, 2 }, { "ủ", "Ủ", 'u', 'U', 0, 3 }, { "ũ", "Ũ", 'u', 'U', 0, 4 }, { "ụ", "Ụ", 'u', 'U', 0, 5 },
    { "ư", "Ư", 'u', 'U', 4, 0 }, { "ừ", "Ừ", 'u', 'U', 4, 1 }, { "ứ", "Ứ", 'u', 'U', 4, 2 }, { "ử", "Ử", 'u', 'U', 4, 3 }, { "ữ", "Ữ", 'u', 'U', 4, 4 }, { "ự", "Ự", 'u', 'U', 4, 5 },
    { "ỳ", "Ỳ", 'y', 'Y', 0, 1 }, { "ý", "Ý", 'y', 'Y', 0, 2 }, { "ỷ", "Ỷ", 'y', 'Y', 0, 3 }, { "ỹ", "Ỹ", 'y', 'Y', 0, 4 }, { "ỵ", "Ỵ", 'y', 'Y', 0, 5 },
};

static char vl_ascii_tolower(char c) {
    return (c >= 'A' && c <= 'Z') ? (char)(c + ('a' - 'A')) : c;
}

static size_t vl_utf8_char_len(unsigned char b) {
    if ((b & 0x80) == 0) return 1;
    if ((b & 0xE0) == 0xC0) return 2;
    if ((b & 0xF0) == 0xE0) return 3;
    if ((b & 0xF8) == 0xF0) return 4;
    return 1;
}

static bool vl_has_non_ascii(const char *utf8_str) {
    if (!utf8_str) {
        return false;
    }
    for (const unsigned char *p = (const unsigned char *)utf8_str; *p; p++) {
        if (*p >= 0x80) {
            return true;
        }
    }
    return false;
}

static uint8_t vl_telex_tone_for_key(char lower_key) {
    switch (lower_key) {
        case 'f': return 1;
        case 's': return 2;
        case 'r': return 3;
        case 'x': return 4;
        case 'j': return 5;
        default: return 0;
    }
}

static uint8_t vl_active_tone_of_utf8(const char *utf8_str) {
    if (!utf8_str) {
        return 0;
    }
    const char *p = utf8_str;
    const size_t map_len = sizeof(kVlVnUtf8Map) / sizeof(kVlVnUtf8Map[0]);
    while (*p) {
        size_t clen = vl_utf8_char_len((unsigned char)*p);
        if (clen > 1) {
            for (size_t i = 0; i < map_len; i++) {
                if ((strlen(kVlVnUtf8Map[i].lower_utf8) == clen && strncmp(p, kVlVnUtf8Map[i].lower_utf8, clen) == 0) ||
                    (strlen(kVlVnUtf8Map[i].upper_utf8) == clen && strncmp(p, kVlVnUtf8Map[i].upper_utf8, clen) == 0)) {
                    if (kVlVnUtf8Map[i].tone > 0) {
                        return kVlVnUtf8Map[i].tone;
                    }
                }
            }
        }
        p += clen;
    }
    return 0;
}

static void vl_raw_keys_for_utf8(
    const char *utf8_str,
    bool is_vni,
    char *out,
    size_t out_cap
) {
    if (!out || out_cap == 0) {
        return;
    }
    if (!utf8_str) {
        out[0] = '\0';
        return;
    }
    size_t len = 0;
    char tone_char = 0;
    const char *p = utf8_str;
    const size_t map_len = sizeof(kVlVnUtf8Map) / sizeof(kVlVnUtf8Map[0]);
    while (*p && len + 4 < out_cap) {
        size_t clen = vl_utf8_char_len((unsigned char)*p);
        if (clen == 1) {
            out[len++] = *p;
            p++;
            continue;
        }
        bool matched = false;
        for (size_t i = 0; i < map_len; i++) {
            bool is_lower = (strlen(kVlVnUtf8Map[i].lower_utf8) == clen && strncmp(p, kVlVnUtf8Map[i].lower_utf8, clen) == 0);
            bool is_upper = !is_lower && (strlen(kVlVnUtf8Map[i].upper_utf8) == clen && strncmp(p, kVlVnUtf8Map[i].upper_utf8, clen) == 0);
            if (is_lower || is_upper) {
                char base = is_upper ? kVlVnUtf8Map[i].upper_base : kVlVnUtf8Map[i].lower_base;
                out[len++] = base;
                switch (kVlVnUtf8Map[i].mod) {
                    case 1:
                        out[len++] = is_vni ? '9' : (is_upper ? 'D' : 'd');
                        break;
                    case 2:
                        out[len++] = is_vni ? '6' : kVlVnUtf8Map[i].lower_base;
                        break;
                    case 3:
                        out[len++] = is_vni ? '8' : 'w';
                        break;
                    case 4:
                        if ((base == 'o' || base == 'O') && len >= 3 &&
                            (out[len - 3] == 'u' || out[len - 3] == 'U') &&
                            (out[len - 2] == 'w' || out[len - 2] == '7')) {
                            out[len - 2] = base;
                            out[len - 1] = is_vni ? '7' : 'w';
                        } else {
                            out[len++] = is_vni ? '7' : 'w';
                        }
                        break;
                    default:
                        break;
                }
                if (kVlVnUtf8Map[i].tone > 0 && kVlVnUtf8Map[i].tone <= 5) {
                    tone_char = is_vni ? "021345"[kVlVnUtf8Map[i].tone] : "0fsrxj"[kVlVnUtf8Map[i].tone];
                }
                matched = true;
                break;
            }
        }
        if (!matched) {
            for (size_t k = 0; k < clen && p[k] && len + 1 < out_cap; k++) {
                out[len++] = p[k];
            }
        }
        p += clen;
    }
    if (tone_char != 0 && len + 1 < out_cap) {
        out[len++] = tone_char;
    }
    out[len] = '\0';
}

static size_t vl_encode_utf8_cp(uint32_t cp, char out[5]) {
    if (cp < 0x80) {
        out[0] = (char)cp;
        out[1] = '\0';
        return 1;
    }
    if (cp < 0x800) {
        out[0] = (char)(0xC0 | (cp >> 6));
        out[1] = (char)(0x80 | (cp & 0x3F));
        out[2] = '\0';
        return 2;
    }
    if (cp < 0x10000) {
        out[0] = (char)(0xE0 | (cp >> 12));
        out[1] = (char)(0x80 | ((cp >> 6) & 0x3F));
        out[2] = (char)(0x80 | (cp & 0x3F));
        out[3] = '\0';
        return 3;
    }
    if (cp <= 0x10FFFF) {
        out[0] = (char)(0xF0 | (cp >> 18));
        out[1] = (char)(0x80 | ((cp >> 12) & 0x3F));
        out[2] = (char)(0x80 | ((cp >> 6) & 0x3F));
        out[3] = (char)(0x80 | (cp & 0x3F));
        out[4] = '\0';
        return 4;
    }
    out[0] = '\0';
    return 0;
}

/*
 * Returns true only for precomposed Vietnamese codepoints emitted directly by
 * Linux `xkb:vn` keys (top-row 1..4/0 and brackets `[`/`]`: ă â ê ô đ ơ ư) or
 * the Vietnamese-exclusive Latin Extended Additional block (U+1EA0..U+1EFF).
 * Explicitly excludes Western European layout keys (e.g. French AZERTY é/è/à/ù/ç,
 * German ä/ö/ü/ß, Spanish ñ, Italian ì/ò) so EU hardware keyboards pass through cleanly.
 */
static bool vl_is_vietnamese_xkb_precomposed_cp(uint32_t cp) {
    if (cp >= 0x1EA0u && cp <= 0x1EFFu) {
        return true;
    }
    switch (cp) {
        case 0x0102u: case 0x0103u: /* Ă / ă (xkb:vn key 1) */
        case 0x00C2u: case 0x00E2u: /* Â / â (xkb:vn key 2) */
        case 0x00CAu: case 0x00EAu: /* Ê / ê (xkb:vn key 3) */
        case 0x00D4u: case 0x00F4u: /* Ô / ô (xkb:vn key 4) */
        case 0x0110u: case 0x0111u: /* Đ / đ (xkb:vn key 0) */
        case 0x01A0u: case 0x01A1u: /* Ơ / ơ (xkb:vn key ]) */
        case 0x01AFu: case 0x01B0u: /* Ư / ư (xkb:vn key [) */
            return true;
        default:
            return false;
    }
}

static bool vl_keysym_to_raw_seq(
    uint32_t keysym,
    uint32_t unicode_cp,
    bool is_vni,
    char *out_seq,
    size_t out_cap
) {
    if (!out_seq || out_cap < 5) {
        return false;
    }
    out_seq[0] = '\0';

    if (unicode_cp == 0x0300) {
        out_seq[0] = is_vni ? '2' : 'f';
        out_seq[1] = '\0';
        return true;
    }
    if (unicode_cp == 0x0301) {
        out_seq[0] = is_vni ? '1' : 's';
        out_seq[1] = '\0';
        return true;
    }
    if (unicode_cp == 0x0309 || keysym == 0xFE61) {
        out_seq[0] = is_vni ? '3' : 'r';
        out_seq[1] = '\0';
        return true;
    }
    if (unicode_cp == 0x0303) {
        out_seq[0] = is_vni ? '4' : 'x';
        out_seq[1] = '\0';
        return true;
    }
    if (unicode_cp == 0x0323 || keysym == 0xFE60) {
        out_seq[0] = is_vni ? '5' : 'j';
        out_seq[1] = '\0';
        return true;
    }
    if (unicode_cp == 0x031B || keysym == 0xFE62) {
        out_seq[0] = is_vni ? '7' : 'w';
        out_seq[1] = '\0';
        return true;
    }
    if (unicode_cp == 0x0306) {
        out_seq[0] = is_vni ? '8' : 'w';
        out_seq[1] = '\0';
        return true;
    }

    if (vl_is_vietnamese_xkb_precomposed_cp(unicode_cp)) {
        char utf8_ch[5];
        size_t ulen = vl_encode_utf8_cp(unicode_cp, utf8_ch);
        if (ulen > 1) {
            const size_t map_len = sizeof(kVlVnUtf8Map) / sizeof(kVlVnUtf8Map[0]);
            for (size_t i = 0; i < map_len; i++) {
                if ((strlen(kVlVnUtf8Map[i].lower_utf8) == ulen &&
                     memcmp(utf8_ch, kVlVnUtf8Map[i].lower_utf8, ulen) == 0) ||
                    (strlen(kVlVnUtf8Map[i].upper_utf8) == ulen &&
                     memcmp(utf8_ch, kVlVnUtf8Map[i].upper_utf8, ulen) == 0)) {
                    vl_raw_keys_for_utf8(utf8_ch, is_vni, out_seq, out_cap);
                    return out_seq[0] != '\0';
                }
            }
        }
    }
    return false;
}

static bool vl_is_numpad_digit_keysym(uint32_t keysym) {
    return keysym >= 0xFFB0u && keysym <= 0xFFB9u;
}

static uint32_t vl_normalize_numpad_keysym(uint32_t keysym) {
    if (keysym >= 0xFFB0u && keysym <= 0xFFB9u) {
        return (uint32_t)('0' + (keysym - 0xFFB0u));
    }
    switch (keysym) {
        case 0xFFAAu: return (uint32_t)'*';
        case 0xFFABu: return (uint32_t)'+';
        case 0xFFACu: return (uint32_t)',';
        case 0xFFADu: return (uint32_t)'-';
        case 0xFFAEu: return (uint32_t)'.';
        case 0xFFAFu: return (uint32_t)'/';
        case 0xFFBDu: return (uint32_t)'=';
        case 0xFF80u: return (uint32_t)' ';
        default: return keysym;
    }
}

static void vl_normalize_ui_language(const char *val, char out[8]) {
    if (!out) {
        return;
    }
    if (!val || val[0] == '\0') {
        strcpy(out, "auto");
        return;
    }
    char lo[16];
    size_t j = 0;
    for (; val[j] != '\0' && j + 1 < sizeof(lo); j++) {
        lo[j] = vl_ascii_tolower(val[j]);
    }
    lo[j] = '\0';
    static const char *const kUiCodes[8] = { "vi", "en", "es", "pt", "fr", "de", "id", "it" };
    for (int i = 0; i < 8; i++) {
        if (strcmp(lo, kUiCodes[i]) == 0 ||
            (strncmp(lo, kUiCodes[i], 2) == 0 && (lo[2] == '_' || lo[2] == '-'))) {
            strcpy(out, kUiCodes[i]);
            return;
        }
    }
    strcpy(out, "auto");
}

static int vl_resolve_ui_lang_id(const char *ui_language) {
    char norm[8];
    vl_normalize_ui_language(ui_language, norm);
    static const char *const kUiCodes[8] = { "vi", "en", "es", "pt", "fr", "de", "id", "it" };
    for (int i = 0; i < 8; i++) {
        if (strcmp(norm, kUiCodes[i]) == 0) {
            return i;
        }
    }

    char cand[128] = {0};
    const char *lc_all = getenv("LC_ALL");
    if (lc_all && lc_all[0] != '\0') {
        if (strcmp(lc_all, "C") == 0 || strcmp(lc_all, "POSIX") == 0) {
            return 1;
        }
        g_strlcpy(cand, lc_all, sizeof(cand));
    } else {
        const char *language = getenv("LANGUAGE");
        if (language && language[0] != '\0') {
            const char *colon = strchr(language, ':');
            size_t len = colon ? (size_t)(colon - language) : strlen(language);
            if (len >= sizeof(cand)) {
                len = sizeof(cand) - 1;
            }
            memcpy(cand, language, len);
            cand[len] = '\0';
        }
        if (cand[0] == '\0') {
            const char *lc_msg = getenv("LC_MESSAGES");
            if (lc_msg && lc_msg[0] != '\0') {
                g_strlcpy(cand, lc_msg, sizeof(cand));
            }
        }
        if (cand[0] == '\0') {
            const char *lang = getenv("LANG");
            if (lang && lang[0] != '\0') {
                g_strlcpy(cand, lang, sizeof(cand));
            }
        }
    }

    if (cand[0] == '\0') {
        return 1;
    }
    char c0 = vl_ascii_tolower(cand[0]);
    char c1 = vl_ascii_tolower(cand[1]);
    char c2 = cand[2];
    if (c0 != '\0' && c1 != '\0' &&
        (c2 == '\0' || c2 == '_' || c2 == '-' || c2 == '.' || c2 == '@')) {
        for (int i = 0; i < 8; i++) {
            if (c0 == kUiCodes[i][0] && c1 == kUiCodes[i][1]) {
                return i;
            }
        }
    }
    return 1;
}

static bool vl_ui_is_english(const char *ui_language) {
    return vl_resolve_ui_lang_id(ui_language) != 0;
}

static int vl_typing_lang_to_id(const char *code) {
    if (!code || code[0] == '\0') {
        return 0;
    }
    char lo[16];
    size_t j = 0;
    for (; code[j] != '\0' && j + 1 < sizeof(lo); j++) {
        lo[j] = vl_ascii_tolower(code[j]);
    }
    lo[j] = '\0';
    static const char *const kCodes[8] = { "vi", "en", "es", "pt", "fr", "de", "id", "it" };
    for (int i = 0; i < 8; i++) {
        if (strcmp(lo, kCodes[i]) == 0) {
            return i;
        }
    }
    if (strcmp(lo, "vietnamese") == 0) return 0;
    if (strcmp(lo, "english") == 0) return 1;
    if (strcmp(lo, "spanish") == 0) return 2;
    if (strcmp(lo, "portuguese") == 0) return 3;
    if (strcmp(lo, "french") == 0) return 4;
    if (strcmp(lo, "german") == 0) return 5;
    if (strcmp(lo, "indonesian") == 0) return 6;
    if (strcmp(lo, "italian") == 0) return 7;
    return 0;
}

static const char *vl_typing_lang_code(int lang_id) {
    static const char *const kCodes[8] = { "vi", "en", "es", "pt", "fr", "de", "id", "it" };
    return (lang_id >= 0 && lang_id < 8) ? kCodes[lang_id] : "vi";
}

static const char *vl_typing_lang_native_name(int lang_id) {
    static const char *const kNames[8] = {
        "Ti\xE1\xBA\xBFng Vi\xE1\xBB\x87t",
        "English",
        "Espa\xC3\xB1ol",
        "Portugu\xC3\xAAs",
        "Fran\303\247ais",
        "Deutsch",
        "Bahasa Indonesia",
        "Italiano"
    };
    return (lang_id >= 0 && lang_id < 8) ? kNames[lang_id] : kNames[0];
}

/* Dynamic GNOME Shell Top Bar symbol (IBus InputMode property).
 * GNOME Shell's js/ui/status/keyboard.js accepts 1..2 Unicode grapheme clusters
 * (`Intl.Segmenter` granularity='grapheme'): 🇻🇳T / 🇻🇳V = 2 graphemes; EN..IT = 2. */
static const char *vl_input_mode_symbol(int lang_id, vielotus_input_method_t method) {
    switch (lang_id) {
        case VIELOTUS_LANG_VIETNAMESE:
            return (method == VIELOTUS_INPUT_VNI)
                ? "\xF0\x9F\x87\xBB\xF0\x9F\x87\xB3V"
                : "\xF0\x9F\x87\xBB\xF0\x9F\x87\xB3T";
        case VIELOTUS_LANG_ENGLISH:    return "EN";
        case VIELOTUS_LANG_SPANISH:    return "ES";
        case VIELOTUS_LANG_PORTUGUESE: return "PT";
        case VIELOTUS_LANG_FRENCH:     return "FR";
        case VIELOTUS_LANG_GERMAN:     return "DE";
        case VIELOTUS_LANG_INDONESIAN: return "ID";
        case VIELOTUS_LANG_ITALIAN:    return "IT";
        default:
            return (method == VIELOTUS_INPUT_VNI)
                ? "\xF0\x9F\x87\xBB\xF0\x9F\x87\xB3V"
                : "\xF0\x9F\x87\xBB\xF0\x9F\x87\xB3T";
    }
}

static uint32_t vl_parse_enabled_languages_mask(const char *csv) {
    if (!csv || csv[0] == '\0') {
        return 0x03u;
    }
    uint32_t mask = 0u;
    const char *p = csv;
    while (*p != '\0') {
        while (*p == ',' || *p == ' ' || *p == '\t') p++;
        if (*p == '\0') break;
        char tok[16];
        size_t t = 0;
        while (*p != '\0' && *p != ',' && *p != ' ' && *p != '\t' && t + 1 < sizeof(tok)) {
            tok[t++] = vl_ascii_tolower(*p++);
        }
        tok[t] = '\0';
        static const char *const kCodes[8] = { "vi", "en", "es", "pt", "fr", "de", "id", "it" };
        for (int i = 0; i < 8; i++) {
            if (strcmp(tok, kCodes[i]) == 0) {
                mask |= (1u << (uint32_t)i);
                break;
            }
        }
        while (*p != '\0' && *p != ',') p++;
    }
    mask &= 0xFFu;
    return (mask != 0u) ? mask : 0x03u;
}

static void vl_format_enabled_languages_csv(uint32_t mask, char *out, size_t cap) {
    if (!out || cap == 0) {
        return;
    }
    uint32_t safe_mask = mask & 0xFFu;
    if (safe_mask == 0u) {
        safe_mask = 0x03u;
    }
    out[0] = '\0';
    size_t pos = 0;
    for (int i = 0; i < 8; i++) {
        if ((safe_mask & (1u << (uint32_t)i)) == 0u) continue;
        const char *code = vl_typing_lang_code(i);
        size_t clen = strlen(code);
        size_t need = clen + (pos > 0 ? 1u : 0u);
        if (pos + need + 1u > cap) break;
        if (pos > 0) out[pos++] = ',';
        memcpy(out + pos, code, clen);
        pos += clen;
        out[pos] = '\0';
    }
}

static uint32_t vl_supported_clipboard_modes(int lang_id) {
    if (g_vl.supported_clipboard_modes) {
        return g_vl.supported_clipboard_modes((vielotus_typing_language_t)lang_id);
    }
    switch (lang_id) {
        case 0: return 0x7u;
        case 2: case 3: case 4: case 5: case 7: return 0x1u;
        default: return 0x0u;
    }
}

/* Per-app presentation rules (`typing-modes.yml`): honors `passthrough` cleanly */
typedef enum {
    VL_PRESENTATION_AUTOMATIC = 0,
    VL_PRESENTATION_DIRECT_REPLACEMENT = 1,
    VL_PRESENTATION_MARKED_TEXT = 2,
    VL_PRESENTATION_PASSTHROUGH = 3
} VlPresentationMode;

typedef struct {
    char key[NIDO_MAX_RULE_KEY_LEN];
    VlPresentationMode mode;
} VlPresentationRule;

typedef struct {
    VlPresentationRule items[NIDO_MAX_PRESENTATION_RULES];
    size_t count;
    time_t loaded_mtime;
    char loaded_path[512];
} VlPresentationRules;

static void vl_presentation_rules_init(VlPresentationRules *rules) {
    if (!rules) {
        return;
    }
    rules->count = 0;
    rules->loaded_mtime = 0;
    rules->loaded_path[0] = '\0';
}

static bool vl_presentation_rule_matches(const char *rule_key, const char *app_id_lower) {
    if (!rule_key || !app_id_lower || rule_key[0] == '\0' || app_id_lower[0] == '\0') {
        return false;
    }
    if (strchr(rule_key, '*') == NULL) {
        return strcmp(rule_key, app_id_lower) == 0;
    }

    const size_t key_len = strlen(rule_key);
    const size_t id_len = strlen(app_id_lower);
    const bool anchored_start = (rule_key[0] != '*');
    const bool anchored_end = (rule_key[key_len - 1] != '*');

    char key_buf[NIDO_MAX_RULE_KEY_LEN];
    if (key_len >= sizeof(key_buf)) {
        return false;
    }
    memcpy(key_buf, rule_key, key_len + 1);

    const char *segments[16];
    size_t seg_lens[16];
    size_t seg_count = 0;
    char *cur = key_buf;
    while (seg_count < 16) {
        char *star = strchr(cur, '*');
        if (!star) {
            segments[seg_count] = cur;
            seg_lens[seg_count] = strlen(cur);
            seg_count++;
            break;
        }
        *star = '\0';
        segments[seg_count] = cur;
        seg_lens[seg_count] = (size_t)(star - cur);
        seg_count++;
        cur = star + 1;
    }

    size_t search_pos = 0;
    for (size_t idx = 0; idx < seg_count; idx++) {
        const char *seg = segments[idx];
        const size_t slen = seg_lens[idx];
        if (slen == 0) {
            continue;
        }
        if (idx == seg_count - 1 && anchored_end) {
            if (id_len < slen) {
                return false;
            }
            const size_t suffix_pos = id_len - slen;
            if (suffix_pos < search_pos) {
                return false;
            }
            return memcmp(app_id_lower + suffix_pos, seg, slen) == 0;
        }
        const char *found = strstr(app_id_lower + search_pos, seg);
        if (!found) {
            return false;
        }
        const size_t found_pos = (size_t)(found - app_id_lower);
        if (idx == 0 && anchored_start && found_pos != 0) {
            return false;
        }
        search_pos = found_pos + slen;
    }
    return true;
}

static bool vl_parse_presentation_mode(const char *raw_val, VlPresentationMode *out_mode) {
    if (!raw_val || !out_mode) {
        return false;
    }
    if (g_ascii_strcasecmp(raw_val, "automatic") == 0 || g_ascii_strcasecmp(raw_val, "auto") == 0) {
        *out_mode = VL_PRESENTATION_AUTOMATIC;
        return true;
    }
    if (g_ascii_strcasecmp(raw_val, "directReplacement") == 0 ||
        g_ascii_strcasecmp(raw_val, "direct_replacement") == 0 ||
        g_ascii_strcasecmp(raw_val, "direct") == 0) {
        *out_mode = VL_PRESENTATION_DIRECT_REPLACEMENT;
        return true;
    }
    if (g_ascii_strcasecmp(raw_val, "markedText") == 0 ||
        g_ascii_strcasecmp(raw_val, "marked_text") == 0) {
        *out_mode = VL_PRESENTATION_MARKED_TEXT;
        return true;
    }
    if (g_ascii_strcasecmp(raw_val, "passthrough") == 0) {
        *out_mode = VL_PRESENTATION_PASSTHROUGH;
        return true;
    }
    return false;
}

static void vl_presentation_rules_parse_text(VlPresentationRules *rules, const char *yaml_text) {
    if (!rules) {
        return;
    }
    rules->count = 0;
    if (!yaml_text) {
        return;
    }

    const char *p = yaml_text;
    while (*p && rules->count < NIDO_MAX_PRESENTATION_RULES) {
        const char *eol = strchr(p, '\n');
        size_t line_len = eol ? (size_t)(eol - p) : strlen(p);
        char line[256];
        if (line_len >= sizeof(line)) {
            line_len = sizeof(line) - 1;
        }
        memcpy(line, p, line_len);
        line[line_len] = '\0';
        p = eol ? (eol + 1) : (p + strlen(p));

        char *s = line;
        while (*s == ' ' || *s == '\t' || *s == '\r') {
            s++;
        }
        if (*s == '\0' || *s == '#' || (s[0] == '/' && s[1] == '/')) {
            continue;
        }
        char *colon = strchr(s, ':');
        if (!colon) {
            continue;
        }
        *colon = '\0';

        char *ks = s;
        size_t klen = strlen(ks);
        while (klen > 0 && (ks[klen - 1] == ' ' || ks[klen - 1] == '\t')) {
            ks[--klen] = '\0';
        }
        if (klen >= 2 && ((ks[0] == '"' && ks[klen - 1] == '"') || (ks[0] == '\'' && ks[klen - 1] == '\''))) {
            ks++;
            klen -= 2;
            ks[klen] = '\0';
        }
        if (klen == 0 || klen >= NIDO_MAX_RULE_KEY_LEN) {
            continue;
        }

        char *vs = colon + 1;
        while (*vs == ' ' || *vs == '\t') {
            vs++;
        }
        char *hash = strchr(vs, '#');
        if (hash) {
            *hash = '\0';
        }
        size_t vlen = strlen(vs);
        while (vlen > 0 && (vs[vlen - 1] == ' ' || vs[vlen - 1] == '\t' || vs[vlen - 1] == '\r')) {
            vs[--vlen] = '\0';
        }
        if (vlen >= 2 && ((vs[0] == '"' && vs[vlen - 1] == '"') || (vs[0] == '\'' && vs[vlen - 1] == '\''))) {
            vs++;
            vlen -= 2;
            vs[vlen] = '\0';
        }

        VlPresentationMode mode = VL_PRESENTATION_AUTOMATIC;
        if (!vl_parse_presentation_mode(vs, &mode)) {
            continue;
        }
        VlPresentationRule *dst = &rules->items[rules->count++];
        for (size_t i = 0; i < klen; i++) {
            dst->key[i] = vl_ascii_tolower(ks[i]);
        }
        dst->key[klen] = '\0';
        dst->mode = mode;
    }
}

static void vl_presentation_rules_reload_if_changed(
    VlPresentationRules *rules,
    const char *user_path
) {
    if (!rules) {
        return;
    }
    static const char *const kSysPaths[] = {
        "/usr/share/ibus-vielotus/typing-modes.yml",
        "/usr/share/vielotus/typing-modes.yml",
        "/usr/share/vielotus/VietLotusIM_VieLotusCore.resources/typing-modes.yml"
    };
    const char *chosen = NULL;
    struct stat st;
    if (user_path && user_path[0] != '\0' && stat(user_path, &st) == 0 && st.st_size >= 0 && st.st_size <= 131072) {
        chosen = user_path;
    } else {
        for (size_t i = 0; i < sizeof(kSysPaths) / sizeof(kSysPaths[0]); i++) {
            if (stat(kSysPaths[i], &st) == 0 && st.st_size > 0 && st.st_size <= 131072) {
                chosen = kSysPaths[i];
                break;
            }
        }
    }
    if (!chosen) {
        if (rules->loaded_path[0] != '\0') {
            vl_presentation_rules_init(rules);
        }
        return;
    }
    if (strcmp(rules->loaded_path, chosen) == 0 && rules->loaded_mtime == st.st_mtime) {
        return;
    }
    gchar *content = NULL;
    if (g_file_get_contents(chosen, &content, NULL, NULL)) {
        vl_presentation_rules_parse_text(rules, content);
        g_free(content);
        rules->loaded_mtime = st.st_mtime;
        g_strlcpy(rules->loaded_path, chosen, sizeof(rules->loaded_path));
    }
}

static VlPresentationMode vl_presentation_rules_resolve(
    const VlPresentationRules *rules,
    const char *app_id
) {
    if (!rules || rules->count == 0 || !app_id || app_id[0] == '\0') {
        return VL_PRESENTATION_AUTOMATIC;
    }
    char lower_id[256];
    size_t i = 0;
    for (; app_id[i] != '\0' && i + 1 < sizeof(lower_id); i++) {
        lower_id[i] = vl_ascii_tolower(app_id[i]);
    }
    lower_id[i] = '\0';
    for (size_t r = 0; r < rules->count; r++) {
        if (vl_presentation_rule_matches(rules->items[r].key, lower_id)) {
            return rules->items[r].mode;
        }
    }
    const char *colon = strchr(lower_id, ':');
    if (colon && colon[1] != '\0') {
        for (size_t r = 0; r < rules->count; r++) {
            if (vl_presentation_rule_matches(rules->items[r].key, colon + 1)) {
                return rules->items[r].mode;
            }
        }
    }
    return VL_PRESENTATION_AUTOMATIC;
}

/* Developer Mode inline (`...`) & fenced (```...```) code bypass FSM */
typedef struct {
    uint8_t consecutive_backticks;
    bool in_inline_code;
    bool in_fenced_code;
} VlDevCodeState;

static void vl_dev_code_reset(VlDevCodeState *st) {
    if (!st) {
        return;
    }
    st->consecutive_backticks = 0;
    st->in_inline_code = false;
    st->in_fenced_code = false;
}

static void vl_dev_code_on_backtick(VlDevCodeState *st) {
    if (!st) {
        return;
    }
    st->consecutive_backticks++;
    if (st->consecutive_backticks >= 3) {
        st->in_fenced_code = !st->in_fenced_code;
        st->in_inline_code = false;
        st->consecutive_backticks = 0;
    } else if (!st->in_fenced_code) {
        st->in_inline_code = !st->in_inline_code;
    }
}

static void vl_dev_code_on_non_backtick(VlDevCodeState *st) {
    if (!st) {
        return;
    }
    st->consecutive_backticks = 0;
}

static void vl_dev_code_on_newline(VlDevCodeState *st) {
    if (!st) {
        return;
    }
    st->consecutive_backticks = 0;
    st->in_inline_code = false;
}

static bool vl_dev_code_is_bypassing(const VlDevCodeState *st) {
    if (!st) {
        return false;
    }
    return st->in_inline_code || st->in_fenced_code;
}

/* ============================================================================
 * Shared Config (~/.config/vielotus/config.env & macros.json)
 * ============================================================================ */

typedef enum {
    NIDO_BS_AUTO = 0,
    NIDO_BS_FORWARD = 1,
    NIDO_BS_UINPUT = 2
} NidoBsBackend;

typedef struct {
    bool has_input_method;
    vielotus_input_method_t config_method;
    vielotus_grammar_profile_t grammar_profile;
    bool smart_bilingual;
    bool modern_orthography;
    bool quick_telex;
    bool extended_telex_w;
    bool relaxed_coda;
    bool macro_enabled;
    bool developer_mode;
    char ui_language[8];
    int typing_lang;
    uint32_t enabled_languages_mask;
    bool latin_auto_accent;
    NidoBsBackend bs_backend;
    guint bs_delay_us;
    bool trace_enabled;
} NidoConfig;

static void nido_config_defaults(NidoConfig *cfg) {
    cfg->has_input_method = false;
    cfg->config_method = VIELOTUS_INPUT_TELEX;
    cfg->grammar_profile = VIELOTUS_GRAMMAR_CLASSIC;
    cfg->smart_bilingual = true;
    cfg->modern_orthography = true;
    cfg->quick_telex = false;
    cfg->extended_telex_w = false;
    cfg->relaxed_coda = false;
    cfg->macro_enabled = false;
    cfg->developer_mode = false;
    strcpy(cfg->ui_language, "auto");
    cfg->typing_lang = VIELOTUS_LANG_VIETNAMESE;
    cfg->enabled_languages_mask = 0x03u;
    cfg->latin_auto_accent = true;
    cfg->bs_backend = NIDO_BS_AUTO;
    cfg->bs_delay_us = NIDO_DEFAULT_BS_DELAY_US;
    cfg->trace_enabled = false;
}

static bool nido_env_trace_enabled(void) {
    static int cached = -1;
    if (cached < 0) {
        const char *v = g_getenv("NIDO_IME_TRACE");
        cached = (v && (strcmp(v, "1") == 0 || g_ascii_strcasecmp(v, "true") == 0)) ? 1 : 0;
    }
    return cached == 1;
}

static void G_GNUC_PRINTF(2, 3) nido_trace(const NidoConfig *cfg, const char *fmt, ...) {
    if ((!cfg || !cfg->trace_enabled) && !nido_env_trace_enabled()) {
        return;
    }
    const char *rdir = g_get_user_runtime_dir();
    gchar *path = g_build_filename((rdir && *rdir) ? rdir : "/tmp", "nido-ime-trace.log", NULL);
    struct stat st;
    int flags = O_WRONLY | O_CREAT | O_APPEND | O_NOFOLLOW;
    if (stat(path, &st) == 0 && st.st_size > 524288) {
        flags = O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW;
    }
    int fd = open(path, flags, 0600);
    g_free(path);
    if (fd < 0) {
        return;
    }
    char body[512];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(body, sizeof(body), fmt, ap);
    va_end(ap);
    char line[600];
    int n = snprintf(line, sizeof(line), "[%" G_GINT64_FORMAT "] %s\n",
                     g_get_monotonic_time() / 1000, body);
    if (n > 0) {
        size_t wr_len = (size_t)n < sizeof(line) ? (size_t)n : sizeof(line) - 1;
        ssize_t wr = write(fd, line, wr_len);
        (void)wr;
    }
    close(fd);
}

/* ============================================================================
 * Zero-Overhead VieLotus Diagnostic Lab Trace Spool
 * ============================================================================
 * Compatible with `vielotus-lab` (Schema v1.2):
 * - Off by default (~2ns monotonic RAM check every 200ms, 0 disk I/O).
 * - Activated only when `/tmp/org.vielotus.inputmethod.lab-traces-<uid>/active.flag`
 *   exists (owned by current UID, regular file, 30-minute max TTL).
 * - Hard-blocks PASSWORD/PIN fields and protected password-manager/auth clients.
 * - Matches `target=<app>` while preserving generic Wayland/Mutter proxy tags
 *   (`gnome-shell`, `wayland`, `cap=0x...`) so Electron/Wayland apps like
 *   NidoOffice remain traceable even when the compositor omits the app ID.
 * ============================================================================ */

#define NIDO_LAB_SESSION_TTL_SEC 1800
#define NIDO_LAB_POLL_INTERVAL_US 200000ULL

typedef struct {
    uint64_t last_check_us;
    bool cached_active;
    char cached_target[96];
    const char *spool_dir_override;
} NidoLabSpoolState;

static NidoLabSpoolState g_lab_spool = {0};

static uint64_t nido_lab_now_us(void) {
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) {
        return 0;
    }
    return (uint64_t)ts.tv_sec * 1000000ULL + (uint64_t)(ts.tv_nsec / 1000ULL);
}

static void nido_lab_get_spool_dir(const NidoLabSpoolState *st, char *buf, size_t buf_size) {
    if (st && st->spool_dir_override && st->spool_dir_override[0] != '\0') {
        g_strlcpy(buf, st->spool_dir_override, buf_size);
        return;
    }
    snprintf(buf, buf_size, "/tmp/org.vielotus.inputmethod.lab-traces-%u", (unsigned int)getuid());
}

static bool nido_lab_ascii_contains_ci(const char *haystack, const char *needle) {
    if (!haystack || !needle || needle[0] == '\0') {
        return false;
    }
    size_t nlen = strlen(needle);
    for (size_t i = 0; haystack[i] != '\0'; ++i) {
        size_t j = 0;
        while (j < nlen && haystack[i + j] != '\0') {
            char hc = vl_ascii_tolower(haystack[i + j]);
            char nc = vl_ascii_tolower(needle[j]);
            if (hc != nc) {
                break;
            }
            ++j;
        }
        if (j == nlen) {
            return true;
        }
    }
    return false;
}

static bool nido_lab_is_protected_client(const char *client_tag) {
    if (!client_tag || client_tag[0] == '\0') {
        return false;
    }
    static const char *const kProtectedClients[] = {
        "1password",
        "bitwarden",
        "keepass",
        "keepassxc",
        "lastpass",
        "dashlane",
        "enpass",
        "gnome-keyring",
        "seahorse",
        "gcr-prompter",
        "pinentry",
        "polkit",
        "kwallet",
        "password",
        "auth-dialog"
    };
    size_t count = sizeof(kProtectedClients) / sizeof(kProtectedClients[0]);
    for (size_t i = 0; i < count; ++i) {
        if (nido_lab_ascii_contains_ci(client_tag, kProtectedClients[i])) {
            return true;
        }
    }
    return false;
}

static bool nido_lab_is_generic_client_tag(const char *client_tag) {
    if (!client_tag || client_tag[0] == '\0') {
        return true;
    }
    if (strncmp(client_tag, "cap=", 4) == 0) {
        return true;
    }
    char prefix[64];
    size_t pi = 0;
    while (client_tag[pi] != '\0' && client_tag[pi] != '/' && pi + 1 < sizeof(prefix)) {
        prefix[pi] = vl_ascii_tolower(client_tag[pi]);
        pi++;
    }
    prefix[pi] = '\0';
    static const char *const kGenericProxies[] = {
        "gnome-shell",
        "wayland",
        "wayland-im",
        "gtk-im",
        "gtk3-im",
        "gtk4-im",
        "qt-im",
        "xim",
        "ibus-x11",
        "fcitx5-ic",
        "fake"
    };
    size_t count = sizeof(kGenericProxies) / sizeof(kGenericProxies[0]);
    for (size_t i = 0; i < count; ++i) {
        if (strcmp(prefix, kGenericProxies[i]) == 0) {
            return true;
        }
    }
    return false;
}

static bool nido_purpose_is_sensitive(guint purpose) {
    return purpose == IBUS_INPUT_PURPOSE_PASSWORD || purpose == IBUS_INPUT_PURPOSE_PIN;
}

static void nido_lab_escape_str(const char *src, char *dst, size_t dst_size) {
    if (!dst || dst_size == 0) {
        return;
    }
    if (!src) {
        dst[0] = '\0';
        return;
    }
    size_t j = 0;
    for (size_t i = 0; src[i] != '\0' && j + 2 < dst_size; ++i) {
        unsigned char c = (unsigned char)src[i];
        if (c == '\n') {
            if (j + 3 >= dst_size) break;
            dst[j++] = '\\';
            dst[j++] = 'n';
        } else if (c == '\r') {
            if (j + 3 >= dst_size) break;
            dst[j++] = '\\';
            dst[j++] = 'r';
        } else if (c == '\t') {
            if (j + 3 >= dst_size) break;
            dst[j++] = '\\';
            dst[j++] = 't';
        } else if (c == '"') {
            if (j + 3 >= dst_size) break;
            dst[j++] = '\\';
            dst[j++] = '"';
        } else if (c < 0x20) {
            continue;
        } else {
            dst[j++] = (char)c;
        }
    }
    dst[j] = '\0';
}

static bool nido_lab_check_active_and_target(
    NidoLabSpoolState *st,
    bool is_password_field,
    const char *client_tag
) {
    if (!st || is_password_field || nido_lab_is_protected_client(client_tag)) {
        return false;
    }

    uint64_t now_us = nido_lab_now_us();
    if (st->last_check_us == 0 || (now_us - st->last_check_us) >= NIDO_LAB_POLL_INTERVAL_US) {
        st->last_check_us = now_us;
        st->cached_target[0] = '\0';

        char dir_path[256];
        char flag_path[320];
        nido_lab_get_spool_dir(st, dir_path, sizeof(dir_path));
        snprintf(flag_path, sizeof(flag_path), "%s/active.flag", dir_path);

        struct stat st_flag;
        if (lstat(flag_path, &st_flag) != 0 ||
            !S_ISREG(st_flag.st_mode) ||
            st_flag.st_uid != getuid()) {
            st->cached_active = false;
            return false;
        }

        time_t now_sec = time(NULL);
        if (now_sec > st_flag.st_mtime && (now_sec - st_flag.st_mtime) > NIDO_LAB_SESSION_TTL_SEC) {
            unlink(flag_path);
            st->cached_active = false;
            return false;
        }

        int fd = open(flag_path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
        if (fd >= 0) {
            char fbuf[512];
            ssize_t nr = read(fd, fbuf, sizeof(fbuf) - 1);
            close(fd);
            if (nr > 0) {
                fbuf[nr] = '\0';
                const char *p = strstr(fbuf, "target=");
                if (p) {
                    p += 7;
                    size_t ti = 0;
                    while (*p && *p != '\n' && *p != '\r' && ti + 1 < sizeof(st->cached_target)) {
                        st->cached_target[ti++] = *p++;
                    }
                    st->cached_target[ti] = '\0';
                    if (strcmp(st->cached_target, "*") == 0 ||
                        g_ascii_strcasecmp(st->cached_target, "all") == 0) {
                        st->cached_target[0] = '\0';
                    }
                }
            }
        }

        st->cached_active = true;
    }

    if (!st->cached_active) {
        return false;
    }
    if (st->cached_target[0] != '\0' && client_tag && client_tag[0] != '\0') {
        if (!nido_lab_is_generic_client_tag(client_tag) &&
            !nido_lab_ascii_contains_ci(client_tag, st->cached_target)) {
            return false;
        }
    }
    return true;
}

static bool nido_lab_maybe_active(NidoLabSpoolState *st) {
    if (!st) {
        return false;
    }
    uint64_t now_us = nido_lab_now_us();
    if (st->last_check_us != 0 && (now_us - st->last_check_us) < NIDO_LAB_POLL_INTERVAL_US) {
        return st->cached_active;
    }
    return nido_lab_check_active_and_target(st, false, NULL);
}

static void nido_lab_write_event_ex(
    NidoLabSpoolState *st,
    bool is_password_field,
    const char *client_tag,
    const char *event_type,
    uint64_t elapsed_us,
    const char *fmt,
    ...
) G_GNUC_PRINTF(6, 7);

static void nido_lab_write_event_ex(
    NidoLabSpoolState *st,
    bool is_password_field,
    const char *client_tag,
    const char *event_type,
    uint64_t elapsed_us,
    const char *fmt,
    ...
) {
    if (!nido_lab_check_active_and_target(st, is_password_field, client_tag)) {
        return;
    }

    char dir_path[256];
    char log_path[320];
    nido_lab_get_spool_dir(st, dir_path, sizeof(dir_path));

    mkdir(dir_path, 0700);
    struct stat dir_st;
    if (lstat(dir_path, &dir_st) != 0 || !S_ISDIR(dir_st.st_mode) || dir_st.st_uid != getuid()) {
        return;
    }

    snprintf(log_path, sizeof(log_path), "%s/events.log", dir_path);
    int fd = open(log_path, O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (fd < 0) {
        return;
    }

    struct timespec wall_ts;
    clock_gettime(CLOCK_REALTIME, &wall_ts);
    struct tm tm_info;
    localtime_r(&wall_ts.tv_sec, &tm_info);
    int msec = (int)(wall_ts.tv_nsec / 1000000L);

    char payload[1536];
    va_list args;
    va_start(args, fmt);
    vsnprintf(payload, sizeof(payload), fmt, args);
    va_end(args);

    char safe_client[48];
    nido_lab_escape_str(client_tag ? client_tag : "default", safe_client, sizeof(safe_client));

    char line[2200];
    int len = snprintf(
        line,
        sizeof(line),
        "[%02d:%02d:%02d.%03d] %-14s [ctx:%-24.24s] %-10s (%4llu us) | %s\n",
        tm_info.tm_hour,
        tm_info.tm_min,
        tm_info.tm_sec,
        msec,
        "nido-ibus",
        safe_client,
        event_type ? event_type : "EVENT",
        (unsigned long long)elapsed_us,
        payload
    );

    if (len > 0) {
        size_t to_write = (size_t)len < sizeof(line) ? (size_t)len : (sizeof(line) - 1);
        (void)flock(fd, LOCK_EX);
        ssize_t written = write(fd, line, to_write);
        (void)written;
        (void)flock(fd, LOCK_UN);
    }
    close(fd);
}

static bool parse_bool_val(const char *val, bool fallback) {
    if (!val) {
        return fallback;
    }
    if (g_ascii_strcasecmp(val, "true") == 0 || strcmp(val, "1") == 0 ||
        g_ascii_strcasecmp(val, "yes") == 0 || g_ascii_strcasecmp(val, "on") == 0) {
        return true;
    }
    if (g_ascii_strcasecmp(val, "false") == 0 || strcmp(val, "0") == 0 ||
        g_ascii_strcasecmp(val, "no") == 0 || g_ascii_strcasecmp(val, "off") == 0) {
        return false;
    }
    return fallback;
}

static gchar *get_vielotus_config_dir(void) {
    const char *snap_real_home = g_getenv("SNAP_REAL_HOME");
    if (snap_real_home && *snap_real_home) {
        return g_build_filename(snap_real_home, ".config", "vielotus", NULL);
    }
    const char *xdg = g_getenv("XDG_CONFIG_HOME");
    if (xdg && *xdg) {
        return g_build_filename(xdg, "vielotus", NULL);
    }
    const char *home = g_get_home_dir();
    return g_build_filename(home ? home : "/tmp", ".config", "vielotus", NULL);
}

static void parse_config_env_text(const char *text, NidoConfig *cfg) {
    nido_config_defaults(cfg);
    if (!text) {
        return;
    }

    gchar **lines = g_strsplit(text, "\n", -1);
    bool has_direct_bs_backend = false;
    bool has_direct_bs_delay = false;
    for (gsize i = 0; lines && lines[i]; i++) {
        gchar *line = g_strstrip(lines[i]);
        if (!*line || line[0] == '#') {
            continue;
        }
        char *eq = strchr(line, '=');
        if (!eq) {
            continue;
        }
        *eq = '\0';
        gchar *key = g_strstrip(line);
        gchar *val = g_strstrip(eq + 1);
        size_t vlen = strlen(val);
        if (vlen >= 2 && ((val[0] == '"' && val[vlen - 1] == '"') ||
                          (val[0] == '\'' && val[vlen - 1] == '\''))) {
            val[vlen - 1] = '\0';
            val++;
        }

        if (strcmp(key, "INPUT_METHOD") == 0) {
            cfg->has_input_method = true;
            if (g_ascii_strcasecmp(val, "vni") == 0 || strstr(val, "vni") != NULL || strstr(val, "VNI") != NULL) {
                cfg->config_method = VIELOTUS_INPUT_VNI;
            } else {
                cfg->config_method = VIELOTUS_INPUT_TELEX;
            }
        } else if (strcmp(key, "GRAMMAR_PROFILE") == 0) {
            if (g_ascii_strcasecmp(val, "sen_flex") == 0 ||
                g_ascii_strcasecmp(val, "sen-flex") == 0 ||
                g_ascii_strcasecmp(val, "senflex") == 0 ||
                g_ascii_strcasecmp(val, "flex") == 0 || strcmp(val, "1") == 0) {
                cfg->grammar_profile = VIELOTUS_GRAMMAR_SEN_FLEX;
            } else {
                cfg->grammar_profile = VIELOTUS_GRAMMAR_CLASSIC;
            }
        } else if (strcmp(key, "SMART_BILINGUAL") == 0) {
            cfg->smart_bilingual = parse_bool_val(val, cfg->smart_bilingual);
        } else if (strcmp(key, "MODERN_ORTHOGRAPHY") == 0) {
            cfg->modern_orthography = parse_bool_val(val, cfg->modern_orthography);
        } else if (strcmp(key, "QUICK_TELEX") == 0) {
            cfg->quick_telex = parse_bool_val(val, cfg->quick_telex);
        } else if (strcmp(key, "EXTENDED_TELEX_W") == 0) {
            cfg->extended_telex_w = parse_bool_val(val, cfg->extended_telex_w);
        } else if (strcmp(key, "RELAXED_CODA") == 0) {
            cfg->relaxed_coda = parse_bool_val(val, cfg->relaxed_coda);
        } else if (strcmp(key, "MACRO_ENABLED") == 0) {
            cfg->macro_enabled = parse_bool_val(val, cfg->macro_enabled);
        } else if (strcmp(key, "DEVELOPER_MODE") == 0) {
            cfg->developer_mode = parse_bool_val(val, cfg->developer_mode);
        } else if (strcmp(key, "UI_LANGUAGE") == 0) {
            vl_normalize_ui_language(val, cfg->ui_language);
        } else if (strcmp(key, "TYPING_LANGUAGE") == 0) {
            cfg->typing_lang = vl_typing_lang_to_id(val);
        } else if (strcmp(key, "ENABLED_LANGUAGES") == 0) {
            cfg->enabled_languages_mask = vl_parse_enabled_languages_mask(val);
        } else if (strcmp(key, "LATIN_AUTO_ACCENT") == 0) {
            cfg->latin_auto_accent = parse_bool_val(val, cfg->latin_auto_accent);
        } else if (strcmp(key, "DIRECT_BS_BACKEND") == 0 ||
                   (strcmp(key, "NIDO_BS_BACKEND") == 0 && !has_direct_bs_backend)) {
            if (strcmp(key, "DIRECT_BS_BACKEND") == 0) {
                has_direct_bs_backend = true;
            }
            if (g_ascii_strcasecmp(val, "uinput") == 0) {
                cfg->bs_backend = NIDO_BS_UINPUT;
            } else if (g_ascii_strcasecmp(val, "forward") == 0) {
                cfg->bs_backend = NIDO_BS_FORWARD;
            } else {
                cfg->bs_backend = NIDO_BS_AUTO;
            }
        } else if (strcmp(key, "DIRECT_BS_DELAY_US") == 0 ||
                   (strcmp(key, "NIDO_BS_DELAY_US") == 0 && !has_direct_bs_delay)) {
            if (strcmp(key, "DIRECT_BS_DELAY_US") == 0) {
                has_direct_bs_delay = true;
            }
            char *endp = NULL;
            unsigned long parsed = strtoul(val, &endp, 10);
            if (endp && endp != val) {
                if (parsed > NIDO_MAX_BS_DELAY_US) {
                    parsed = NIDO_MAX_BS_DELAY_US;
                }
                cfg->bs_delay_us = (guint)parsed;
            }
        } else if (strcmp(key, "NIDO_IME_TRACE") == 0) {
            cfg->trace_enabled = parse_bool_val(val, cfg->trace_enabled);
        }
    }
    g_strfreev(lines);
}

static bool save_config_key_atomic(const char *cfg_dir, const char *target_key, const char *target_val) {
    if (!cfg_dir || !target_key || !target_val) {
        return false;
    }
    if (g_mkdir_with_parents(cfg_dir, 0700) != 0) {
        return false;
    }

    gchar *cfg_path = g_build_filename(cfg_dir, "config.env", NULL);
    gchar *existing = NULL;
    g_file_get_contents(cfg_path, &existing, NULL, NULL);

    GString *out = g_string_new(NULL);
    bool replaced = false;
    if (existing) {
        gchar **lines = g_strsplit(existing, "\n", -1);
        for (gsize i = 0; lines && lines[i]; i++) {
            const char *raw = lines[i];
            if (!lines[i + 1] && *raw == '\0') {
                break;
            }
            const char *eq = strchr(raw, '=');
            if (eq && raw[0] != '#') {
                gchar *k = g_strstrip(g_strndup(raw, (gsize)(eq - raw)));
                bool match = (strcmp(k, target_key) == 0);
                g_free(k);
                if (match) {
                    if (!replaced) {
                        g_string_append_printf(out, "%s=\"%s\"\n", target_key, target_val);
                        replaced = true;
                    }
                    continue;
                }
            }
            g_string_append(out, raw);
            g_string_append_c(out, '\n');
        }
        g_strfreev(lines);
        g_free(existing);
    }
    if (!replaced) {
        g_string_append_printf(out, "%s=\"%s\"\n", target_key, target_val);
    }

    gchar *tmp_path = g_build_filename(cfg_dir, ".config.env.XXXXXX", NULL);
    int fd = mkstemp(tmp_path);
    bool ok = false;
    if (fd >= 0) {
        if (fchmod(fd, 0600) == 0) {
            ssize_t wrote = write(fd, out->str, out->len);
            if (wrote == (ssize_t)out->len && close(fd) == 0) {
                fd = -1;
                if (rename(tmp_path, cfg_path) == 0) {
                    ok = true;
                }
            }
        }
        if (fd >= 0) {
            close(fd);
        }
        if (!ok) {
            unlink(tmp_path);
        }
    }

    g_string_free(out, TRUE);
    g_free(tmp_path);
    g_free(cfg_path);
    return ok;
}

/* ============================================================================
 * Minimal UTF-8 Codepoint Diff Engine (Core Zero-Underline Math)
 * ============================================================================ */

static size_t utf8_codepoint_len(const char *s) {
    if (!s || !*s) {
        return 0;
    }
    return (size_t)g_utf8_strlen(s, -1);
}

static void gstring_pop_utf8_chars(GString *buf, int n) {
    while (n > 0 && buf && buf->len > 0) {
        const char *end = buf->str + buf->len;
        const char *prev = g_utf8_find_prev_char(buf->str, end);
        if (!prev) {
            g_string_truncate(buf, 0);
            break;
        }
        g_string_truncate(buf, (gsize)(prev - buf->str));
        n--;
    }
}

static void compute_utf8_lcp_diff(
    const char *old_utf8,
    const char *new_utf8,
    int *out_bs,
    const char **out_insert
) {
    const char *p_old = old_utf8 ? old_utf8 : "";
    const char *p_new = new_utf8 ? new_utf8 : "";

    while (*p_old && *p_new) {
        gunichar c_old = g_utf8_get_char(p_old);
        gunichar c_new = g_utf8_get_char(p_new);
        if (c_old != c_new) {
            break;
        }
        p_old = g_utf8_next_char(p_old);
        p_new = g_utf8_next_char(p_new);
    }

    *out_bs = (int)utf8_codepoint_len(p_old);
    *out_insert = p_new;
}

static bool surrounding_matches_tail(
    const char *surrounding_utf8,
    guint cursor_pos,
    const char *shadow_utf8,
    int bs
) {
    if (!surrounding_utf8 || !shadow_utf8 || bs <= 0) {
        return false;
    }
    size_t sur_len = utf8_codepoint_len(surrounding_utf8);
    size_t sha_len = utf8_codepoint_len(shadow_utf8);
    if ((size_t)bs > sha_len || (size_t)cursor_pos > sur_len || (size_t)bs > (size_t)cursor_pos) {
        return false;
    }

    const char *sur_start = g_utf8_offset_to_pointer(surrounding_utf8, (glong)(cursor_pos - (guint)bs));
    const char *sur_end = g_utf8_offset_to_pointer(surrounding_utf8, (glong)cursor_pos);
    const char *sha_start = g_utf8_offset_to_pointer(shadow_utf8, (glong)(sha_len - (size_t)bs));
    size_t sur_bytes = (size_t)(sur_end - sur_start);
    size_t sha_bytes = strlen(sha_start);
    return (sur_bytes == sha_bytes) && (memcmp(sur_start, sha_start, sur_bytes) == 0);
}

/* ============================================================================
 * Process-Wide /dev/uinput Virtual Keyboard (Tier-2 Kernel BackSpace & Keys)
 *
 * On Ubuntu 26.04 LTS (Mutter 50.1), clutter_input_method_forward_key() passes
 * source_device=NULL to clutter_event_key_new(), which rejects NULL via
 * g_return_val_if_fail(CLUTTER_IS_INPUT_DEVICE(source_device), NULL) and drops
 * 100% of ibus_engine_forward_key_event() calls on Wayland. Registering a full
 * virtual keyboard (KEY_ESC..127 -> udev ID_INPUT_KEYBOARD=1) via /dev/uinput
 * (accessible to the active seat via 70-nido-uinput.rules uaccess ACL) gives
 * Mutter a real libinput ClutterInputDevice so BackSpace & deferred Enter/Tab
 * work reliably across Firefox, NidoOffice Excel, Terminal, and GTK3/GTK4.
 * ============================================================================ */

typedef struct {
    int fd;
    bool initialized;
    bool fatal_error;
    gint64 created_at_us;
    gint64 last_fail_us;
    int last_errno;
} NidoUinput;

static NidoUinput g_uinput = { .fd = -1 };

static void uinput_emit_event(int fd, uint16_t type, uint16_t code, int32_t value) {
    struct input_event ev;
    memset(&ev, 0, sizeof(ev));
    ev.type = type;
    ev.code = code;
    ev.value = value;
    ssize_t wr = write(fd, &ev, sizeof(ev));
    (void)wr;
}

static bool uinput_ensure_open(NidoUinput *ui, const NidoConfig *cfg) {
    if (ui->initialized) {
        return true;
    }
    if (ui->fatal_error) {
        return false;
    }
    gint64 now_us = g_get_monotonic_time();
    if (ui->last_fail_us > 0 && now_us >= ui->last_fail_us &&
        (now_us - ui->last_fail_us) < NIDO_UINPUT_RETRY_US) {
        return false;
    }
    int fd = open("/dev/uinput", O_WRONLY | O_NONBLOCK);
    if (fd < 0) {
        ui->last_fail_us = now_us;
        ui->last_errno = errno;
        nido_trace(cfg, "UINPUT_OPEN_FAIL errno=%d", ui->last_errno);
        return false;
    }

    bool ok = true;
    ok &= (ioctl(fd, UI_SET_EVBIT, EV_KEY) == 0);
    ok &= (ioctl(fd, UI_SET_EVBIT, EV_SYN) == 0);
    /* Register KEY_ESC (1) .. 127 so systemd udev-builtin-input_id sets
     * ID_INPUT_KEYBOARD=1 (requires bits 1..31) and libinput attaches this
     * device as a full keyboard capable of BackSpace, Enter, Tab, and arrows. */
    for (int k = 1; k <= 127; k++) {
        ok &= (ioctl(fd, UI_SET_KEYBIT, k) == 0);
    }

    struct uinput_setup usetup;
    memset(&usetup, 0, sizeof(usetup));
    usetup.id.bustype = BUS_VIRTUAL;
    usetup.id.vendor = 0x1D6B;
    usetup.id.product = 0x564C; /* "VL" */
    usetup.id.version = 2;
    snprintf(usetup.name, UINPUT_MAX_NAME_SIZE, "NidoOS SenBoard Virtual Keyboard");

    ok &= (ioctl(fd, UI_DEV_SETUP, &usetup) == 0);
    ok &= (ioctl(fd, UI_DEV_CREATE) == 0);
    if (!ok) {
        int err_code = errno;
        close(fd);
        ui->fatal_error = true;
        ui->last_errno = err_code;
        nido_trace(cfg, "UINPUT_CREATE_FAIL errno=%d", err_code);
        return false;
    }

    ui->fd = fd;
    ui->initialized = true;
    ui->created_at_us = now_us;
    ui->last_fail_us = 0;
    ui->last_errno = 0;
    nido_trace(cfg, "UINPUT_READY fd=%d", fd);
    return true;
}

static guint uinput_remaining_warmup_ms(const NidoUinput *ui, gint64 now_us) {
    if (!ui || !ui->initialized || ui->created_at_us <= 0) {
        return 0;
    }
    gint64 elapsed = now_us - ui->created_at_us;
    if (elapsed < 0 || elapsed >= NIDO_UINPUT_WARMUP_US) {
        return 0;
    }
    return (guint)((NIDO_UINPUT_WARMUP_US - elapsed + 999) / 1000);
}

static bool uinput_send_key_code(NidoUinput *ui, uint16_t evdev_code, int count, bool with_shift) {
    if (count <= 0) {
        return true;
    }
    if (!ui || !ui->initialized || ui->fd < 0 || evdev_code == 0 || evdev_code > 127) {
        return false;
    }
    if (with_shift) {
        uinput_emit_event(ui->fd, EV_KEY, KEY_LEFTSHIFT, 1);
        uinput_emit_event(ui->fd, EV_SYN, SYN_REPORT, 0);
    }
    for (int i = 0; i < count; i++) {
        uinput_emit_event(ui->fd, EV_KEY, evdev_code, 1);
        uinput_emit_event(ui->fd, EV_SYN, SYN_REPORT, 0);
        uinput_emit_event(ui->fd, EV_KEY, evdev_code, 0);
        uinput_emit_event(ui->fd, EV_SYN, SYN_REPORT, 0);
    }
    if (with_shift) {
        uinput_emit_event(ui->fd, EV_KEY, KEY_LEFTSHIFT, 0);
        uinput_emit_event(ui->fd, EV_SYN, SYN_REPORT, 0);
    }
    return true;
}

static uint16_t uinput_map_keyval_to_evdev(guint keyval, guint keycode) {
    if (keycode >= 1u && keycode <= 127u) {
        return (uint16_t)keycode;
    }
    switch (keyval) {
        case IBUS_KEY_BackSpace: return KEY_BACKSPACE;
        case IBUS_KEY_Return:
        case IBUS_KEY_Linefeed:
        case '\r':
        case '\n':               return KEY_ENTER;
        case IBUS_KEY_KP_Enter:  return KEY_KPENTER;
        case IBUS_KEY_Tab:
        case IBUS_KEY_ISO_Left_Tab:
        case IBUS_KEY_KP_Tab:
        case '\t':               return KEY_TAB;
        case IBUS_KEY_Escape:
        case 0x1bu:              return KEY_ESC;
        case IBUS_KEY_Delete:    return KEY_DELETE;
        case IBUS_KEY_Home:      return KEY_HOME;
        case IBUS_KEY_End:       return KEY_END;
        case IBUS_KEY_Left:      return KEY_LEFT;
        case IBUS_KEY_Right:     return KEY_RIGHT;
        case IBUS_KEY_Up:        return KEY_UP;
        case IBUS_KEY_Down:      return KEY_DOWN;
        case IBUS_KEY_Page_Up:   return KEY_PAGEUP;
        case IBUS_KEY_Page_Down: return KEY_PAGEDOWN;
        default:                 return 0;
    }
}

static guint nido_compute_uinput_post_barrier_ms(int total_bs) {
    if (total_bs <= 1) {
        return NIDO_UINPUT_POST_BARRIER_BASE_MS;
    }
    guint scaled = NIDO_UINPUT_POST_BARRIER_BASE_MS +
                   (guint)(total_bs - 1) * NIDO_UINPUT_POST_BARRIER_STEP_MS;
    return scaled > NIDO_UINPUT_POST_BARRIER_MAX_MS ? NIDO_UINPUT_POST_BARRIER_MAX_MS : scaled;
}

static void uinput_close(NidoUinput *ui) {
    if (ui->initialized && ui->fd >= 0) {
        ioctl(ui->fd, UI_DEV_DESTROY);
        close(ui->fd);
    }
    ui->fd = -1;
    ui->initialized = false;
    ui->fatal_error = false;
    ui->created_at_us = 0;
    ui->last_fail_us = 0;
    ui->last_errno = 0;
}

/* ============================================================================
 * Pure Direct-Replacement Core (Shared Between Live Engine and --self-test)
 * ============================================================================ */

typedef struct {
    void (*commit_text)(void *ctx, const char *utf8);
    void (*delete_and_commit)(void *ctx, int bs, const char *utf8, const char *prev_shadow);
} NidoSink;

typedef struct {
    vielotus_session_t session;
    vielotus_input_method_t method;
    NidoConfig cfg;
    guint purpose;
    VlPresentationMode active_presentation_mode;
    VlDevCodeState dev_code;
    char shadow[NIDO_SHADOW_MAX];
    char last_committed[NIDO_SHADOW_MAX];
    char latin_raw_word[128];
    char latin_last_committed[128];
    int post_commit_state; /* 0 = idle, 1 = space committed, 2 = space deleted (BS2 may rehydrate) */
} NidoCoreState;

static void core_clear_shadow(NidoCoreState *st) {
    st->shadow[0] = '\0';
}

static void core_set_shadow(NidoCoreState *st, const char *utf8) {
    if (!utf8 || !*utf8) {
        st->shadow[0] = '\0';
        return;
    }
    g_strlcpy(st->shadow, utf8, sizeof(st->shadow));
}

static void core_clear_post_commit(NidoCoreState *st) {
    st->last_committed[0] = '\0';
    st->post_commit_state = 0;
}

static void core_arm_post_commit(NidoCoreState *st, const char *utf8) {
    if (!utf8 || !*utf8) {
        core_clear_post_commit(st);
        return;
    }
    g_strlcpy(st->last_committed, utf8, sizeof(st->last_committed));
    st->post_commit_state = 1;
}

static void core_apply_config(NidoCoreState *st) {
    if (!st->session) {
        return;
    }
    g_vl.set_input_method(st->session, st->method);
    if (g_vl.set_grammar_profile) {
        g_vl.set_grammar_profile(st->session, (int32_t)st->cfg.grammar_profile);
    }
    if (g_vl.set_smart_bilingual) {
        g_vl.set_smart_bilingual(st->session, st->cfg.smart_bilingual);
    }
    if (g_vl.set_modern_orthography) {
        g_vl.set_modern_orthography(st->session, st->cfg.modern_orthography);
    }
    if (g_vl.set_quick_telex) {
        g_vl.set_quick_telex(st->session, st->cfg.quick_telex);
    }
    if (g_vl.set_extended_telex_w) {
        g_vl.set_extended_telex_w(st->session, st->cfg.extended_telex_w);
    }
    if (g_vl.set_relaxed_coda) {
        g_vl.set_relaxed_coda(st->session, st->cfg.relaxed_coda);
    }
    if (g_vl.set_macro_enabled) {
        g_vl.set_macro_enabled(st->session, st->cfg.macro_enabled);
    }
    if (g_vl.set_typing_language) {
        g_vl.set_typing_language(st->session, (vielotus_typing_language_t)st->cfg.typing_lang);
    }
    if (g_vl.set_latin_auto_accent) {
        g_vl.set_latin_auto_accent(st->session, st->cfg.latin_auto_accent);
    }
    if (!st->cfg.developer_mode) {
        vl_dev_code_reset(&st->dev_code);
    }
}

static void core_reset(NidoCoreState *st) {
    if (st->session) {
        g_vl.reset_session(st->session);
    }
    core_clear_shadow(st);
    core_clear_post_commit(st);
    st->latin_raw_word[0] = '\0';
    st->latin_last_committed[0] = '\0';
    vl_dev_code_reset(&st->dev_code);
}

static void core_replay_raw_keys(NidoCoreState *st, const char *raw_keys) {
    g_vl.reset_session(st->session);
    for (size_t i = 0; raw_keys && raw_keys[i] != '\0'; i++) {
        g_vl.feed_char(st->session, (uint32_t)(unsigned char)raw_keys[i]);
    }
}

/* ============================================================================
 * Surrounding-Text Cursor-Jump Guard (NidoSurGuard)
 * ============================================================================ */

typedef struct {
    gchar *last_text;
    gchar *last_suffix;
    guint last_cursor;
    guint last_anchor;
    bool has_last;
    bool client_echo_verified;
    bool transient_sink;
    bool last_echo_matched;
    bool autocomplete_suspected;
    bool expect_updates;
    gint64 last_key_time_us;
} NidoSurGuard;

static const char *extract_suffix_after_cursor(const char *txt, guint cursor_pos) {
    if (!txt || !*txt) {
        return "";
    }
    size_t len = utf8_codepoint_len(txt);
    if ((size_t)cursor_pos >= len) {
        return "";
    }
    return g_utf8_offset_to_pointer(txt, (glong)cursor_pos);
}

static bool suffix_looks_like_autocomplete(const char *suffix) {
    if (!suffix || *suffix == '\0') {
        return false;
    }
    gunichar c = g_utf8_get_char(suffix);
    return g_unichar_isalnum(c) || c == '.' || c == '/' || c == '-' || c == '_' || c == ':';
}

static void sur_guard_clear(NidoSurGuard *sg) {
    g_free(sg->last_text);
    sg->last_text = NULL;
    g_free(sg->last_suffix);
    sg->last_suffix = NULL;
    sg->last_cursor = 0;
    sg->last_anchor = 0;
    sg->has_last = false;
    sg->client_echo_verified = false;
    sg->transient_sink = false;
    sg->last_echo_matched = false;
    sg->autocomplete_suspected = false;
    sg->expect_updates = false;
    sg->last_key_time_us = 0;
}

static bool surrounding_matches_post_commit(
    const NidoCoreState *st,
    const char *sur_str,
    guint cursor_pos
) {
    if (!sur_str || st->last_committed[0] == '\0') {
        return false;
    }
    size_t word_len = utf8_codepoint_len(st->last_committed);
    if (word_len == 0) {
        return false;
    }
    if (st->post_commit_state == 2) {
        return surrounding_matches_tail(sur_str, cursor_pos, st->last_committed, (int)word_len);
    }
    if (st->post_commit_state == 1) {
        if ((size_t)cursor_pos < word_len + 1) {
            return false;
        }
        size_t sur_len = utf8_codepoint_len(sur_str);
        if ((size_t)cursor_pos > sur_len) {
            return false;
        }
        const char *sp_ptr = g_utf8_offset_to_pointer(sur_str, (glong)(cursor_pos - 1));
        if (g_utf8_get_char(sp_ptr) != ' ') {
            return false;
        }
        return surrounding_matches_tail(sur_str, cursor_pos - 1, st->last_committed, (int)word_len);
    }
    return false;
}

static bool sur_guard_on_update(
    NidoSurGuard *sg,
    NidoCoreState *st,
    const char *new_str,
    guint cursor_pos,
    guint anchor_pos,
    bool pending_in_flight,
    gint64 now_us
) {
    const char *txt = new_str ? new_str : "";
    bool same_text = sg->has_last && sg->last_text && (strcmp(txt, sg->last_text) == 0);
    bool cursor_moved = same_text && (cursor_pos != sg->last_cursor || anchor_pos != sg->last_anchor);
    guint sel_start = cursor_pos < anchor_pos ? cursor_pos : anchor_pos;
    const char *new_suffix = extract_suffix_after_cursor(txt, sel_start);

    /* Once a client is identified as a transient hidden-DOM input sink (e.g.
     * Univer Sheets / NidoOffice Excel wiping contenteditable.innerHTML = ""
     * after every keystroke), its surrounding text never persists across keys.
     * Keep tracking raw snapshots but never let sink clears wipe active words. */
    if (sg->transient_sink) {
        sg->client_echo_verified = false;
        sg->autocomplete_suspected = false;
        sg->last_echo_matched = false;
        sg->expect_updates = false;
        if (!same_text || !sg->last_text) {
            g_free(sg->last_text);
            sg->last_text = g_strdup(txt);
        }
        if (!sg->last_suffix || strcmp(sg->last_suffix, new_suffix) != 0) {
            g_free(sg->last_suffix);
            sg->last_suffix = g_strdup(new_suffix);
        }
        sg->last_cursor = cursor_pos;
        sg->last_anchor = anchor_pos;
        sg->has_last = true;
        return false;
    }

    bool has_active = (st->shadow[0] != '\0') || (st->post_commit_state != 0) ||
                      (st->session && g_vl.is_composing(st->session));

    bool matches_shadow = false;
    size_t sha_len = 0;
    if (st->shadow[0] != '\0') {
        sha_len = utf8_codepoint_len(st->shadow);
        matches_shadow = (sha_len > 0) &&
                         surrounding_matches_tail(txt, sel_start, st->shadow, (int)sha_len);
    }
    bool matches_post = (st->post_commit_state != 0 && cursor_pos == anchor_pos) &&
                        surrounding_matches_post_commit(st, txt, cursor_pos);

    /* Detect transient hidden-DOM input sinks (Univer / NidoOffice Excel, canvas
     * spreadsheets): client echoes our just-typed text (e.g. "g", cur=1, anc=1),
     * then JS immediately clears innerHTML = "" within ~5-40ms (SUR "", cur=0,
     * anc=0) while no BackSpace/Delete/Enter/navigation cleared `st->shadow`. */
    bool wiped_to_empty = (txt[0] == '\0' && cursor_pos == 0 && anchor_pos == 0);
    bool recent_key = (sg->last_key_time_us > 0 && now_us >= sg->last_key_time_us &&
                       (now_us - sg->last_key_time_us) <= NIDO_TRANSIENT_SINK_WIPE_WINDOW_US);
    if (!pending_in_flight && wiped_to_empty && recent_key &&
        sg->has_last && sg->last_text && sg->last_text[0] != '\0' &&
        sg->last_cursor == sg->last_anchor &&
        sha_len > 0 && sg->last_echo_matched) {
        size_t prev_cp = utf8_codepoint_len(sg->last_text);
        if (prev_cp > 0 && (size_t)sg->last_cursor == prev_cp && prev_cp <= sha_len) {
            sg->transient_sink = true;
            sg->client_echo_verified = false;
            sg->autocomplete_suspected = false;
            sg->last_echo_matched = false;
            sg->expect_updates = false;
            g_free(sg->last_text);
            sg->last_text = g_strdup("");
            g_free(sg->last_suffix);
            sg->last_suffix = g_strdup("");
            sg->last_cursor = 0;
            sg->last_anchor = 0;
            sg->has_last = true;
            return false;
        }
    }

    if (matches_shadow || matches_post) {
        sg->client_echo_verified = true;
    }

    bool suffix_changed = sg->has_last && (!sg->last_suffix || strcmp(new_suffix, sg->last_suffix) != 0);
    if (cursor_pos != anchor_pos) {
        sg->autocomplete_suspected = matches_shadow;
    } else if (new_suffix[0] == '\0') {
        sg->autocomplete_suspected = false;
    } else if (matches_shadow && suffix_looks_like_autocomplete(new_suffix)) {
        if (suffix_changed || (!sg->has_last && (size_t)cursor_pos == sha_len)) {
            sg->autocomplete_suspected = true;
        }
    } else if (!matches_shadow && !pending_in_flight) {
        sg->autocomplete_suspected = false;
    }

    bool did_reset = false;
    if (!pending_in_flight && has_active && sg->client_echo_verified) {
        if (cursor_pos != anchor_pos) {
            if (!matches_shadow) {
                core_reset(st);
                sg->expect_updates = false;
                did_reset = true;
            } else {
                sg->expect_updates = false;
            }
        } else if (cursor_moved) {
            if (sg->expect_updates && (matches_shadow || matches_post)) {
                sg->expect_updates = false;
            } else {
                core_reset(st);
                sg->expect_updates = false;
                did_reset = true;
            }
        } else if (!same_text) {
            if (matches_shadow || matches_post) {
                sg->expect_updates = false;
            } else if (!sg->expect_updates) {
                core_reset(st);
                did_reset = true;
            }
        }
    } else if (matches_shadow || matches_post) {
        sg->expect_updates = false;
    }

    if (did_reset) {
        sg->last_echo_matched = false;
    } else if (matches_shadow) {
        sg->last_echo_matched = true;
    } else if (!same_text || !sg->has_last) {
        sg->last_echo_matched = false;
    }

    if (!same_text || !sg->last_text) {
        g_free(sg->last_text);
        sg->last_text = g_strdup(txt);
    }
    if (!sg->last_suffix || strcmp(sg->last_suffix, new_suffix) != 0) {
        g_free(sg->last_suffix);
        sg->last_suffix = g_strdup(new_suffix);
    }
    sg->last_cursor = cursor_pos;
    sg->last_anchor = anchor_pos;
    sg->has_last = true;
    return did_reset;
}

static bool sur_guard_needs_space_clear(
    const NidoSurGuard *sg,
    const char *sur_str,
    guint cursor_pos,
    guint anchor_pos,
    const char *match_shadow,
    int bs
) {
    if (!sg || !sur_str || !match_shadow || bs <= 0) {
        return false;
    }
    if (cursor_pos != anchor_pos) {
        guint sel_start = cursor_pos < anchor_pos ? cursor_pos : anchor_pos;
        return surrounding_matches_tail(sur_str, sel_start, match_shadow, bs);
    }
    const char *cur_suffix = extract_suffix_after_cursor(sur_str, cursor_pos);
    if (cur_suffix[0] == '\0') {
        return false;
    }
    if (!suffix_looks_like_autocomplete(cur_suffix)) {
        return false;
    }
    if (sg->autocomplete_suspected) {
        return true;
    }
    if (!sg->has_last &&
        (size_t)cursor_pos == utf8_codepoint_len(match_shadow) &&
        surrounding_matches_tail(sur_str, cursor_pos, match_shadow, bs)) {
        return true;
    }
    if (sg->has_last && (!sg->last_suffix || strcmp(cur_suffix, sg->last_suffix) != 0) &&
        surrounding_matches_tail(sur_str, cursor_pos, match_shadow, bs)) {
        return true;
    }
    return false;
}

static bool sur_guard_before_key(
    NidoSurGuard *sg,
    NidoCoreState *st,
    guint keyval,
    const char *sur_str,
    guint cursor_pos,
    guint anchor_pos,
    gint64 now_us
) {
    /* Only trust surrounding-text mismatch resets on clients that have actually
     * echoed our typed shadow at least once and do not clear a transient DOM sink. */
    if (!sg->has_last || !sg->client_echo_verified || sg->transient_sink || !sur_str) {
        return false;
    }
    bool settled = !sg->expect_updates ||
                   (sg->last_key_time_us > 0 &&
                    (now_us - sg->last_key_time_us) >= NIDO_SURROUNDING_SYNC_GRACE_US);
    guint sel_start = cursor_pos < anchor_pos ? cursor_pos : anchor_pos;

    if (st->shadow[0] != '\0') {
        size_t sha_len = utf8_codepoint_len(st->shadow);
        bool matches = (sha_len > 0) &&
                       surrounding_matches_tail(sur_str, sel_start, st->shadow, (int)sha_len);
        if (cursor_pos != anchor_pos && !matches) {
            core_reset(st);
            sg->expect_updates = false;
            return true;
        }
        if (settled && !matches) {
            core_reset(st);
            sg->expect_updates = false;
            return true;
        }
    } else if (st->post_commit_state != 0 && keyval == IBUS_KEY_BackSpace) {
        if (cursor_pos != anchor_pos) {
            core_reset(st);
            sg->expect_updates = false;
            return true;
        }
        if (settled && !surrounding_matches_post_commit(st, sur_str, cursor_pos)) {
            core_reset(st);
            sg->expect_updates = false;
            return true;
        }
    }
    return false;
}

/* ============================================================================
 * Clean Client Surrounding-Text Snapshot (Immune to libibus Anchor Cache Bug)
 *
 * Upstream ibus_engine_delete_surrounding_text() mutates libibus's private
 * surrounding_cursor_pos without updating selection_anchor_pos, synthesizing a
 * fake selection (cursor != anchor) until the next async set_surrounding_text
 * callback arrives. Tracking only real client updates eliminates false resets
 * and false Tier-1 probe failures during rapid multi-diacritic typing.
 * ============================================================================ */

typedef struct {
    gchar *text;
    guint cursor_pos;
    guint anchor_pos;
    uint64_t seq;
    bool valid;
} NidoSurCache;

static void sur_cache_clear(NidoSurCache *sc) {
    g_free(sc->text);
    sc->text = NULL;
    sc->cursor_pos = 0;
    sc->anchor_pos = 0;
    sc->valid = false;
}

static void sur_cache_set(NidoSurCache *sc, const char *text, guint cursor_pos, guint anchor_pos) {
    g_free(sc->text);
    sc->text = g_strdup(text ? text : "");
    sc->cursor_pos = cursor_pos;
    sc->anchor_pos = anchor_pos;
    sc->seq++;
    sc->valid = true;
}

/* ============================================================================
 * Self-Verifying Tier-1 Surrounding Delete Probe (Wayland Firefox/Electron)
 * ============================================================================ */

typedef struct {
    bool failed;
    bool probe_pending;
    int orig_bs;
    char inserted[NIDO_SHADOW_MAX];
    char expected[NIDO_SHADOW_MAX];
    char broken_concat[NIDO_SHADOW_MAX * 2];
    gint64 probe_time_us;
    uint64_t armed_sur_seq;
} NidoTier1Probe;

static void tier1_probe_clear(NidoTier1Probe *tp) {
    tp->failed = false;
    tp->probe_pending = false;
    tp->orig_bs = 0;
    tp->inserted[0] = '\0';
    tp->expected[0] = '\0';
    tp->broken_concat[0] = '\0';
    tp->probe_time_us = 0;
    tp->armed_sur_seq = 0;
}

static void tier1_probe_arm(
    NidoTier1Probe *tp,
    const char *prev_shadow,
    int orig_bs,
    const char *inserted_utf8,
    const char *expected_shadow,
    gint64 now_us,
    uint64_t sur_seq
) {
    if (!expected_shadow || !*expected_shadow) {
        tp->probe_pending = false;
        return;
    }
    tp->probe_pending = true;
    tp->orig_bs = orig_bs;
    g_strlcpy(tp->inserted, inserted_utf8 ? inserted_utf8 : "", sizeof(tp->inserted));
    g_strlcpy(tp->expected, expected_shadow, sizeof(tp->expected));
    if (prev_shadow && *prev_shadow && inserted_utf8 && *inserted_utf8) {
        snprintf(tp->broken_concat, sizeof(tp->broken_concat), "%s%s", prev_shadow, inserted_utf8);
    } else {
        tp->broken_concat[0] = '\0';
    }
    tp->probe_time_us = now_us;
    tp->armed_sur_seq = sur_seq;
}

static bool tier1_probe_observe(
    NidoTier1Probe *tp,
    const char *sur_str,
    guint cursor_pos,
    guint anchor_pos,
    gint64 now_us,
    uint64_t sur_seq,
    bool *out_needs_heal
) {
    if (out_needs_heal) {
        *out_needs_heal = false;
    }
    if (!tp->probe_pending) {
        return false;
    }
    /* Ignore stale snapshots captured before the Tier-1 operation was emitted. */
    if (sur_seq <= tp->armed_sur_seq) {
        return false;
    }
    if (tp->probe_time_us > 0 && now_us > tp->probe_time_us &&
        (now_us - tp->probe_time_us) > NIDO_TIER1_PROBE_TTL_US) {
        tp->probe_pending = false;
        return false;
    }
    if (!sur_str) {
        return false;
    }
    size_t exp_len = utf8_codepoint_len(tp->expected);
    if (exp_len > 0 && cursor_pos == anchor_pos &&
        surrounding_matches_tail(sur_str, cursor_pos, tp->expected, (int)exp_len)) {
        tp->probe_pending = false;
        return false;
    }
    if (tp->broken_concat[0] != '\0') {
        size_t brk_len = utf8_codepoint_len(tp->broken_concat);
        guint sel_start = cursor_pos < anchor_pos ? cursor_pos : anchor_pos;
        if (brk_len > 0 &&
            surrounding_matches_tail(sur_str, sel_start, tp->broken_concat, (int)brk_len)) {
            tp->failed = true;
            tp->probe_pending = false;
            if (out_needs_heal) {
                *out_needs_heal = (tp->orig_bs > 0 && tp->inserted[0] != '\0');
            }
            return true;
        }
        /* Fast typists may emit trailing characters (e.g. "goõ ") before Firefox echoes.
         * Flag Tier 1 as failed without auto-healing so trailing user text stays intact. */
        if (brk_len > 0) {
            for (guint trail = 1; trail <= 4 && trail < sel_start; trail++) {
                if (surrounding_matches_tail(sur_str, sel_start - trail, tp->broken_concat, (int)brk_len)) {
                    tp->failed = true;
                    tp->probe_pending = false;
                    return true;
                }
            }
        }
    }
    if (cursor_pos != anchor_pos && exp_len > 0) {
        guint sel_start = cursor_pos < anchor_pos ? cursor_pos : anchor_pos;
        if (surrounding_matches_tail(sur_str, sel_start, tp->expected, (int)exp_len)) {
            tp->probe_pending = false;
            return false;
        }
        tp->failed = true;
        tp->probe_pending = false;
        return true;
    }
    return false;
}

static guint nido_compute_post_bs_delay_ms(guint bs_delay_us, int total_bs) {
    guint base_ms = (bs_delay_us + 999u) / 1000u;
    if (base_ms == 0 || total_bs <= 1) {
        return base_ms;
    }
    guint scaled = base_ms + (guint)(total_bs - 1) * NIDO_MULTI_BS_STEP_MS;
    guint max_ms = (NIDO_MAX_BS_DELAY_US + 999u) / 1000u;
    return scaled > max_ms ? max_ms : scaled;
}

static guint nido_compute_pre_bs_wait_ms(gint64 last_commit_us, gint64 now_us, bool space_clear) {
    if (space_clear) {
        return NIDO_SPACE_CLEAR_SETTLE_MS;
    }
    if (last_commit_us > 0 && now_us >= last_commit_us) {
        gint64 elapsed = now_us - last_commit_us;
        if (elapsed < NIDO_PRE_BS_SETTLE_US) {
            return (guint)((NIDO_PRE_BS_SETTLE_US - elapsed + 999) / 1000);
        }
    }
    return 0;
}

static bool nido_should_ignore_engine_reset(
    bool has_pending_commit,
    gint64 synthetic_bs_guard_until_us,
    gint64 now_us
) {
    return has_pending_commit || (synthetic_bs_guard_until_us > 0 && now_us < synthetic_bs_guard_until_us);
}

/* ============================================================================
 * Zero-Underline Mid-Word & Existing-Word Surrounding Adoption (v2.0.11 Parity)
 * ============================================================================ */

static bool core_is_ime_modifier_key(const NidoCoreState *st, guint keyval) {
    if (st->method == VIELOTUS_INPUT_VNI) {
        return (keyval >= '0' && keyval <= '9');
    }
    char lower = vl_ascii_tolower((char)keyval);
    return (lower == 's' || lower == 'f' || lower == 'r' || lower == 'x' || lower == 'j' ||
            lower == 'w' || lower == 'a' || lower == 'e' || lower == 'o' || lower == 'd' || lower == 'z');
}

static bool try_adopt_candidate_word(
    NidoCoreState *st,
    const char *word_utf8,
    guint word_cp,
    guint keyval,
    const char *full_sur_str,
    char *out_after,
    size_t out_after_cap
) {
    char canon_raw[256];
    vl_raw_keys_for_utf8(word_utf8, st->method == VIELOTUS_INPUT_VNI, canon_raw, sizeof(canon_raw));
    if (canon_raw[0] == '\0') {
        return false;
    }
    g_vl.reset_session(st->session);
    if (g_vl.append_context && (vl_has_non_ascii(word_utf8) || vl_has_non_ascii(full_sur_str))) {
        g_vl.append_context(st->session, "ự");
    }
    for (size_t i = 0; canon_raw[i] != '\0'; i++) {
        g_vl.feed_char(st->session, (uint32_t)(unsigned char)canon_raw[i]);
    }
    const char *reconstructed = g_vl.get_composing_text(st->session);
    if (g_vl.is_composing(st->session) && reconstructed && strcmp(reconstructed, word_utf8) == 0) {
        g_vl.feed_char(st->session, (uint32_t)keyval);
        const char *after_comp = g_vl.get_composing_text(st->session);
        if (g_vl.is_composing(st->session) &&
            after_comp &&
            utf8_codepoint_len(after_comp) == (size_t)word_cp &&
            strcmp(after_comp, word_utf8) != 0 &&
            vl_has_non_ascii(after_comp)) {
            g_strlcpy(out_after, after_comp, out_after_cap);
            return true;
        }
    }
    g_vl.reset_session(st->session);
    return false;
}

/*
 * When idle and the user presses a Telex/VNI modifier inside or right after an
 * existing word (e.g. `gõ thử đư|c` + `r` -> `gõ thử đử|c`, or `chao|` + `f` -> `chào|`),
 * safely reconstruct the Vietnamese syllable and compute an atomic zero-underline
 * delete_surrounding_text + commit_text edit. Returns false for plain English words
 * such as `hello|` + `s` -> `hellos`.
 */
static bool core_try_adopt_surrounding_modifier(
    NidoCoreState *st,
    guint keyval,
    const char *sur_str,
    guint cursor_pos,
    guint anchor_pos,
    gint *out_del_offset,
    guint *out_del_len,
    gchar **out_commit_text
) {
    if (!st || !st->session || !sur_str || sur_str[0] == '\0' || cursor_pos != anchor_pos) {
        return false;
    }
    if (st->cfg.typing_lang != VIELOTUS_LANG_VIETNAMESE) {
        return false;
    }
    if (g_vl.is_composing(st->session) || st->shadow[0] != '\0') {
        return false;
    }
    if (!core_is_ime_modifier_key(st, keyval)) {
        return false;
    }

    size_t total_chars = utf8_codepoint_len(sur_str);
    if (cursor_pos > (guint)total_chars) {
        cursor_pos = (guint)total_chars;
    }

    const gchar *cursor_ptr = g_utf8_offset_to_pointer(sur_str, (glong)cursor_pos);
    const gchar *word_start_ptr = cursor_ptr;
    guint left_chars = 0;
    while (word_start_ptr > sur_str && left_chars < 15) {
        const gchar *prev_p = g_utf8_prev_char(word_start_ptr);
        if (!g_unichar_isalpha(g_utf8_get_char(prev_p))) {
            break;
        }
        word_start_ptr = prev_p;
        left_chars++;
    }

    const gchar *word_end_ptr = cursor_ptr;
    guint right_chars = 0;
    while (*word_end_ptr && right_chars < 15) {
        if (!g_unichar_isalpha(g_utf8_get_char(word_end_ptr))) {
            break;
        }
        word_end_ptr = g_utf8_next_char(word_end_ptr);
        right_chars++;
    }

    /* Priority 1: Transform the slice strictly to the left of the cursor so mid-word
     * edits like `gõ thử đư|c` + `r` -> `gõ thử đử|c` preserve the cursor position. */
    if (left_chars >= 1 && left_chars <= 15) {
        size_t left_bytes = (size_t)(cursor_ptr - word_start_ptr);
        if (left_bytes > 0 && left_bytes < 128) {
            char left_word[128];
            char after_word[NIDO_SHADOW_MAX];
            memcpy(left_word, word_start_ptr, left_bytes);
            left_word[left_bytes] = '\0';
            if (try_adopt_candidate_word(st, left_word, left_chars, keyval, sur_str, after_word, sizeof(after_word))) {
                int bs = 0;
                const char *ins = "";
                compute_utf8_lcp_diff(left_word, after_word, &bs, &ins);
                if (bs > 0 && (guint)bs <= cursor_pos) {
                    core_clear_post_commit(st);
                    core_set_shadow(st, after_word);
                    *out_del_offset = -bs;
                    *out_del_len = (guint)bs;
                    *out_commit_text = g_strdup(ins ? ins : "");
                    return true;
                }
            }
        }
    }

    /* Priority 2: If mid-word modifier needs both sides (e.g. `h|oa` + `f` -> `hòa`),
     * replace the full surrounding syllable atomically. */
    guint total_word_cp = left_chars + right_chars;
    size_t word_bytes = (size_t)(word_end_ptr - word_start_ptr);
    if (right_chars > 0 && total_word_cp >= 1 && total_word_cp <= 15 &&
        word_bytes > 0 && word_bytes < 128 &&
        cursor_pos >= left_chars && (cursor_pos - left_chars + total_word_cp) <= (guint)total_chars) {
        char full_word[128];
        char after_word[NIDO_SHADOW_MAX];
        memcpy(full_word, word_start_ptr, word_bytes);
        full_word[word_bytes] = '\0';
        if (try_adopt_candidate_word(st, full_word, total_word_cp, keyval, sur_str, after_word, sizeof(after_word))) {
            core_clear_post_commit(st);
            core_set_shadow(st, after_word);
            *out_del_offset = -(gint)left_chars;
            *out_del_len = total_word_cp;
            *out_commit_text = g_strdup(after_word);
            return true;
        }
    }

    return false;
}

/* ============================================================================
 * Key Classification & Core Zero-Underline State Machine
 * ============================================================================ */

static bool purpose_requires_passthrough(guint purpose) {
    switch (purpose) {
        case IBUS_INPUT_PURPOSE_PASSWORD:
        case IBUS_INPUT_PURPOSE_PIN:
        case IBUS_INPUT_PURPOSE_DIGITS:
        case IBUS_INPUT_PURPOSE_NUMBER:
        case IBUS_INPUT_PURPOSE_PHONE:
            return true;
        default:
            return false;
    }
}

static bool keyval_is_modifier_only(guint keyval) {
    if (keyval >= 0xFFE1u && keyval <= 0xFFEEu) {
        return true;
    }
    return keyval == IBUS_KEY_ISO_Level3_Shift ||
           keyval == IBUS_KEY_ISO_Level5_Shift ||
           keyval == IBUS_KEY_Num_Lock ||
           keyval == IBUS_KEY_Scroll_Lock;
}

static bool keyval_is_boundary_commit_key(guint keyval) {
    return (keyval == IBUS_KEY_Return || keyval == IBUS_KEY_KP_Enter ||
            keyval == IBUS_KEY_Linefeed || keyval == '\r' || keyval == '\n' ||
            keyval == IBUS_KEY_Tab || keyval == IBUS_KEY_ISO_Left_Tab ||
            keyval == IBUS_KEY_KP_Tab || keyval == '\t');
}

static bool keyval_is_ime_switch_key(guint keyval) {
    return (keyval >= 0xFF21u && keyval <= 0xFF3Fu);
}

static bool keyval_is_dead_key(guint keyval) {
    return (keyval >= 0xFE50u && keyval <= 0xFE6Fu);
}

static bool keyval_is_navigation_reset_key(guint keyval) {
    if ((keyval >= IBUS_KEY_Home && keyval <= IBUS_KEY_Insert) ||
        (keyval >= IBUS_KEY_KP_Home && keyval <= IBUS_KEY_KP_Delete)) {
        return true;
    }
    switch (keyval) {
        case IBUS_KEY_Delete:
        case IBUS_KEY_Escape:
        case 0x1bu:
            return true;
        default:
            return (keyval >= IBUS_KEY_F1 && keyval <= IBUS_KEY_F35);
    }
}

static void core_commit_active_diff(
    NidoCoreState *st,
    const NidoSink *sink,
    void *sink_ctx
) {
    if (!g_vl.is_composing(st->session)) {
        core_clear_shadow(st);
        return;
    }
    int32_t act = g_vl.commit_word(st->session);
    const char *final_txt = g_vl.get_last_text(st->session);
    if (act == VIELOTUS_ACTION_COMMIT && final_txt && st->shadow[0] != '\0') {
        char prev_shadow[NIDO_SHADOW_MAX];
        g_strlcpy(prev_shadow, st->shadow, sizeof(prev_shadow));
        int bs = 0;
        const char *ins = "";
        compute_utf8_lcp_diff(prev_shadow, final_txt, &bs, &ins);
        core_clear_shadow(st);
        if (bs > 0 || (ins && *ins)) {
            sink->delete_and_commit(sink_ctx, bs, ins, prev_shadow);
        }
    } else {
        core_clear_shadow(st);
    }
}

/*
 * Process one key-press through the zero-underline state machine.
 * Returns TRUE if the key was consumed (output already sent to `sink`),
 * or FALSE if the caller should pass the physical key straight through.
 */
static bool core_process_key_press(
    NidoCoreState *st,
    guint keyval,
    guint state,
    const NidoSink *sink,
    void *sink_ctx,
    bool force_commit_passthrough
) {
    if (!st->session) {
        return false;
    }

    /* Per-app passthrough rule from typing-modes.yml */
    if (st->active_presentation_mode == VL_PRESENTATION_PASSTHROUGH) {
        core_reset(st);
        return false;
    }

    if (keyval_is_modifier_only(keyval)) {
        return false;
    }

    /* Shortcuts (Ctrl/Alt/Super/Meta/Hyper): never intercept */
    const guint shortcut_mask = IBUS_CONTROL_MASK | IBUS_MOD1_MASK | IBUS_MOD4_MASK |
                                IBUS_SUPER_MASK | IBUS_META_MASK | IBUS_HYPER_MASK;
    if (state & shortcut_mask) {
        core_commit_active_diff(st, sink, sink_ctx);
        core_clear_post_commit(st);
        return false;
    }

    if (purpose_requires_passthrough(st->purpose)) {
        core_reset(st);
        return false;
    }

    /* Navigation / escape keys clear active word composition */
    if (keyval_is_navigation_reset_key(keyval)) {
        core_reset(st);
        if (g_vl.append_context) {
            g_vl.append_context(st->session, "");
        }
        return false;
    }

    /* JIS / Korean / Chinese hardware IME switch keys commit cleanly and pass through */
    if (keyval_is_ime_switch_key(keyval)) {
        core_clear_post_commit(st);
        core_commit_active_diff(st, sink, sink_ctx);
        st->latin_raw_word[0] = '\0';
        st->latin_last_committed[0] = '\0';
        if (g_vl.append_context) {
            g_vl.append_context(st->session, "");
        }
        return false;
    }

    /* Return / Tab commit active syllable (only modifying screen if Smart Bilingual/Macro rewrote it) */
    if (keyval_is_boundary_commit_key(keyval)) {
        core_clear_post_commit(st);
        if (keyval == IBUS_KEY_Return || keyval == IBUS_KEY_KP_Enter ||
            keyval == IBUS_KEY_Linefeed || keyval == '\r' || keyval == '\n') {
            vl_dev_code_on_newline(&st->dev_code);
        }
        core_commit_active_diff(st, sink, sink_ctx);
        st->latin_raw_word[0] = '\0';
        st->latin_last_committed[0] = '\0';
        if (g_vl.append_context) {
            g_vl.append_context(st->session, "");
        }
        return false;
    }

    /* Non-Vietnamese Global Keyboard path (EN Auto-Fix, ES/PT/FR/DE/IT Auto-Accent,
     * ID Clean Mode) + 1-key BackSpace Undo routed through NidoOS zero-underline pipeline. */
    if (st->cfg.typing_lang != VIELOTUS_LANG_VIETNAMESE) {
        core_clear_shadow(st);
        core_clear_post_commit(st);
        if (keyval == IBUS_KEY_BackSpace) {
            if (g_vl.has_latin_pending_undo && g_vl.has_latin_pending_undo(st->session)) {
                int32_t act = g_vl.feed_backspace(st->session);
                int32_t bs = g_vl.get_last_backspaces(st->session);
                const char *replacement = g_vl.get_last_text(st->session);
                char prev_latin[128];
                g_strlcpy(prev_latin, st->latin_last_committed, sizeof(prev_latin));
                st->latin_last_committed[0] = '\0';
                st->latin_raw_word[0] = '\0';
                if (act == VIELOTUS_ACTION_REPLACE && bs > 0 && replacement && replacement[0] != '\0') {
                    const char *match_shadow = (utf8_codepoint_len(prev_latin) >= (size_t)bs) ? prev_latin : "";
                    sink->delete_and_commit(sink_ctx, (int)bs, replacement, match_shadow);
                    return true;
                }
                return false;
            }
            g_vl.feed_backspace(st->session);
            st->latin_last_committed[0] = '\0';
            size_t rlen = strlen(st->latin_raw_word);
            if (rlen > 0) {
                st->latin_raw_word[rlen - 1] = '\0';
            }
            return false;
        }

        guint norm_kv = (guint)vl_normalize_numpad_keysym((uint32_t)keyval);
        st->latin_last_committed[0] = '\0';
        if (norm_kv >= 32 && norm_kv < 127) {
            char prev_raw[128];
            g_strlcpy(prev_raw, st->latin_raw_word, sizeof(prev_raw));
            if (prev_raw[0] == '\0' && g_vl.get_raw_text) {
                const char *rt = g_vl.get_raw_text(st->session);
                if (rt && rt[0] != '\0') {
                    g_strlcpy(prev_raw, rt, sizeof(prev_raw));
                }
            }
            int32_t capi_bs = 0;
            const char *capi_txt = NULL;
            int32_t act = vl_feed_char(st->session, (uint32_t)norm_kv, &capi_bs, &capi_txt);
            if (act == VIELOTUS_ACTION_COMMIT && capi_bs > 0 && capi_txt && capi_txt[0] != '\0') {
                char out_buf[256];
                snprintf(out_buf, sizeof(out_buf), "%s%c", capi_txt, (char)norm_kv);
                g_strlcpy(st->latin_last_committed, out_buf, sizeof(st->latin_last_committed));
                st->latin_raw_word[0] = '\0';
                const char *match_shadow = (utf8_codepoint_len(prev_raw) >= (size_t)capi_bs) ? prev_raw : "";
                sink->delete_and_commit(sink_ctx, (int)capi_bs, out_buf, match_shadow);
                return true;
            }
            if (norm_kv > 32 && (isalnum((unsigned char)norm_kv) || norm_kv == '\'' || norm_kv == '-')) {
                size_t rlen = strlen(st->latin_raw_word);
                if (rlen + 1 < sizeof(st->latin_raw_word)) {
                    st->latin_raw_word[rlen] = (char)norm_kv;
                    st->latin_raw_word[rlen + 1] = '\0';
                }
            } else {
                st->latin_raw_word[0] = '\0';
            }
            if (force_commit_passthrough) {
                char single[2] = { (char)norm_kv, '\0' };
                sink->commit_text(sink_ctx, single);
                return true;
            }
            return false;
        }
        st->latin_raw_word[0] = '\0';
        return false;
    }

    /* Developer Mode inline (`...`) & fenced (```...```) code bypass FSM */
    if (st->cfg.developer_mode) {
        if (keyval == '`') {
            core_clear_post_commit(st);
            if (g_vl.is_composing(st->session)) {
                core_commit_active_diff(st, sink, sink_ctx);
            }
            vl_dev_code_on_backtick(&st->dev_code);
            g_vl.feed_char(st->session, '`');
            return false;
        }
        if (vl_dev_code_is_bypassing(&st->dev_code)) {
            vl_dev_code_on_non_backtick(&st->dev_code);
            return false;
        }
    }

    /* BackSpace during active word composition OR post-commit rehydration (Space -> BS -> BS) */
    if (keyval == IBUS_KEY_BackSpace) {
        bool was_composing = g_vl.is_composing(st->session);
        int32_t act = g_vl.feed_backspace(st->session);
        const char *new_comp = g_vl.get_composing_text(st->session);

        if (act == VIELOTUS_ACTION_PASSTHROUGH) {
            core_clear_shadow(st);
            if (!was_composing && st->post_commit_state == 1) {
                st->post_commit_state = 2;
            } else {
                core_clear_post_commit(st);
            }
            return false;
        }
        if (act == VIELOTUS_ACTION_RESET) {
            core_clear_shadow(st);
            core_clear_post_commit(st);
            return false;
        }

        char prev_shadow[NIDO_SHADOW_MAX];
        if (st->shadow[0] != '\0') {
            g_strlcpy(prev_shadow, st->shadow, sizeof(prev_shadow));
        } else if (!was_composing && st->last_committed[0] != '\0') {
            g_strlcpy(prev_shadow, st->last_committed, sizeof(prev_shadow));
        } else {
            prev_shadow[0] = '\0';
        }
        core_clear_post_commit(st);

        int bs = 0;
        const char *ins = "";
        if (prev_shadow[0] != '\0') {
            compute_utf8_lcp_diff(prev_shadow, new_comp ? new_comp : "", &bs, &ins);
        } else {
            bs = g_vl.get_last_backspaces(st->session);
            ins = g_vl.get_last_text(st->session);
            if (!ins) {
                ins = "";
            }
        }
        core_set_shadow(st, new_comp);

        /* Fast path: deleting exactly 1 character with empty replacement -> let native BackSpace run */
        if (bs == 1 && (!ins || *ins == '\0') && !force_commit_passthrough) {
            return false;
        }
        if (bs == 0 && (!ins || *ins == '\0')) {
            return true;
        }
        sink->delete_and_commit(sink_ctx, bs, ins, prev_shadow);
        return true;
    }

    /* Numpad digit/operator normalization (VNI Numpad digits emit literal '0'..'9') */
    bool is_numpad_digit = vl_is_numpad_digit_keysym((uint32_t)keyval);
    guint norm_kv = (guint)vl_normalize_numpad_keysym((uint32_t)keyval);

    /* Non-ASCII XKB `vn` / VM-forwarded Unicode keysyms & combining marks (NFD -> NFC) */
    if (norm_kv >= 128 && !is_numpad_digit) {
        uint32_t uni_cp = (uint32_t)ibus_keyval_to_unicode(norm_kv);
        char mapped_seq[16];
        if (vl_keysym_to_raw_seq(norm_kv, uni_cp, st->method == VIELOTUS_INPUT_VNI, mapped_seq, sizeof(mapped_seq))) {
            core_clear_post_commit(st);
            guint clean_state = state & ~(IBUS_SHIFT_MASK | IBUS_LOCK_MASK);
            for (size_t i = 0; mapped_seq[i] != '\0'; i++) {
                guint sub_kv = (guint)(unsigned char)mapped_seq[i];
                bool sub_consumed = core_process_key_press(st, sub_kv, clean_state, sink, sink_ctx, true);
                if (!sub_consumed) {
                    char single[2] = { mapped_seq[i], '\0' };
                    sink->commit_text(sink_ctx, single);
                }
            }
            return true;
        }
    }

    /* Translate normalized keyval to Unicode scalar */
    gunichar ch = (norm_kv >= 0x20 && norm_kv < 0x7F)
        ? (gunichar)norm_kv
        : ibus_keyval_to_unicode(norm_kv);
    if (ch == 0 || ch < 0x20 || ch == 0x7F) {
        if (keyval_is_dead_key(keyval)) {
            core_clear_post_commit(st);
            core_commit_active_diff(st, sink, sink_ctx);
            return false;
        }
        core_reset(st);
        return false;
    }

    /* Any non-BackSpace printable key disarms post-commit BackSpace rehydration */
    core_clear_post_commit(st);
    if (st->cfg.developer_mode) {
        vl_dev_code_on_non_backtick(&st->dev_code);
    }

    char typed_utf8[8];
    gint typed_len = g_unichar_to_utf8(ch, typed_utf8);
    typed_utf8[typed_len] = '\0';

    /* VNI Numpad digit: always commit current word and emit literal digit (never tone/vowel mark) */
    if (st->method == VIELOTUS_INPUT_VNI && is_numpad_digit) {
        if (g_vl.is_composing(st->session)) {
            int32_t c_act = g_vl.commit_word(st->session);
            const char *final_txt = g_vl.get_last_text(st->session);
            char prev_shadow[NIDO_SHADOW_MAX];
            g_strlcpy(prev_shadow, st->shadow, sizeof(prev_shadow));
            int bs = 0;
            const char *ins = "";
            if (c_act == VIELOTUS_ACTION_COMMIT && final_txt && prev_shadow[0] != '\0') {
                compute_utf8_lcp_diff(prev_shadow, final_txt, &bs, &ins);
            }
            core_clear_shadow(st);
            if (bs > 0 || (ins && *ins)) {
                gchar *combined = g_strconcat(ins ? ins : "", typed_utf8, NULL);
                if (bs > 0) {
                    sink->delete_and_commit(sink_ctx, bs, combined, prev_shadow);
                } else {
                    sink->commit_text(sink_ctx, combined);
                }
                g_free(combined);
                return true;
            }
        } else {
            core_clear_shadow(st);
        }
        if (force_commit_passthrough) {
            sink->commit_text(sink_ctx, typed_utf8);
            return true;
        }
        return false;
    }

    /* Prevent runaway composition buffers (>48 bytes) */
    if (g_vl.is_composing(st->session)) {
        const char *raw_check = g_vl.get_raw_text ? g_vl.get_raw_text(st->session) : NULL;
        const char *comp_check = g_vl.get_composing_text(st->session);
        if ((raw_check && strlen(raw_check) >= 48) ||
            (comp_check && strlen(comp_check) >= 48)) {
            core_commit_active_diff(st, sink, sink_ctx);
        }
    }

    /* Telex post-coda invalid tone replacement (e.g. `t/c/p/h` + `f/r/x` then `s/j`) */
    if (st->method == VIELOTUS_INPUT_TELEX && g_vl.is_composing(st->session) &&
        g_vl.get_raw_text && ch < 0x80) {
        char lower_key = vl_ascii_tolower((char)ch);
        uint8_t key_tone = vl_telex_tone_for_key(lower_key);
        const char *raw_before = g_vl.get_raw_text(st->session);
        const char *comp_before = g_vl.get_composing_text(st->session);
        if ((key_tone == 2 || key_tone == 5) && raw_before && comp_before && vl_has_non_ascii(comp_before)) {
            size_t rlen = strlen(raw_before);
            size_t clen = strlen(comp_before);
            uint8_t active_tone = vl_active_tone_of_utf8(comp_before);
            if (active_tone == 0 && rlen >= 3 && clen >= 3 && rlen < 512) {
                char last_r = vl_ascii_tolower(raw_before[rlen - 1]);
                char prev_c = vl_ascii_tolower(comp_before[clen - 2]);
                if ((last_r == 'f' || last_r == 'r' || last_r == 'x') &&
                    vl_ascii_tolower(comp_before[clen - 1]) == last_r &&
                    (prev_c == 't' || prev_c == 'c' || prev_c == 'p' || prev_c == 'h')) {
                    char prev_shadow[NIDO_SHADOW_MAX];
                    g_strlcpy(prev_shadow, st->shadow, sizeof(prev_shadow));
                    char fixed_raw[512];
                    memcpy(fixed_raw, raw_before, rlen);
                    fixed_raw[rlen - 1] = (char)ch;
                    fixed_raw[rlen] = '\0';
                    core_replay_raw_keys(st, fixed_raw);
                    const char *new_comp = g_vl.get_composing_text(st->session);
                    int bs = 0;
                    const char *ins = "";
                    compute_utf8_lcp_diff(prev_shadow, new_comp ? new_comp : "", &bs, &ins);
                    core_set_shadow(st, new_comp);
                    if (bs > 0) {
                        sink->delete_and_commit(sink_ctx, bs, ins, prev_shadow);
                    } else if (ins && *ins) {
                        sink->commit_text(sink_ctx, ins);
                    }
                    return true;
                }
            }
        }
    }

    int32_t capi_bs = 0;
    const char *capi_txt = NULL;
    int32_t act = vl_feed_char(st->session, (uint32_t)ch, &capi_bs, &capi_txt);

    /* Telex vowel-tone swap edge case (e.g. `u` + tone + `oo`, `i/y` + tone + `ee`) */
    if (st->method == VIELOTUS_INPUT_TELEX && g_vl.is_composing(st->session) &&
        g_vl.get_raw_text && ch < 0x80) {
        char lower_key = vl_ascii_tolower((char)ch);
        if (lower_key == 'a' || lower_key == 'e' || lower_key == 'o') {
            const char *raw_after = g_vl.get_raw_text(st->session);
            const char *comp_after = g_vl.get_composing_text(st->session);
            if (raw_after && comp_after) {
                size_t rlen = strlen(raw_after);
                size_t clen = strlen(comp_after);
                if (rlen >= 3 && rlen < 512 && clen >= 2 &&
                    vl_ascii_tolower(raw_after[rlen - 1]) == lower_key &&
                    vl_ascii_tolower(raw_after[rlen - 3]) == lower_key &&
                    vl_ascii_tolower(comp_after[clen - 1]) == lower_key) {
                    uint8_t mid_tone = vl_telex_tone_for_key(vl_ascii_tolower(raw_after[rlen - 2]));
                    bool allow_swap = (mid_tone == 5) ||
                        (mid_tone > 0 && lower_key == 'e' && rlen >= 4 &&
                         (vl_ascii_tolower(raw_after[rlen - 4]) == 'i' || vl_ascii_tolower(raw_after[rlen - 4]) == 'y') &&
                         vl_ascii_tolower(raw_after[0]) != 'p') ||
                        (mid_tone > 0 && lower_key == 'o' && rlen >= 4 &&
                         vl_ascii_tolower(raw_after[rlen - 4]) == 'u');
                    if (allow_swap && vl_active_tone_of_utf8(comp_after) == mid_tone) {
                        char swapped_raw[512];
                        memcpy(swapped_raw, raw_after, rlen + 1);
                        char tmp = swapped_raw[rlen - 2];
                        swapped_raw[rlen - 2] = swapped_raw[rlen - 1];
                        swapped_raw[rlen - 1] = tmp;
                        core_replay_raw_keys(st, swapped_raw);
                        act = VIELOTUS_ACTION_REPLACE;
                    }
                }
            }
        }
    }

    if (act == VIELOTUS_ACTION_PASSTHROUGH || act == VIELOTUS_ACTION_RESET) {
        core_clear_shadow(st);
        return false;
    }

    if (act == VIELOTUS_ACTION_CONSUMED) {
        const char *new_comp = g_vl.get_composing_text(st->session);
        if (new_comp) {
            char prev_shadow[NIDO_SHADOW_MAX];
            g_strlcpy(prev_shadow, st->shadow, sizeof(prev_shadow));
            int bs = 0;
            const char *ins = "";
            if (prev_shadow[0] != '\0') {
                compute_utf8_lcp_diff(prev_shadow, new_comp, &bs, &ins);
            } else {
                bs = capi_bs > 0 ? capi_bs : 0;
                ins = capi_txt ? capi_txt : new_comp;
            }
            core_set_shadow(st, new_comp);
            if (bs > 0) {
                sink->delete_and_commit(sink_ctx, bs, ins, prev_shadow);
            } else if (ins && *ins) {
                sink->commit_text(sink_ctx, ins);
            }
        }
        return true;
    }

    if (act == VIELOTUS_ACTION_REPLACE) {
        const char *new_comp = g_vl.get_composing_text(st->session);
        char prev_shadow[NIDO_SHADOW_MAX];
        g_strlcpy(prev_shadow, st->shadow, sizeof(prev_shadow));
        int bs = 0;
        const char *ins = "";

        if (prev_shadow[0] != '\0' && new_comp != NULL) {
            compute_utf8_lcp_diff(prev_shadow, new_comp, &bs, &ins);
        } else {
            bs = capi_bs > 0 ? capi_bs : 0;
            ins = capi_txt ? capi_txt : "";
        }
        core_set_shadow(st, new_comp);

        /* Fast zero-IPC path: single unchanged ASCII character appended with 0 backspaces */
        if (bs == 0 && ins && strcmp(ins, typed_utf8) == 0 && !force_commit_passthrough) {
            return false;
        }
        if (bs == 0) {
            if (ins && *ins) {
                sink->commit_text(sink_ctx, ins);
            }
            return true;
        }
        sink->delete_and_commit(sink_ctx, bs, ins, prev_shadow);
        return true;
    }

    if (act == VIELOTUS_ACTION_COMMIT) {
        const char *final_txt = capi_txt ? capi_txt : g_vl.get_last_text(st->session);
        bool is_override = g_vl.get_last_is_override ? g_vl.get_last_is_override(st->session) : false;
        char prev_shadow[NIDO_SHADOW_MAX];
        g_strlcpy(prev_shadow, st->shadow, sizeof(prev_shadow));
        int bs = 0;
        const char *ins = "";

        if (final_txt && prev_shadow[0] != '\0') {
            compute_utf8_lcp_diff(prev_shadow, final_txt, &bs, &ins);
        }
        core_clear_shadow(st);

        if (ch == ' ' && !is_override && final_txt && *final_txt) {
            core_arm_post_commit(st, final_txt);
        }

        /* 99% common case: screen already holds the exact finalized word -> pass separator natively! */
        if (bs == 0 && (!ins || *ins == '\0')) {
            return false;
        }

        /* Smart Bilingual restore or Macro expansion: emit diff + separator atomically in one commit */
        gchar *combined = g_strconcat(ins ? ins : "", typed_utf8, NULL);
        if (bs > 0) {
            sink->delete_and_commit(sink_ctx, bs, combined, prev_shadow);
        } else {
            sink->commit_text(sink_ctx, combined);
        }
        g_free(combined);
        return true;
    }

    return false;
}

/* ============================================================================
 * IBus Engine Subclass (NidoVielotusEngine) — ZERO Preedit Calls
 * ============================================================================ */

typedef struct {
    guint keyval;
    guint keycode;
    guint state;
} QueuedKey;

typedef struct {
    QueuedKey items[NIDO_KEY_QUEUE_CAP];
    size_t head;
    size_t tail;
    size_t len;
} NidoKeyQueue;

static bool nido_queue_push(NidoKeyQueue *q, guint keyval, guint keycode, guint state) {
    if (q->len >= NIDO_KEY_QUEUE_CAP) {
        return false;
    }
    q->items[q->tail].keyval = keyval;
    q->items[q->tail].keycode = keycode;
    q->items[q->tail].state = state;
    q->tail = (q->tail + 1) % NIDO_KEY_QUEUE_CAP;
    q->len++;
    return true;
}

static bool nido_queue_push_front(NidoKeyQueue *q, QueuedKey item) {
    if (q->len >= NIDO_KEY_QUEUE_CAP) {
        return false;
    }
    q->head = (q->head + NIDO_KEY_QUEUE_CAP - 1) % NIDO_KEY_QUEUE_CAP;
    q->items[q->head] = item;
    q->len++;
    return true;
}

static bool nido_queue_pop(NidoKeyQueue *q, QueuedKey *out) {
    if (q->len == 0) {
        return false;
    }
    *out = q->items[q->head];
    q->head = (q->head + 1) % NIDO_KEY_QUEUE_CAP;
    q->len--;
    return true;
}

static void nido_queue_clear(NidoKeyQueue *q) {
    q->head = 0;
    q->tail = 0;
    q->len = 0;
}

/*
 * Single-commit coalescing batch drainer (prevents Wayland zwp_text_input_v3
 * defer_done multi-commit overwrites and out-of-order Enter/Tab forwarding).
 */
typedef struct {
    GString *commit_out;
    bool has_reschedule_bs;
    int reschedule_bs;
    gchar *reschedule_text;
    bool has_forward_key;
    QueuedKey forward_key;
    bool need_post_commit_tick;
} NidoDrainResult;

static void drain_result_init(NidoDrainResult *r, const char *initial_commit) {
    memset(r, 0, sizeof(*r));
    r->commit_out = g_string_new(initial_commit ? initial_commit : "");
}

static void drain_result_clear(NidoDrainResult *r) {
    if (r->commit_out) {
        g_string_free(r->commit_out, TRUE);
        r->commit_out = NULL;
    }
    g_free(r->reschedule_text);
    r->reschedule_text = NULL;
}

static void drain_batch_sink_commit(void *ctx, const char *utf8) {
    NidoDrainResult *r = (NidoDrainResult *)ctx;
    if (utf8 && *utf8) {
        g_string_append(r->commit_out, utf8);
    }
}

static void drain_batch_sink_delete_and_commit(void *ctx, int bs, const char *utf8, const char *prev_shadow) {
    (void)prev_shadow;
    NidoDrainResult *r = (NidoDrainResult *)ctx;
    const char *ins = utf8 ? utf8 : "";
    if (bs <= 0) {
        if (*ins) {
            g_string_append(r->commit_out, ins);
        }
        return;
    }
    int batch_cp = (int)utf8_codepoint_len(r->commit_out->str);
    if (bs <= batch_cp) {
        gstring_pop_utf8_chars(r->commit_out, bs);
        if (*ins) {
            g_string_append(r->commit_out, ins);
        }
        return;
    }
    /* Remaining backspaces exceed our uncommitted RAM buffer: drop the uncommitted
     * suffix instead of sending+deleting it, and emit only the net screen backspaces. */
    g_string_truncate(r->commit_out, 0);
    r->has_reschedule_bs = true;
    r->reschedule_bs = bs - batch_cp;
    g_free(r->reschedule_text);
    r->reschedule_text = g_strdup(ins);
}

static void nido_drain_batch_step(
    NidoCoreState *core,
    NidoKeyQueue *queue,
    const char *initial_commit,
    NidoDrainResult *out
) {
    drain_result_init(out, initial_commit);
    const NidoSink drain_sink = {
        .commit_text = drain_batch_sink_commit,
        .delete_and_commit = drain_batch_sink_delete_and_commit,
    };
    const guint shortcut_mask = IBUS_CONTROL_MASK | IBUS_MOD1_MASK | IBUS_MOD4_MASK |
                                IBUS_SUPER_MASK | IBUS_META_MASK | IBUS_HYPER_MASK;

    QueuedKey qk;
    while (!out->has_reschedule_bs && nido_queue_pop(queue, &qk)) {
        bool consumed = core_process_key_press(core, qk.keyval, qk.state, &drain_sink, out, true);
        if (out->has_reschedule_bs) {
            if (!consumed) {
                nido_queue_push_front(queue, qk);
            }
            break;
        }
        if (consumed) {
            continue;
        }

        guint norm_kv = (guint)vl_normalize_numpad_keysym((uint32_t)qk.keyval);
        gunichar ch = (norm_kv >= 0x20 && norm_kv < 0x7F)
            ? (gunichar)norm_kv
            : ibus_keyval_to_unicode(norm_kv);
        bool is_printable = !(qk.state & shortcut_mask) && ch >= 0x20 && ch != 0x7F &&
                            qk.keyval != IBUS_KEY_BackSpace &&
                            !keyval_is_boundary_commit_key(qk.keyval) &&
                            !keyval_is_navigation_reset_key(qk.keyval);
        if (is_printable) {
            char u8[8];
            gint n = g_unichar_to_utf8(ch, u8);
            u8[n] = '\0';
            g_string_append(out->commit_out, u8);
            continue;
        }

        if (qk.keyval == IBUS_KEY_BackSpace && out->commit_out->len > 0) {
            gstring_pop_utf8_chars(out->commit_out, 1);
            continue;
        }

        if (out->commit_out->len > 0) {
            /* Commit accumulated text first; forward this control/boundary key on
             * the next tick so Mutter's zwp_text_input_v3 .done() lands first. */
            nido_queue_push_front(queue, qk);
            out->need_post_commit_tick = true;
            break;
        }

        out->has_forward_key = true;
        out->forward_key = qk;
        if (queue->len > 0) {
            out->need_post_commit_tick = true;
        }
        break;
    }
}

typedef struct _NidoVielotusEngine NidoVielotusEngine;
typedef struct _NidoVielotusEngineClass NidoVielotusEngineClass;

struct _NidoVielotusEngine {
    IBusEngine parent;

    NidoCoreState core;
    gchar *config_dir;
    time_t config_mtime;
    long config_mtime_nsec;
    ino_t config_ino;
    GFileMonitor *config_dir_monitor;
    gulong config_dir_monitor_sig;
    time_t macros_mtime;
    bool macros_had_file;
    bool engine_enabled;
    gint64 last_cfg_poll_us;
    VlPresentationRules presentation_rules;

    IBusPropList *prop_list;
    IBusProperty *prop_input_mode;
    IBusProperty *prop_telex;
    IBusProperty *prop_vni;
    IBusProperty *prop_latin_auto;
    IBusProperty *prop_grammar;
    IBusProperty *prop_bilingual;
    IBusProperty *prop_modern;
    IBusProperty *prop_quick;
    IBusProperty *prop_ext_w;
    IBusProperty *prop_relaxed;
    IBusProperty *prop_macro;
    IBusProperty *prop_dev;
    bool prop_is_en;
    int prop_typing_lang;
    vielotus_input_method_t prop_method;
    uint32_t prop_enabled_mask;
    bool prop_latin_auto_val;

    /* Ordered async commit queue (prevents BS/commit race & Wayland text-input-v3 overwrite) */
    gchar *pending_commit;
    guint pending_timer_id;
    int pending_bs_count;
    guint pending_bs_after_delay_ms;
    int expected_uinput_bs_press;
    int expected_uinput_bs_release;
    int pending_uinput_total_bs;
    guint expected_uinput_fwd_keyval;
    gint64 expected_uinput_fwd_until_us;
    gint64 last_commit_text_us;
    gint64 synthetic_bs_guard_until_us;
    NidoKeyQueue queue;

    NidoSurCache sur_cache;
    NidoSurGuard sur_guard;
    NidoTier1Probe tier1_probe;
    char lab_client_id[64];
};

struct _NidoVielotusEngineClass {
    IBusEngineClass parent;
};

#define NIDO_TYPE_VIELOTUS_ENGINE (nido_vielotus_engine_get_type())
#define NIDO_VIELOTUS_ENGINE(obj) (G_TYPE_CHECK_INSTANCE_CAST((obj), NIDO_TYPE_VIELOTUS_ENGINE, NidoVielotusEngine))

G_DEFINE_TYPE(NidoVielotusEngine, nido_vielotus_engine, IBUS_TYPE_ENGINE)

static gboolean on_pending_commit_timeout(gpointer user_data);
static gboolean on_pending_bs_timeout(gpointer user_data);
static void build_properties(NidoVielotusEngine *self);

static void nido_engine_lab_ctx(NidoVielotusEngine *self, char *buf, size_t cap) {
    IBusEngine *engine = IBUS_ENGINE(self);
    guint caps = engine ? engine->client_capabilities : 0;
    const char *mode = "z-fwd";
    if ((caps & IBUS_CAP_SURROUNDING_TEXT) &&
        self->core.purpose != IBUS_INPUT_PURPOSE_TERMINAL &&
        !self->tier1_probe.failed &&
        !self->sur_guard.transient_sink &&
        self->core.cfg.bs_backend == NIDO_BS_AUTO) {
        mode = "z-t1";
    } else if (self->core.cfg.bs_backend != NIDO_BS_FORWARD && g_uinput.initialized) {
        mode = "z-uinput";
    }
    if (self->lab_client_id[0] != '\0') {
        snprintf(buf, cap, "%.48s/%s", self->lab_client_id, mode);
    } else {
        snprintf(buf, cap, "cap=0x%02x/%s", caps, mode);
    }
}

static bool nido_engine_lab_enabled(NidoVielotusEngine *self, char *ctx_buf, size_t ctx_cap) {
    if (!self || nido_purpose_is_sensitive(self->core.purpose)) {
        return false;
    }
    if (!nido_lab_maybe_active(&g_lab_spool)) {
        return false;
    }
    nido_engine_lab_ctx(self, ctx_buf, ctx_cap);
    return nido_lab_check_active_and_target(&g_lab_spool, false, ctx_buf);
}

static void nido_emit_commit_text(NidoVielotusEngine *self, const char *utf8) {
    if (!utf8 || !*utf8) {
        return;
    }
    ibus_engine_commit_text(IBUS_ENGINE(self), ibus_text_new_from_string(utf8));
    gint64 now_us = g_get_monotonic_time();
    self->last_commit_text_us = now_us;
    self->sur_guard.expect_updates = true;
    self->sur_guard.last_key_time_us = now_us;
    nido_trace(&self->core.cfg, "COMMIT text=\"%s\" shadow=\"%s\"", utf8, self->core.shadow);
    {
        char lab_ctx[64];
        if (nido_engine_lab_enabled(self, lab_ctx, sizeof(lab_ctx))) {
            char esc_txt[256];
            char esc_sha[256];
            nido_lab_escape_str(utf8, esc_txt, sizeof(esc_txt));
            nido_lab_escape_str(self->core.shadow, esc_sha, sizeof(esc_sha));
            nido_lab_write_event_ex(
                &g_lab_spool, false, lab_ctx, "COMMIT", 0,
                "text=\"%s\" shadow=\"%s\"", esc_txt, esc_sha
            );
        }
    }
}

static void flush_pending_now(NidoVielotusEngine *self, bool commit_text_if_any) {
    if (self->pending_timer_id != 0) {
        g_source_remove(self->pending_timer_id);
        self->pending_timer_id = 0;
    }
    bool bs_not_sent_yet = (self->pending_bs_count > 0);
    self->pending_bs_count = 0;
    self->pending_bs_after_delay_ms = 0;
    self->expected_uinput_bs_press = 0;
    self->expected_uinput_bs_release = 0;
    self->pending_uinput_total_bs = 0;
    self->expected_uinput_fwd_keyval = 0;
    self->expected_uinput_fwd_until_us = 0;
    if (self->pending_commit) {
        if (commit_text_if_any && !bs_not_sent_yet && *self->pending_commit) {
            nido_emit_commit_text(self, self->pending_commit);
        }
        g_free(self->pending_commit);
        self->pending_commit = NULL;
    }
}

static void engine_sink_commit(void *ctx, const char *utf8) {
    NidoVielotusEngine *self = (NidoVielotusEngine *)ctx;
    if (!utf8 || !*utf8) {
        return;
    }
    /* If a delayed BS->commit burst is already in flight (e.g. multi-char XKB
     * expansion), coalesce into pending_commit to preserve order and avoid
     * Wayland zwp_text_input_v3 commit_string overwrites. */
    if (self->pending_commit != NULL) {
        gchar *merged = g_strconcat(self->pending_commit, utf8, NULL);
        g_free(self->pending_commit);
        self->pending_commit = merged;
        return;
    }
    nido_emit_commit_text(self, utf8);
}

static void schedule_delayed_commit(NidoVielotusEngine *self, const char *utf8, guint delay_ms) {
    g_free(self->pending_commit);
    self->pending_commit = g_strdup(utf8 ? utf8 : "");
    if (self->pending_timer_id != 0) {
        g_source_remove(self->pending_timer_id);
    }
    self->pending_timer_id = g_timeout_add(delay_ms, on_pending_commit_timeout, self);
}

static void emit_forwarded_key(NidoVielotusEngine *self, QueuedKey qk) {
    IBusEngine *engine = IBUS_ENGINE(self);
    const guint non_shift_mods = IBUS_CONTROL_MASK | IBUS_MOD1_MASK | IBUS_MOD4_MASK |
                                 IBUS_SUPER_MASK | IBUS_META_MASK | IBUS_HYPER_MASK;
    uint16_t evdev_code = uinput_map_keyval_to_evdev(qk.keyval, qk.keycode);
    gint64 now_us = g_get_monotonic_time();

    if (self->core.cfg.bs_backend != NIDO_BS_FORWARD &&
        evdev_code > 0 &&
        (qk.state & non_shift_mods) == 0 &&
        uinput_ensure_open(&g_uinput, &self->core.cfg) &&
        uinput_remaining_warmup_ms(&g_uinput, now_us) == 0) {
        bool with_shift = ((qk.state & IBUS_SHIFT_MASK) != 0) ||
                          (qk.keyval == IBUS_KEY_ISO_Left_Tab);
        self->expected_uinput_fwd_keyval = qk.keyval;
        self->expected_uinput_fwd_until_us = now_us + NIDO_UINPUT_FWD_GUARD_US;
        nido_trace(&self->core.cfg, "FWD_UINPUT kv=0x%x ev=%u sh=%d",
                   qk.keyval, (unsigned)evdev_code, with_shift ? 1 : 0);
        {
            char lab_ctx[64];
            if (nido_engine_lab_enabled(self, lab_ctx, sizeof(lab_ctx))) {
                const char *kname = ibus_keyval_name(qk.keyval);
                nido_lab_write_event_ex(
                    &g_lab_spool, false, lab_ctx, "FWD_UINPUT", 0,
                    "name=%s kv=0x%04x ev=%u sh=%d",
                    kname ? kname : "?", qk.keyval, (unsigned)evdev_code, with_shift ? 1 : 0
                );
            }
        }
        uinput_send_key_code(&g_uinput, evdev_code, 1, with_shift);
        return;
    }

    nido_trace(&self->core.cfg, "FWD_IBUS kv=0x%x kc=%u st=0x%x", qk.keyval, qk.keycode, qk.state);
    {
        char lab_ctx[64];
        if (nido_engine_lab_enabled(self, lab_ctx, sizeof(lab_ctx))) {
            const char *kname = ibus_keyval_name(qk.keyval);
            nido_lab_write_event_ex(
                &g_lab_spool, false, lab_ctx, "FWD_IBUS", 0,
                "name=%s kv=0x%04x kc=%u st=0x%x",
                kname ? kname : "?", qk.keyval, qk.keycode, qk.state
            );
        }
    }
    ibus_engine_forward_key_event(engine, qk.keyval, qk.keycode, qk.state);
    ibus_engine_forward_key_event(engine, qk.keyval, qk.keycode, qk.state | IBUS_RELEASE_MASK);
}

static void emit_backspaces_and_schedule_commit(NidoVielotusEngine *self, int total_bs, guint scaled_delay_ms) {
    IBusEngine *engine = IBUS_ENGINE(self);
    gint64 now_us = g_get_monotonic_time();

    /* Tier 2 primary (auto + uinput): /dev/uinput virtual keyboard with echo-barrier sync.
     * Works around Mutter 50.1 (Ubuntu 26.04) dropping ibus_engine_forward_key_event()
     * because clutter_event_key_new() rejects source_device == NULL. */
    if (self->core.cfg.bs_backend == NIDO_BS_AUTO ||
        self->core.cfg.bs_backend == NIDO_BS_UINPUT) {
        if (uinput_ensure_open(&g_uinput, &self->core.cfg)) {
            guint warmup_ms = uinput_remaining_warmup_ms(&g_uinput, now_us);
            if (warmup_ms > 0) {
                self->pending_bs_count = total_bs;
                self->pending_bs_after_delay_ms = scaled_delay_ms;
                self->synthetic_bs_guard_until_us =
                    now_us + (gint64)(warmup_ms + NIDO_UINPUT_ECHO_SAFETY_MS + NIDO_SYNTHETIC_BS_RESET_GUARD_EXTRA_MS) * 1000;
                nido_trace(&self->core.cfg, "UINPUT_WARMUP_WAIT wait=%ums bs=%d", warmup_ms, total_bs);
                if (self->pending_timer_id != 0) {
                    g_source_remove(self->pending_timer_id);
                }
                self->pending_timer_id = g_timeout_add(warmup_ms, on_pending_bs_timeout, self);
                return;
            }
            if (uinput_send_key_code(&g_uinput, KEY_BACKSPACE, total_bs, false)) {
                self->expected_uinput_bs_press = total_bs;
                self->expected_uinput_bs_release = total_bs;
                self->pending_uinput_total_bs = total_bs;
                guint safety_ms = scaled_delay_ms > NIDO_UINPUT_ECHO_SAFETY_MS
                    ? scaled_delay_ms
                    : NIDO_UINPUT_ECHO_SAFETY_MS;
                self->synthetic_bs_guard_until_us =
                    now_us + (gint64)(safety_ms + NIDO_SYNTHETIC_BS_RESET_GUARD_EXTRA_MS) * 1000;
                nido_trace(&self->core.cfg, "TIER2_UINPUT bs=%d safety=%ums pending=\"%s\"",
                           total_bs, safety_ms, self->pending_commit ? self->pending_commit : "");
                {
                    char lab_ctx[64];
                    if (nido_engine_lab_enabled(self, lab_ctx, sizeof(lab_ctx))) {
                        char esc_pend[256];
                        nido_lab_escape_str(self->pending_commit ? self->pending_commit : "", esc_pend, sizeof(esc_pend));
                        nido_lab_write_event_ex(
                            &g_lab_spool, false, lab_ctx, "TIER2_UI", 0,
                            "bs=%d safety=%ums text=\"%s\"", total_bs, safety_ms, esc_pend
                        );
                    }
                }
                if (self->pending_timer_id != 0) {
                    g_source_remove(self->pending_timer_id);
                }
                self->pending_timer_id = g_timeout_add(safety_ms, on_pending_commit_timeout, self);
                return;
            }
        }
    }

    /* Tier 2 legacy fallback: IBus forward_key_event (explicit `forward` mode or no /dev/uinput) */
    self->synthetic_bs_guard_until_us = now_us + (gint64)(scaled_delay_ms + NIDO_SYNTHETIC_BS_RESET_GUARD_EXTRA_MS) * 1000;
    nido_trace(&self->core.cfg, "TIER2_FORWARD bs=%d wait=%ums pending=\"%s\"",
               total_bs, scaled_delay_ms, self->pending_commit ? self->pending_commit : "");
    {
        char lab_ctx[64];
        if (nido_engine_lab_enabled(self, lab_ctx, sizeof(lab_ctx))) {
            char esc_pend[256];
            nido_lab_escape_str(self->pending_commit ? self->pending_commit : "", esc_pend, sizeof(esc_pend));
            nido_lab_write_event_ex(
                &g_lab_spool, false, lab_ctx, "TIER2_FWD", 0,
                "bs=%d wait=%ums text=\"%s\"", total_bs, scaled_delay_ms, esc_pend
            );
        }
    }
    for (int i = 0; i < total_bs; i++) {
        ibus_engine_forward_key_event(engine, IBUS_KEY_BackSpace, NIDO_BS_KEYCODE_EVDEV, 0);
        ibus_engine_forward_key_event(engine, IBUS_KEY_BackSpace, NIDO_BS_KEYCODE_EVDEV, IBUS_RELEASE_MASK);
    }

    if (scaled_delay_ms == 0 && self->queue.len == 0) {
        gchar *txt = self->pending_commit;
        self->pending_commit = NULL;
        if (txt && *txt) {
            nido_emit_commit_text(self, txt);
        }
        g_free(txt);
    } else {
        guint delay = scaled_delay_ms > 0 ? scaled_delay_ms : 1u;
        if (self->pending_timer_id != 0) {
            g_source_remove(self->pending_timer_id);
        }
        self->pending_timer_id = g_timeout_add(delay, on_pending_commit_timeout, self);
    }
}

static gboolean on_pending_bs_timeout(gpointer user_data) {
    NidoVielotusEngine *self = NIDO_VIELOTUS_ENGINE(user_data);
    self->pending_timer_id = 0;
    int total_bs = self->pending_bs_count;
    guint after_ms = self->pending_bs_after_delay_ms;
    self->pending_bs_count = 0;
    self->pending_bs_after_delay_ms = 0;

    if (total_bs > 0) {
        emit_backspaces_and_schedule_commit(self, total_bs, after_ms);
        return G_SOURCE_REMOVE;
    }
    return on_pending_commit_timeout(user_data);
}

static void schedule_tier2_bs_and_commit(
    NidoVielotusEngine *self,
    int total_bs,
    const char *text,
    bool space_clear
) {
    if (self->pending_timer_id != 0) {
        g_source_remove(self->pending_timer_id);
        self->pending_timer_id = 0;
    }
    self->pending_bs_count = 0;
    self->pending_bs_after_delay_ms = 0;
    self->expected_uinput_bs_press = 0;
    self->expected_uinput_bs_release = 0;
    self->pending_uinput_total_bs = 0;
    /* Disarm any pending Tier-1 probe since screen state is now governed by Tier 2. */
    self->tier1_probe.probe_pending = false;

    if (space_clear) {
        /* Space-Clear protocol (mathematically invariant across selected autocomplete,
         * end-of-line, and mid-text): committing " " collapses any hidden GTK3/Firefox
         * URL-bar autocomplete selection before deleting (bs + 1) characters. */
        total_bs += 1;
        nido_trace(&self->core.cfg, "SPACE_CLEAR total_bs=%d text=\"%s\"", total_bs, text ? text : "");
        {
            char lab_ctx[64];
            if (nido_engine_lab_enabled(self, lab_ctx, sizeof(lab_ctx))) {
                char esc_txt[256];
                nido_lab_escape_str(text ? text : "", esc_txt, sizeof(esc_txt));
                nido_lab_write_event_ex(
                    &g_lab_spool, false, lab_ctx, "SPACE_CLR", 0,
                    "bs=%d text=\"%s\"", total_bs, esc_txt
                );
            }
        }
        nido_emit_commit_text(self, " ");
    }

    guint scaled_delay_ms = nido_compute_post_bs_delay_ms(self->core.cfg.bs_delay_us, total_bs);
    gint64 now_us = g_get_monotonic_time();
    guint pre_wait_ms = nido_compute_pre_bs_wait_ms(self->last_commit_text_us, now_us, space_clear);

    g_free(self->pending_commit);
    self->pending_commit = g_strdup(text ? text : "");

    if (pre_wait_ms > 0) {
        self->pending_bs_count = total_bs;
        self->pending_bs_after_delay_ms = scaled_delay_ms;
        self->synthetic_bs_guard_until_us =
            now_us + (gint64)(pre_wait_ms + scaled_delay_ms + NIDO_SYNTHETIC_BS_RESET_GUARD_EXTRA_MS) * 1000;
        nido_trace(&self->core.cfg, "PRE_BS_WAIT pre=%ums bs=%d post=%ums",
                   pre_wait_ms, total_bs, scaled_delay_ms);
        self->pending_timer_id = g_timeout_add(pre_wait_ms, on_pending_bs_timeout, self);
        return;
    }

    emit_backspaces_and_schedule_commit(self, total_bs, scaled_delay_ms);
}

static void engine_sink_delete_and_commit(void *ctx, int bs, const char *utf8, const char *prev_shadow) {
    NidoVielotusEngine *self = (NidoVielotusEngine *)ctx;
    IBusEngine *engine = IBUS_ENGINE(self);
    const char *text = utf8 ? utf8 : "";
    /* Never fall back to self->core.shadow here: callers already updated it to the NEW text. */
    const char *match_shadow = (prev_shadow && *prev_shadow) ? prev_shadow : NULL;

    if (bs <= 0) {
        if (*text) {
            engine_sink_commit(self, text);
        }
        return;
    }

    bool has_sur = (engine->client_capabilities & IBUS_CAP_SURROUNDING_TEXT) &&
                   self->core.purpose != IBUS_INPUT_PURPOSE_TERMINAL &&
                   !self->sur_guard.transient_sink &&
                   self->sur_cache.valid;
    bool needs_space_clear = false;

    if (has_sur && match_shadow) {
        const char *sur_str = self->sur_cache.text;
        guint cursor_pos = self->sur_cache.cursor_pos;
        guint anchor_pos = self->sur_cache.anchor_pos;

        needs_space_clear = sur_guard_needs_space_clear(
            &self->sur_guard, sur_str, cursor_pos, anchor_pos, match_shadow, bs
        );

        /* Tier 1: Verified atomic surrounding-text replacement (0ms delay, 0 race) */
        if (!needs_space_clear &&
            !self->tier1_probe.failed &&
            self->core.cfg.bs_backend == NIDO_BS_AUTO &&
            sur_str && cursor_pos == anchor_pos &&
            surrounding_matches_tail(sur_str, cursor_pos, match_shadow, bs)) {
            tier1_probe_arm(
                &self->tier1_probe,
                match_shadow,
                bs,
                text,
                self->core.shadow,
                g_get_monotonic_time(),
                self->sur_cache.seq
            );
            nido_trace(&self->core.cfg, "TIER1 bs=%d text=\"%s\" sur=\"%s\" cur=%u anc=%u seq=%" G_GUINT64_FORMAT,
                       bs, text, sur_str, cursor_pos, anchor_pos, self->sur_cache.seq);
            {
                char lab_ctx[64];
                if (nido_engine_lab_enabled(self, lab_ctx, sizeof(lab_ctx))) {
                    char esc_txt[256];
                    nido_lab_escape_str(text, esc_txt, sizeof(esc_txt));
                    nido_lab_write_event_ex(
                        &g_lab_spool, false, lab_ctx, "TIER1", 0,
                        "bs=%d text=\"%s\" cur=%u anc=%u seq=%" G_GUINT64_FORMAT,
                        bs, esc_txt, cursor_pos, anchor_pos, self->sur_cache.seq
                    );
                }
            }
            ibus_engine_delete_surrounding_text(engine, -bs, (guint)bs);
            if (*text) {
                nido_emit_commit_text(self, text);
            }
            return;
        }
    }

    schedule_tier2_bs_and_commit(self, bs, text, needs_space_clear);
}

static gboolean on_pending_commit_timeout(gpointer user_data) {
    NidoVielotusEngine *self = NIDO_VIELOTUS_ENGINE(user_data);
    self->pending_timer_id = 0;
    self->pending_bs_count = 0;
    self->pending_bs_after_delay_ms = 0;
    self->expected_uinput_bs_press = 0;
    self->expected_uinput_bs_release = 0;
    self->pending_uinput_total_bs = 0;

    gchar *initial = self->pending_commit;
    self->pending_commit = NULL;

    NidoDrainResult res;
    nido_drain_batch_step(&self->core, &self->queue, initial, &res);
    g_free(initial);

    if (res.has_reschedule_bs) {
        engine_sink_delete_and_commit(self, res.reschedule_bs, res.reschedule_text, NULL);
    } else {
        if (res.commit_out->len > 0) {
            nido_emit_commit_text(self, res.commit_out->str);
            gint64 guard_end = g_get_monotonic_time() + (gint64)NIDO_SYNTHETIC_BS_RESET_GUARD_EXTRA_MS * 1000;
            if (guard_end > self->synthetic_bs_guard_until_us) {
                self->synthetic_bs_guard_until_us = guard_end;
            }
        }
        if (res.has_forward_key) {
            emit_forwarded_key(self, res.forward_key);
        }
        if (res.need_post_commit_tick) {
            schedule_delayed_commit(self, "", NIDO_POST_COMMIT_FORWARD_DELAY_MS);
        }
    }

    drain_result_clear(&res);
    return G_SOURCE_REMOVE;
}

static void update_prop_toggle(NidoVielotusEngine *self, IBusProperty *prop, bool checked) {
    if (!prop) {
        return;
    }
    ibus_property_set_state(prop, checked ? PROP_STATE_CHECKED : PROP_STATE_UNCHECKED);
    ibus_engine_update_property(IBUS_ENGINE(self), prop);
}

static void record_config_stat(NidoVielotusEngine *self, const struct stat *st) {
    if (!self || !st) {
        return;
    }
    self->config_mtime = st->st_mtime;
    self->config_mtime_nsec = st->st_mtim.tv_nsec;
    self->config_ino = st->st_ino;
}

static bool config_stat_changed(const NidoVielotusEngine *self, const struct stat *st) {
    if (!self || !st) {
        return true;
    }
    return st->st_mtime != self->config_mtime ||
           st->st_mtim.tv_nsec != self->config_mtime_nsec ||
           st->st_ino != self->config_ino;
}

static void sync_properties_ui(NidoVielotusEngine *self) {
    bool want_en = vl_ui_is_english(self->core.cfg.ui_language);
    uint32_t want_mask = self->core.cfg.enabled_languages_mask | (1u << (uint32_t)self->core.cfg.typing_lang);
    if (!self->prop_list ||
        want_en != self->prop_is_en ||
        self->core.cfg.typing_lang != self->prop_typing_lang ||
        self->core.method != self->prop_method ||
        want_mask != self->prop_enabled_mask ||
        self->core.cfg.latin_auto_accent != self->prop_latin_auto_val) {
        build_properties(self);
        if (self->engine_enabled && self->prop_list) {
            ibus_engine_register_properties(IBUS_ENGINE(self), self->prop_list);
        }
        return;
    }
    update_prop_toggle(self, self->prop_telex, self->core.method == VIELOTUS_INPUT_TELEX);
    update_prop_toggle(self, self->prop_vni, self->core.method == VIELOTUS_INPUT_VNI);
    update_prop_toggle(self, self->prop_latin_auto, self->core.cfg.latin_auto_accent);
    update_prop_toggle(self, self->prop_grammar, self->core.cfg.grammar_profile == VIELOTUS_GRAMMAR_SEN_FLEX);
    update_prop_toggle(self, self->prop_bilingual, self->core.cfg.smart_bilingual);
    update_prop_toggle(self, self->prop_modern, self->core.cfg.modern_orthography);
    update_prop_toggle(self, self->prop_quick, self->core.cfg.quick_telex);
    update_prop_toggle(self, self->prop_ext_w, self->core.cfg.extended_telex_w);
    update_prop_toggle(self, self->prop_relaxed, self->core.cfg.relaxed_coda);
    update_prop_toggle(self, self->prop_macro, self->core.cfg.macro_enabled);
    update_prop_toggle(self, self->prop_dev, self->core.cfg.developer_mode);
}

static void reload_user_config_if_changed(NidoVielotusEngine *self, bool force, bool apply_input_method) {
    if (!self->config_dir) {
        return;
    }

    gchar *cfg_path = g_build_filename(self->config_dir, "config.env", NULL);
    struct stat st;
    if (stat(cfg_path, &st) == 0) {
        if (force || config_stat_changed(self, &st)) {
            gchar *content = NULL;
            if (g_file_get_contents(cfg_path, &content, NULL, NULL)) {
                parse_config_env_text(content, &self->core.cfg);
                g_free(content);
                record_config_stat(self, &st);
                if (apply_input_method && self->core.cfg.has_input_method) {
                    self->core.method = self->core.cfg.config_method;
                }
                core_apply_config(&self->core);
                if (self->core.cfg.bs_backend == NIDO_BS_AUTO ||
                    self->core.cfg.bs_backend == NIDO_BS_UINPUT) {
                    uinput_ensure_open(&g_uinput, &self->core.cfg);
                }
                sync_properties_ui(self);
            }
        }
    } else if (force) {
        nido_config_defaults(&self->core.cfg);
        core_apply_config(&self->core);
        sync_properties_ui(self);
    }
    g_free(cfg_path);

    if (g_vl.load_macros_json) {
        gchar *macro_path = g_build_filename(self->config_dir, "macros.json", NULL);
        if (stat(macro_path, &st) == 0 && st.st_size >= 2 && st.st_size <= 262144) {
            if (force || !self->macros_had_file || st.st_mtime != self->macros_mtime) {
                gchar *json_txt = NULL;
                if (g_file_get_contents(macro_path, &json_txt, NULL, NULL)) {
                    if (g_vl.load_macros_json(json_txt)) {
                        self->macros_mtime = st.st_mtime;
                        self->macros_had_file = true;
                    }
                    g_free(json_txt);
                }
            }
        } else if ((force || self->macros_had_file) && g_vl.reset_default_macros) {
            g_vl.reset_default_macros();
            self->macros_mtime = 0;
            self->macros_had_file = false;
        }
        g_free(macro_path);
    }

    gchar *rules_path = g_build_filename(self->config_dir, "typing-modes.yml", NULL);
    vl_presentation_rules_reload_if_changed(&self->presentation_rules, rules_path);
    g_free(rules_path);
}

static IBusProperty *make_toggle_prop(const char *key, const char *label, bool checked) {
    return ibus_property_new(
        key,
        PROP_TYPE_TOGGLE,
        ibus_text_new_from_string(label),
        NULL,
        NULL,
        TRUE,
        TRUE,
        checked ? PROP_STATE_CHECKED : PROP_STATE_UNCHECKED,
        NULL
    );
}

static bool is_watched_config_file(GFile *f) {
    if (!f) {
        return false;
    }
    gchar *base = g_file_get_basename(f);
    if (!base) {
        return false;
    }
    bool match = (strcmp(base, "config.env") == 0 ||
                  strcmp(base, "macros.json") == 0 ||
                  strcmp(base, "typing-modes.yml") == 0);
    g_free(base);
    return match;
}

static void on_config_dir_changed(
    GFileMonitor *monitor,
    GFile *file,
    GFile *other_file,
    GFileMonitorEvent event_type,
    gpointer user_data
) {
    (void)monitor;
    NidoVielotusEngine *self = (NidoVielotusEngine *)user_data;
    if (!self) {
        return;
    }
    switch (event_type) {
        case G_FILE_MONITOR_EVENT_CHANGED:
        case G_FILE_MONITOR_EVENT_CHANGES_DONE_HINT:
        case G_FILE_MONITOR_EVENT_CREATED:
        case G_FILE_MONITOR_EVENT_DELETED:
        case G_FILE_MONITOR_EVENT_RENAMED:
        case G_FILE_MONITOR_EVENT_MOVED_IN:
            break;
        default:
            return;
    }
    if (!is_watched_config_file(file) && !is_watched_config_file(other_file)) {
        return;
    }
    reload_user_config_if_changed(self, false, true);
}

static void start_config_dir_monitor(NidoVielotusEngine *self) {
    if (!self || !self->config_dir || self->config_dir_monitor) {
        return;
    }
    g_mkdir_with_parents(self->config_dir, 0700);
    GFile *dir = g_file_new_for_path(self->config_dir);
    GError *err = NULL;
    GFileMonitor *mon = g_file_monitor_directory(dir, G_FILE_MONITOR_WATCH_MOVES, NULL, &err);
    g_object_unref(dir);
    if (err) {
        g_error_free(err);
    }
    if (mon) {
        self->config_dir_monitor = mon;
        self->config_dir_monitor_sig = g_signal_connect(
            mon, "changed", G_CALLBACK(on_config_dir_changed), self
        );
    }
}

static void build_properties(NidoVielotusEngine *self) {
    if (self->prop_list) {
        g_object_unref(self->prop_list);
        self->prop_list = NULL;
    }
    self->prop_input_mode = NULL;
    self->prop_telex = NULL;
    self->prop_vni = NULL;
    self->prop_latin_auto = NULL;
    self->prop_grammar = NULL;
    self->prop_bilingual = NULL;
    self->prop_modern = NULL;
    self->prop_quick = NULL;
    self->prop_ext_w = NULL;
    self->prop_relaxed = NULL;
    self->prop_macro = NULL;
    self->prop_dev = NULL;

    self->prop_list = ibus_prop_list_new();
    g_object_ref_sink(self->prop_list);

    const bool is_en = vl_ui_is_english(self->core.cfg.ui_language);
    const int tlang = self->core.cfg.typing_lang;
    const uint32_t enabled_mask = self->core.cfg.enabled_languages_mask | (1u << (uint32_t)tlang);
    self->prop_is_en = is_en;
    self->prop_typing_lang = tlang;
    self->prop_method = self->core.method;
    self->prop_enabled_mask = enabled_mask;
    self->prop_latin_auto_val = self->core.cfg.latin_auto_accent;

    /* Standard GNOME Shell / IBus "InputMode" property drives the Top Bar indicator
     * dynamically (🇻🇳T / 🇻🇳V for Vietnamese Telex/VNI; EN, ES, PT, FR, DE, ID, IT
     * for global Latin languages) while grouping enabled languages in a clean submenu. */
    IBusPropList *lang_sub = ibus_prop_list_new();
    for (int lid = 0; lid < 8; lid++) {
        if ((enabled_mask & (1u << (uint32_t)lid)) == 0u) {
            continue;
        }
        char prop_key[24];
        snprintf(prop_key, sizeof(prop_key), "lang-%s", vl_typing_lang_code(lid));
        IBusProperty *lang_prop = ibus_property_new(
            prop_key,
            PROP_TYPE_RADIO,
            ibus_text_new_from_string(vl_typing_lang_native_name(lid)),
            NULL,
            NULL,
            TRUE,
            TRUE,
            (tlang == lid) ? PROP_STATE_CHECKED : PROP_STATE_UNCHECKED,
            NULL
        );
        ibus_prop_list_append(lang_sub, lang_prop);
    }

    char mode_label[96];
    if (tlang == VIELOTUS_LANG_VIETNAMESE) {
        snprintf(
            mode_label,
            sizeof(mode_label),
            "%s: %s (%s)",
            is_en ? "Language" : "Ngôn ngữ",
            vl_typing_lang_native_name(tlang),
            self->core.method == VIELOTUS_INPUT_VNI ? "VNI" : "Telex"
        );
    } else {
        snprintf(
            mode_label,
            sizeof(mode_label),
            "%s: %s",
            is_en ? "Language" : "Ngôn ngữ",
            vl_typing_lang_native_name(tlang)
        );
    }
    self->prop_input_mode = ibus_property_new(
        "InputMode",
        PROP_TYPE_MENU,
        ibus_text_new_from_string(mode_label),
        NULL,
        ibus_text_new_from_string(is_en ? "Active typing language" : "Ngôn ngữ gõ đang bật"),
        TRUE,
        TRUE,
        PROP_STATE_UNCHECKED,
        lang_sub
    );
    ibus_property_set_symbol(
        self->prop_input_mode,
        ibus_text_new_from_string(vl_input_mode_symbol(tlang, self->core.method))
    );
    ibus_prop_list_append(self->prop_list, self->prop_input_mode);

    IBusProperty *sep_lang = ibus_property_new(
        "sep-lang", PROP_TYPE_SEPARATOR, NULL, NULL, NULL, TRUE, TRUE, PROP_STATE_UNCHECKED, NULL
    );
    ibus_prop_list_append(self->prop_list, sep_lang);

    if (tlang == VIELOTUS_LANG_VIETNAMESE) {
        self->prop_telex = make_toggle_prop(
            "im-telex",
            is_en ? "Input Method: Telex (vieetj → việt)" : "Kiểu gõ: Telex Tự Do (vieetj → việt)",
            self->core.method == VIELOTUS_INPUT_TELEX
        );
        self->prop_vni = make_toggle_prop(
            "im-vni",
            is_en ? "Input Method: VNI (viet65 → việt)" : "Kiểu gõ: VNI Chuẩn (viet65 → việt)",
            self->core.method == VIELOTUS_INPUT_VNI
        );
        self->prop_bilingual = make_toggle_prop(
            "smart-bilingual",
            is_en ? "Smart Bilingual (EN–VI)" : "Song ngữ thông minh Anh-Việt",
            self->core.cfg.smart_bilingual
        );
        self->prop_grammar = make_toggle_prop(
            "grammar-flex",
            is_en ? "Tone-First Typing (SEN Flex)" : "Gõ dấu tự do (SEN Flex)",
            self->core.cfg.grammar_profile == VIELOTUS_GRAMMAR_SEN_FLEX
        );
        self->prop_modern = make_toggle_prop(
            "modern-orthography",
            is_en ? "Modern Orthography (oà, uý)" : "Chính tả hiện đại (oà, uý)",
            self->core.cfg.modern_orthography
        );
        self->prop_macro = make_toggle_prop(
            "macro-enabled",
            is_en ? "Text Shortcuts (Smart Macro)" : "Gõ tắt thông minh (Smart Macro)",
            self->core.cfg.macro_enabled
        );
        self->prop_quick = make_toggle_prop(
            "quick-telex",
            is_en ? "Quick Consonants (cc=ch, gg=gi...)" : "Gõ tắt phụ âm (Quick Telex)",
            self->core.cfg.quick_telex
        );
        self->prop_ext_w = make_toggle_prop(
            "extended-telex-w",
            is_en ? "Extended Telex (w → ư after consonant, ddwocj → được)" : "Telex mở rộng (w → ư sau phụ âm, ddwocj → được)",
            self->core.cfg.extended_telex_w
        );
        self->prop_relaxed = make_toggle_prop(
            "relaxed-coda",
            is_en ? "Relaxed Coda (-g→-ng, -h, -k)" : "Gõ nhanh vần cuối (-g→-ng, -h, -k)",
            self->core.cfg.relaxed_coda
        );
        self->prop_dev = make_toggle_prop(
            "developer-mode",
            is_en ? "Code / IDE Mode (skip inside `code`)" : "Chế độ lập trình (bỏ qua trong `code`)",
            self->core.cfg.developer_mode
        );

        IBusProperty *sep_im = ibus_property_new(
            "sep-im", PROP_TYPE_SEPARATOR, NULL, NULL, NULL, TRUE, TRUE, PROP_STATE_UNCHECKED, NULL
        );
        ibus_prop_list_append(self->prop_list, self->prop_telex);
        ibus_prop_list_append(self->prop_list, self->prop_vni);
        ibus_prop_list_append(self->prop_list, sep_im);
        ibus_prop_list_append(self->prop_list, self->prop_bilingual);
        ibus_prop_list_append(self->prop_list, self->prop_grammar);
        ibus_prop_list_append(self->prop_list, self->prop_modern);
        ibus_prop_list_append(self->prop_list, self->prop_macro);
        ibus_prop_list_append(self->prop_list, self->prop_quick);
        ibus_prop_list_append(self->prop_list, self->prop_ext_w);
        ibus_prop_list_append(self->prop_list, self->prop_relaxed);
        ibus_prop_list_append(self->prop_list, self->prop_dev);
    } else if (tlang != VIELOTUS_LANG_INDONESIAN) {
        const char *toggle_lbl = (tlang == VIELOTUS_LANG_ENGLISH)
            ? (is_en ? "English Auto-Fix" : "Tự sửa tiếng Anh (Auto-Fix)")
            : (is_en ? "Auto-Accent" : "Tự thêm dấu (Auto-Accent)");
        self->prop_latin_auto = make_toggle_prop(
            "latin-auto-accent",
            toggle_lbl,
            self->core.cfg.latin_auto_accent
        );
        ibus_prop_list_append(self->prop_list, self->prop_latin_auto);
    }

    const uint32_t clip_mask = vl_supported_clipboard_modes(tlang) & 0x7u;
    if (clip_mask != 0u) {
        IBusProperty *sep_clip = ibus_property_new(
            "sep-clip", PROP_TYPE_SEPARATOR, NULL, NULL, NULL, TRUE, TRUE, PROP_STATE_UNCHECKED, NULL
        );
        ibus_prop_list_append(self->prop_list, sep_clip);
        if ((clip_mask & 1u) != 0u) {
            IBusProperty *p_nfd = ibus_property_new(
                "clipboard-nfd",
                PROP_TYPE_NORMAL,
                ibus_text_new_from_string(
                    is_en ? "Normalize Clipboard (NFD → NFC)" : "Chuẩn hóa Clipboard (NFD → NFC)"
                ),
                "edit-paste",
                NULL,
                TRUE,
                TRUE,
                PROP_STATE_UNCHECKED,
                NULL
            );
            ibus_prop_list_append(self->prop_list, p_nfd);
        }
        if ((clip_mask & 2u) != 0u) {
            IBusProperty *p_tcvn3 = ibus_property_new(
                "clipboard-tcvn3",
                PROP_TYPE_NORMAL,
                ibus_text_new_from_string("Clipboard: TCVN3 → Unicode"),
                "edit-paste",
                NULL,
                TRUE,
                TRUE,
                PROP_STATE_UNCHECKED,
                NULL
            );
            ibus_prop_list_append(self->prop_list, p_tcvn3);
        }
        if ((clip_mask & 4u) != 0u) {
            IBusProperty *p_vni = ibus_property_new(
                "clipboard-vni",
                PROP_TYPE_NORMAL,
                ibus_text_new_from_string("Clipboard: VNI Windows → Unicode"),
                "edit-paste",
                NULL,
                TRUE,
                TRUE,
                PROP_STATE_UNCHECKED,
                NULL
            );
            ibus_prop_list_append(self->prop_list, p_vni);
        }
    }

    IBusProperty *sep_cfg = ibus_property_new(
        "sep-1", PROP_TYPE_SEPARATOR, NULL, NULL, NULL, TRUE, TRUE, PROP_STATE_UNCHECKED, NULL
    );
    IBusProperty *setup = ibus_property_new(
        "setup",
        PROP_TYPE_NORMAL,
        ibus_text_new_from_string(is_en ? "SenBoard Settings..." : "Cài đặt SenBoard..."),
        "preferences-system",
        NULL,
        TRUE,
        TRUE,
        PROP_STATE_UNCHECKED,
        NULL
    );

    ibus_prop_list_append(self->prop_list, sep_cfg);
    ibus_prop_list_append(self->prop_list, setup);
}

static void engine_maybe_heal_failed_tier1(
    NidoVielotusEngine *self,
    const char *sur_str,
    guint cursor_pos,
    guint anchor_pos,
    uint64_t sur_seq
) {
    bool needs_heal = false;
    bool tripped = tier1_probe_observe(
        &self->tier1_probe, sur_str, cursor_pos, anchor_pos, g_get_monotonic_time(), sur_seq, &needs_heal
    );
    if (!tripped) {
        return;
    }
    nido_trace(&self->core.cfg,
               "TIER1_FAIL sur=\"%s\" cur=%u anc=%u seq=%" G_GUINT64_FORMAT " exp=\"%s\" brk=\"%s\" heal=%d",
               sur_str ? sur_str : "", cursor_pos, anchor_pos, sur_seq,
               self->tier1_probe.expected, self->tier1_probe.broken_concat, needs_heal ? 1 : 0);
    {
        char lab_ctx[64];
        if (nido_engine_lab_enabled(self, lab_ctx, sizeof(lab_ctx))) {
            char esc_exp[160];
            char esc_brk[160];
            nido_lab_escape_str(self->tier1_probe.expected, esc_exp, sizeof(esc_exp));
            nido_lab_escape_str(self->tier1_probe.broken_concat, esc_brk, sizeof(esc_brk));
            nido_lab_write_event_ex(
                &g_lab_spool, false, lab_ctx, "TIER1_FAIL", 0,
                "cur=%u anc=%u seq=%" G_GUINT64_FORMAT " exp=\"%s\" brk=\"%s\" heal=%d",
                cursor_pos, anchor_pos, sur_seq, esc_exp, esc_brk, needs_heal ? 1 : 0
            );
        }
    }
    if (needs_heal &&
        self->pending_commit == NULL &&
        self->queue.len == 0 &&
        self->tier1_probe.orig_bs > 0 &&
        self->tier1_probe.inserted[0] != '\0' &&
        strcmp(self->core.shadow, self->tier1_probe.expected) == 0) {
        int ins_cp = (int)utf8_codepoint_len(self->tier1_probe.inserted);
        int heal_bs = self->tier1_probe.orig_bs + ins_cp;
        bool use_sc = (cursor_pos != anchor_pos) ||
                      suffix_looks_like_autocomplete(extract_suffix_after_cursor(sur_str, cursor_pos));
        nido_trace(&self->core.cfg, "TIER1_HEAL bs=%d text=\"%s\" sc=%d",
                   heal_bs, self->tier1_probe.inserted, use_sc ? 1 : 0);
        {
            char lab_ctx[64];
            if (nido_engine_lab_enabled(self, lab_ctx, sizeof(lab_ctx))) {
                char esc_ins[256];
                nido_lab_escape_str(self->tier1_probe.inserted, esc_ins, sizeof(esc_ins));
                nido_lab_write_event_ex(
                    &g_lab_spool, false, lab_ctx, "TIER1_HEAL", 0,
                    "bs=%d text=\"%s\" sc=%d", heal_bs, esc_ins, use_sc ? 1 : 0
                );
            }
        }
        schedule_tier2_bs_and_commit(self, heal_bs, self->tier1_probe.inserted, use_sc);
    }
}

static void engine_set_surrounding_text(
    IBusEngine *engine,
    IBusText *text,
    guint cursor_pos,
    guint anchor_pos
) {
    if (IBUS_ENGINE_CLASS(nido_vielotus_engine_parent_class)->set_surrounding_text) {
        IBUS_ENGINE_CLASS(nido_vielotus_engine_parent_class)->set_surrounding_text(
            engine, text, cursor_pos, anchor_pos
        );
    }
    NidoVielotusEngine *self = NIDO_VIELOTUS_ENGINE(engine);
    if (self->core.purpose == IBUS_INPUT_PURPOSE_TERMINAL ||
        purpose_requires_passthrough(self->core.purpose) ||
        self->core.active_presentation_mode == VL_PRESENTATION_PASSTHROUGH) {
        return;
    }
    const char *sur_str = text ? ibus_text_get_text(text) : "";
    sur_cache_set(&self->sur_cache, sur_str, cursor_pos, anchor_pos);
    gint64 now_us = g_get_monotonic_time();
    nido_trace(&self->core.cfg, "SUR text=\"%s\" cur=%u anc=%u seq=%" G_GUINT64_FORMAT " shadow=\"%s\" pend=%d",
               sur_str, cursor_pos, anchor_pos, self->sur_cache.seq, self->core.shadow,
               self->pending_commit != NULL ? 1 : 0);
    {
        char lab_ctx[64];
        if (nido_engine_lab_enabled(self, lab_ctx, sizeof(lab_ctx))) {
            char esc_sur[256];
            char esc_sha[160];
            nido_lab_escape_str(sur_str, esc_sur, sizeof(esc_sur));
            nido_lab_escape_str(self->core.shadow, esc_sha, sizeof(esc_sha));
            nido_lab_write_event_ex(
                &g_lab_spool, false, lab_ctx, "SUR", 0,
                "cur=%u anc=%u seq=%" G_GUINT64_FORMAT " text=\"%s\" shadow=\"%s\" pend=%d",
                cursor_pos, anchor_pos, self->sur_cache.seq, esc_sur, esc_sha,
                self->pending_commit != NULL ? 1 : 0
            );
        }
    }
    engine_maybe_heal_failed_tier1(self, sur_str, cursor_pos, anchor_pos, self->sur_cache.seq);
    bool in_flight = (self->pending_commit != NULL) ||
                     (self->synthetic_bs_guard_until_us > 0 && now_us < self->synthetic_bs_guard_until_us);
    bool was_transient = self->sur_guard.transient_sink;
    bool did_reset = sur_guard_on_update(
        &self->sur_guard,
        &self->core,
        sur_str,
        cursor_pos,
        anchor_pos,
        in_flight,
        now_us
    );
    if (!was_transient && self->sur_guard.transient_sink) {
        self->tier1_probe.failed = true;
        self->tier1_probe.probe_pending = false;
        nido_trace(&self->core.cfg, "TRANSIENT_SINK seq=%" G_GUINT64_FORMAT " shadow=\"%s\"",
                   self->sur_cache.seq, self->core.shadow);
        {
            char lab_ctx[64];
            if (nido_engine_lab_enabled(self, lab_ctx, sizeof(lab_ctx))) {
                char esc_sha[160];
                nido_lab_escape_str(self->core.shadow, esc_sha, sizeof(esc_sha));
                nido_lab_write_event_ex(
                    &g_lab_spool, false, lab_ctx, "SUR_SINK", 0,
                    "seq=%" G_GUINT64_FORMAT " shadow=\"%s\" mode=uinput",
                    self->sur_cache.seq, esc_sha
                );
            }
        }
    } else if (did_reset) {
        nido_trace(&self->core.cfg, "SUR_RESET seq=%" G_GUINT64_FORMAT " cur=%u anc=%u",
                   self->sur_cache.seq, cursor_pos, anchor_pos);
        {
            char lab_ctx[64];
            if (nido_engine_lab_enabled(self, lab_ctx, sizeof(lab_ctx))) {
                nido_lab_write_event_ex(
                    &g_lab_spool, false, lab_ctx, "SUR_RESET", 0,
                    "seq=%" G_GUINT64_FORMAT " cur=%u anc=%u",
                    self->sur_cache.seq, cursor_pos, anchor_pos
                );
            }
        }
    }
}

static gboolean engine_process_key_event(
    IBusEngine *engine,
    guint keyval,
    guint keycode,
    guint state
) {
    NidoVielotusEngine *self = NIDO_VIELOTUS_ENGINE(engine);

    /* Handle synthetic /dev/uinput BackSpace echoes (press + release barrier) */
    if (keyval == IBUS_KEY_BackSpace) {
        if ((state & IBUS_RELEASE_MASK) == 0 && self->expected_uinput_bs_press > 0) {
            self->expected_uinput_bs_press--;
            guint press_fallback_ms = 0;
            if (self->expected_uinput_bs_press == 0 && self->pending_commit != NULL) {
                guint post_ms = nido_compute_uinput_post_barrier_ms(self->pending_uinput_total_bs);
                press_fallback_ms = post_ms + NIDO_UINPUT_PRESS_ONLY_EXTRA_MS;
                gint64 now_us = g_get_monotonic_time();
                self->synthetic_bs_guard_until_us =
                    now_us + (gint64)(press_fallback_ms + NIDO_SYNTHETIC_BS_RESET_GUARD_EXTRA_MS) * 1000;
                if (self->pending_timer_id != 0) {
                    g_source_remove(self->pending_timer_id);
                }
                self->pending_timer_id = g_timeout_add(press_fallback_ms, on_pending_commit_timeout, self);
            }
            {
                char lab_ctx[64];
                if (nido_engine_lab_enabled(self, lab_ctx, sizeof(lab_ctx))) {
                    nido_lab_write_event_ex(
                        &g_lab_spool, false, lab_ctx, "UI_ECHO", 0,
                        "name=BackSpace phase=press rem=%d wait=%ums",
                        self->expected_uinput_bs_press, press_fallback_ms
                    );
                }
            }
            return FALSE;
        }
        if ((state & IBUS_RELEASE_MASK) != 0 && self->expected_uinput_bs_release > 0) {
            self->expected_uinput_bs_release--;
            guint post_ms = 0;
            if (self->expected_uinput_bs_release == 0 && self->pending_commit != NULL) {
                post_ms = nido_compute_uinput_post_barrier_ms(self->pending_uinput_total_bs);
                gint64 now_us = g_get_monotonic_time();
                self->synthetic_bs_guard_until_us =
                    now_us + (gint64)(post_ms + NIDO_SYNTHETIC_BS_RESET_GUARD_EXTRA_MS) * 1000;
                if (self->pending_timer_id != 0) {
                    g_source_remove(self->pending_timer_id);
                }
                self->pending_timer_id = g_timeout_add(post_ms, on_pending_commit_timeout, self);
            }
            {
                char lab_ctx[64];
                if (nido_engine_lab_enabled(self, lab_ctx, sizeof(lab_ctx))) {
                    nido_lab_write_event_ex(
                        &g_lab_spool, false, lab_ctx, "UI_ECHO", 0,
                        "name=BackSpace phase=rel rem=%d post=%ums",
                        self->expected_uinput_bs_release, post_ms
                    );
                }
            }
            return FALSE;
        }
    }

    /* Handle synthetic /dev/uinput deferred key echoes (e.g. Enter/Tab after commit) */
    if (self->expected_uinput_fwd_keyval != 0 && keyval == self->expected_uinput_fwd_keyval) {
        gint64 now_us = g_get_monotonic_time();
        if (now_us < self->expected_uinput_fwd_until_us) {
            if ((state & IBUS_RELEASE_MASK) == 0) {
                self->expected_uinput_fwd_keyval = 0;
                self->expected_uinput_fwd_until_us = 0;
            }
            return FALSE;
        }
        self->expected_uinput_fwd_keyval = 0;
        self->expected_uinput_fwd_until_us = 0;
    }

    if (state & IBUS_RELEASE_MASK) {
        return FALSE;
    }

    uint64_t lab_t0_us = nido_lab_maybe_active(&g_lab_spool) ? nido_lab_now_us() : 0;

    /* Keep strict FIFO ordering while a delayed BS->commit flush is in flight */
    if (self->pending_commit != NULL) {
        if (nido_queue_push(&self->queue, keyval, keycode, state)) {
            char lab_ctx[64];
            if (nido_engine_lab_enabled(self, lab_ctx, sizeof(lab_ctx))) {
                const char *kname = ibus_keyval_name(keyval);
                nido_lab_write_event_ex(
                    &g_lab_spool, false, lab_ctx, "KEY_QUEUE", 0,
                    "name=%s kv=0x%04x qlen=%zu",
                    kname ? kname : "?", keyval, self->queue.len
                );
            }
            return TRUE;
        }
        flush_pending_now(self, true);
    }

    if (!keyval_is_modifier_only(keyval)) {
        const guint shortcut_mask = IBUS_CONTROL_MASK | IBUS_MOD1_MASK | IBUS_MOD4_MASK |
                                    IBUS_SUPER_MASK | IBUS_META_MASK | IBUS_HYPER_MASK;
        gint64 now_us = g_get_monotonic_time();

        /* Low-overhead hot-reload when idle so live toggles in Settings apply inside the same window */
        if (self->core.shadow[0] == '\0' &&
            (!self->core.session || !g_vl.is_composing(self->core.session)) &&
            (now_us - self->last_cfg_poll_us) >= NIDO_CONFIG_POLL_INTERVAL_US) {
            self->last_cfg_poll_us = now_us;
            reload_user_config_if_changed(self, false, true);
        }

        bool has_sur = (engine->client_capabilities & IBUS_CAP_SURROUNDING_TEXT) &&
                       self->core.purpose != IBUS_INPUT_PURPOSE_TERMINAL &&
                       !purpose_requires_passthrough(self->core.purpose) &&
                       self->core.active_presentation_mode != VL_PRESENTATION_PASSTHROUGH &&
                       !self->sur_guard.transient_sink &&
                       self->sur_cache.valid;

        if (!(state & shortcut_mask) && !keyval_is_navigation_reset_key(keyval) && !keyval_is_ime_switch_key(keyval) && has_sur) {
            const char *sur_str = self->sur_cache.text;
            guint cursor_pos = self->sur_cache.cursor_pos;
            guint anchor_pos = self->sur_cache.anchor_pos;
            engine_maybe_heal_failed_tier1(self, sur_str, cursor_pos, anchor_pos, self->sur_cache.seq);
            if (self->pending_commit != NULL) {
                if (nido_queue_push(&self->queue, keyval, keycode, state)) {
                    return TRUE;
                }
                flush_pending_now(self, true);
            }
            sur_guard_before_key(
                &self->sur_guard,
                &self->core,
                keyval,
                sur_str,
                cursor_pos,
                anchor_pos,
                now_us
            );

            /* Zero-underline mid-word & existing-word modifier adoption (v2.0.11 parity) */
            bool is_numpad_digit = vl_is_numpad_digit_keysym((uint32_t)keyval);
            if (sur_str && *sur_str && !is_numpad_digit &&
                !(self->core.cfg.developer_mode && vl_dev_code_is_bypassing(&self->core.dev_code)) &&
                keyval >= 32 && keyval < 127) {
                gint del_offset = 0;
                guint del_len = 0;
                gchar *commit_txt = NULL;
                if (core_try_adopt_surrounding_modifier(
                        &self->core, keyval, sur_str, cursor_pos, anchor_pos,
                        &del_offset, &del_len, &commit_txt)) {
                    bool suspect_ac = self->sur_guard.autocomplete_suspected &&
                                      suffix_looks_like_autocomplete(extract_suffix_after_cursor(sur_str, cursor_pos));
                    bool use_direct_sur_del = !suspect_ac &&
                                              !self->tier1_probe.failed &&
                                              self->core.cfg.bs_backend == NIDO_BS_AUTO;
                    if (use_direct_sur_del) {
                        size_t sur_cp = utf8_codepoint_len(sur_str);
                        if (del_offset == -(gint)del_len && del_len > 0 &&
                            cursor_pos >= del_len && (size_t)cursor_pos <= sur_cp) {
                            const char *slice_start = g_utf8_offset_to_pointer(sur_str, (glong)(cursor_pos - del_len));
                            const char *slice_end = g_utf8_offset_to_pointer(sur_str, (glong)cursor_pos);
                            gchar *prev_slice = g_strndup(slice_start, (gsize)(slice_end - slice_start));
                            tier1_probe_arm(
                                &self->tier1_probe,
                                prev_slice,
                                (int)del_len,
                                commit_txt ? commit_txt : "",
                                self->core.shadow,
                                now_us,
                                self->sur_cache.seq
                            );
                            g_free(prev_slice);
                        }
                        self->sur_guard.expect_updates = true;
                        self->sur_guard.last_key_time_us = now_us;
                        nido_trace(&self->core.cfg, "ADOPT_TIER1 off=%d len=%u text=\"%s\" seq=%" G_GUINT64_FORMAT,
                                   del_offset, del_len, commit_txt ? commit_txt : "", self->sur_cache.seq);
                        {
                            char lab_ctx[64];
                            if (nido_engine_lab_enabled(self, lab_ctx, sizeof(lab_ctx))) {
                                const char *kname = ibus_keyval_name(keyval);
                                char esc_txt[256];
                                nido_lab_escape_str(commit_txt ? commit_txt : "", esc_txt, sizeof(esc_txt));
                                uint64_t dt_us = lab_t0_us ? (nido_lab_now_us() - lab_t0_us) : 0;
                                nido_lab_write_event_ex(
                                    &g_lab_spool, false, lab_ctx, "ADOPT_T1", dt_us,
                                    "name=%s off=%d len=%u text=\"%s\" seq=%" G_GUINT64_FORMAT,
                                    kname ? kname : "?", del_offset, del_len, esc_txt, self->sur_cache.seq
                                );
                            }
                        }
                        ibus_engine_delete_surrounding_text(engine, del_offset, del_len);
                        if (commit_txt && *commit_txt) {
                            nido_emit_commit_text(self, commit_txt);
                        }
                        g_free(commit_txt);
                        return TRUE;
                    }
                    if (del_offset == -(gint)del_len && del_len > 0) {
                        self->sur_guard.expect_updates = true;
                        self->sur_guard.last_key_time_us = now_us;
                        nido_trace(&self->core.cfg, "ADOPT_TIER2 len=%u text=\"%s\" sc=%d",
                                   del_len, commit_txt ? commit_txt : "", suspect_ac ? 1 : 0);
                        {
                            char lab_ctx[64];
                            if (nido_engine_lab_enabled(self, lab_ctx, sizeof(lab_ctx))) {
                                const char *kname = ibus_keyval_name(keyval);
                                char esc_txt[256];
                                nido_lab_escape_str(commit_txt ? commit_txt : "", esc_txt, sizeof(esc_txt));
                                uint64_t dt_us = lab_t0_us ? (nido_lab_now_us() - lab_t0_us) : 0;
                                nido_lab_write_event_ex(
                                    &g_lab_spool, false, lab_ctx, "ADOPT_T2", dt_us,
                                    "name=%s len=%u text=\"%s\" sc=%d",
                                    kname ? kname : "?", del_len, esc_txt, suspect_ac ? 1 : 0
                                );
                            }
                        }
                        schedule_tier2_bs_and_commit(self, (int)del_len, commit_txt, suspect_ac);
                        g_free(commit_txt);
                        return TRUE;
                    }
                    /* Priority-2 span across cursor requires Tier-1 delete_surrounding_text */
                    core_reset(&self->core);
                    g_free(commit_txt);
                }
            }
        }

        if ((state & shortcut_mask) || keyval_is_navigation_reset_key(keyval) || keyval_is_ime_switch_key(keyval)) {
            self->sur_guard.expect_updates = false;
        } else {
            self->sur_guard.expect_updates = true;
            self->sur_guard.last_key_time_us = now_us;
        }
    }

    const NidoSink sink = {
        .commit_text = engine_sink_commit,
        .delete_and_commit = engine_sink_delete_and_commit,
    };
    bool consumed = core_process_key_press(&self->core, keyval, state, &sink, self, false);
    nido_trace(&self->core.cfg, "KEY kv=0x%x st=0x%x cons=%d shadow=\"%s\" pend=%d ac=%d t1f=%d",
               keyval, state, consumed ? 1 : 0, self->core.shadow,
               self->pending_commit != NULL ? 1 : 0,
               self->sur_guard.autocomplete_suspected ? 1 : 0,
               self->tier1_probe.failed ? 1 : 0);
    {
        char lab_ctx[64];
        if (nido_engine_lab_enabled(self, lab_ctx, sizeof(lab_ctx))) {
            const char *kname = ibus_keyval_name(keyval);
            const char *raw_txt = (g_vl.get_raw_text && self->core.session)
                ? g_vl.get_raw_text(self->core.session)
                : "";
            char esc_raw[160];
            char esc_sha[256];
            nido_lab_escape_str(raw_txt ? raw_txt : "", esc_raw, sizeof(esc_raw));
            nido_lab_escape_str(self->core.shadow, esc_sha, sizeof(esc_sha));
            uint64_t dt_us = lab_t0_us ? (nido_lab_now_us() - lab_t0_us) : 0;
            nido_lab_write_event_ex(
                &g_lab_spool, false, lab_ctx, "KEY", dt_us,
                "name=%s kv=0x%04x kc=%u st=0x%x cons=%d raw=\"%s\" text=\"%s\" pend=%d ac=%d t1f=%d",
                kname ? kname : "?", keyval, keycode, state, consumed ? 1 : 0,
                esc_raw, esc_sha,
                self->pending_commit != NULL ? 1 : 0,
                self->sur_guard.autocomplete_suspected ? 1 : 0,
                self->tier1_probe.failed ? 1 : 0
            );
        }
    }
    if (!consumed && self->pending_commit != NULL) {
        if (nido_queue_push(&self->queue, keyval, keycode, state)) {
            return TRUE;
        }
        flush_pending_now(self, true);
    }
    return consumed ? TRUE : FALSE;
}

static void engine_focus_in_common(NidoVielotusEngine *self, const gchar *client_id) {
    IBusEngine *engine = IBUS_ENGINE(self);
    flush_pending_now(self, false);
    nido_queue_clear(&self->queue);
    self->synthetic_bs_guard_until_us = 0;
    core_reset(&self->core);
    sur_cache_clear(&self->sur_cache);
    sur_guard_clear(&self->sur_guard);
    tier1_probe_clear(&self->tier1_probe);
    self->last_cfg_poll_us = g_get_monotonic_time();
    reload_user_config_if_changed(self, false, true);
    if (self->core.cfg.bs_backend == NIDO_BS_AUTO ||
        self->core.cfg.bs_backend == NIDO_BS_UINPUT) {
        uinput_ensure_open(&g_uinput, &self->core.cfg);
    }

    const char *app_candidate = (client_id && client_id[0] != '\0') ? client_id : g_getenv("VIELOTUS_APP_ID");
    self->core.active_presentation_mode = vl_presentation_rules_resolve(&self->presentation_rules, app_candidate);

    if (client_id && client_id[0] != '\0') {
        const char *base = strrchr(client_id, '/');
        const char *tag_src = (base && base[1] != '\0') ? (base + 1) : client_id;
        nido_lab_escape_str(tag_src, self->lab_client_id, sizeof(self->lab_client_id));
    } else {
        self->lab_client_id[0] = '\0';
    }

    if (self->prop_list) {
        ibus_engine_register_properties(engine, self->prop_list);
    }

    /* Request surrounding text updates from supporting clients */
    if (engine->client_capabilities & IBUS_CAP_SURROUNDING_TEXT) {
        IBusText *stext = NULL;
        guint cursor_pos = 0;
        guint anchor_pos = 0;
        ibus_engine_get_surrounding_text(engine, &stext, &cursor_pos, &anchor_pos);
        if (stext) {
            const char *txt = ibus_text_get_text(stext);
            if (txt) {
                size_t len = utf8_codepoint_len(txt);
                if (cursor_pos <= len && anchor_pos <= len) {
                    sur_cache_set(&self->sur_cache, txt, cursor_pos, anchor_pos);
                    self->sur_guard.last_text = g_strdup(txt);
                    self->sur_guard.last_suffix = g_strdup(extract_suffix_after_cursor(txt, cursor_pos));
                    self->sur_guard.last_cursor = cursor_pos;
                    self->sur_guard.last_anchor = anchor_pos;
                    self->sur_guard.has_last = true;
                }
                if (g_vl.sync_armed_word && cursor_pos > 0 && cursor_pos == anchor_pos && cursor_pos <= len) {
                    const char *end = g_utf8_offset_to_pointer(txt, (glong)cursor_pos);
                    gchar *prefix = g_strndup(txt, (gsize)(end - txt));
                    g_vl.sync_armed_word(self->core.session, prefix);
                    g_free(prefix);
                }
            }
            g_object_unref(stext);
        }
    }
    nido_trace(&self->core.cfg, "FOCUS_IN client=\"%s\" purpose=%u caps=0x%x uinput=%d",
               client_id ? client_id : "", self->core.purpose, engine->client_capabilities,
               g_uinput.initialized ? 1 : 0);
    {
        char lab_ctx[64];
        if (nido_engine_lab_enabled(self, lab_ctx, sizeof(lab_ctx))) {
            char esc_cli[128];
            nido_lab_escape_str(client_id ? client_id : "", esc_cli, sizeof(esc_cli));
            nido_lab_write_event_ex(
                &g_lab_spool, false, lab_ctx, "FOCUS_IN", 0,
                "method=%s caps=0x%x purpose=%u pmode=%d uinput=%d backend=%d client=\"%s\"",
                self->core.method == VIELOTUS_INPUT_VNI ? "VNI" : "Telex",
                engine->client_capabilities,
                self->core.purpose,
                (int)self->core.active_presentation_mode,
                g_uinput.initialized ? 1 : 0,
                (int)self->core.cfg.bs_backend,
                esc_cli
            );
        }
    }
}

static void engine_focus_in(IBusEngine *engine) {
    engine_focus_in_common(NIDO_VIELOTUS_ENGINE(engine), NULL);
    IBUS_ENGINE_CLASS(nido_vielotus_engine_parent_class)->focus_in(engine);
}

static void engine_focus_in_id(IBusEngine *engine, const gchar *object_path, const gchar *client) {
    (void)object_path;
    engine_focus_in_common(NIDO_VIELOTUS_ENGINE(engine), client);
    if (IBUS_ENGINE_CLASS(nido_vielotus_engine_parent_class)->focus_in_id) {
        IBUS_ENGINE_CLASS(nido_vielotus_engine_parent_class)->focus_in_id(engine, object_path, client);
    }
}

static void engine_focus_out_common(NidoVielotusEngine *self) {
    nido_trace(&self->core.cfg, "FOCUS_OUT pend=%d qlen=%zu shadow=\"%s\"",
               self->pending_commit != NULL ? 1 : 0, self->queue.len, self->core.shadow);
    {
        char lab_ctx[64];
        if (nido_engine_lab_enabled(self, lab_ctx, sizeof(lab_ctx))) {
            char esc_sha[256];
            nido_lab_escape_str(self->core.shadow, esc_sha, sizeof(esc_sha));
            nido_lab_write_event_ex(
                &g_lab_spool, false, lab_ctx, "FOCUS_OUT", 0,
                "pend=%d qlen=%zu text=\"%s\"",
                self->pending_commit != NULL ? 1 : 0, self->queue.len, esc_sha
            );
        }
    }
    self->lab_client_id[0] = '\0';
    self->synthetic_bs_guard_until_us = 0;
    flush_pending_now(self, true);
    nido_queue_clear(&self->queue);
    self->core.active_presentation_mode = VL_PRESENTATION_AUTOMATIC;
    core_reset(&self->core);
    if (self->core.session && g_vl.clear_context) {
        g_vl.clear_context(self->core.session);
    }
    sur_cache_clear(&self->sur_cache);
    sur_guard_clear(&self->sur_guard);
    tier1_probe_clear(&self->tier1_probe);
}

static void engine_focus_out(IBusEngine *engine) {
    engine_focus_out_common(NIDO_VIELOTUS_ENGINE(engine));
    IBUS_ENGINE_CLASS(nido_vielotus_engine_parent_class)->focus_out(engine);
}

static void engine_focus_out_id(IBusEngine *engine, const gchar *object_path) {
    (void)object_path;
    engine_focus_out_common(NIDO_VIELOTUS_ENGINE(engine));
    if (IBUS_ENGINE_CLASS(nido_vielotus_engine_parent_class)->focus_out_id) {
        IBUS_ENGINE_CLASS(nido_vielotus_engine_parent_class)->focus_out_id(engine, object_path);
    }
}

static void engine_reset(IBusEngine *engine) {
    NidoVielotusEngine *self = NIDO_VIELOTUS_ENGINE(engine);
    gint64 now_us = g_get_monotonic_time();
    if (nido_should_ignore_engine_reset(
            self->pending_commit != NULL,
            self->synthetic_bs_guard_until_us,
            now_us)) {
        /* Client reacted to our own synthetic BackSpace burst (Firefox, Electron
         * NidoOffice, GTK4 Terminal) by calling reset() mid-transaction. Keep
         * pending_commit, key queue, and active syllable intact! */
        nido_trace(&self->core.cfg, "RESET_IGNORED pend=%d shadow=\"%s\"",
                   self->pending_commit != NULL ? 1 : 0, self->core.shadow);
        {
            char lab_ctx[64];
            if (nido_engine_lab_enabled(self, lab_ctx, sizeof(lab_ctx))) {
                char esc_sha[256];
                nido_lab_escape_str(self->core.shadow, esc_sha, sizeof(esc_sha));
                nido_lab_write_event_ex(
                    &g_lab_spool, false, lab_ctx, "RESET_IGN", 0,
                    "pend=%d text=\"%s\"", self->pending_commit != NULL ? 1 : 0, esc_sha
                );
            }
        }
        IBUS_ENGINE_CLASS(nido_vielotus_engine_parent_class)->reset(engine);
        return;
    }
    nido_trace(&self->core.cfg, "RESET shadow=\"%s\" tier1_failed=%d",
               self->core.shadow, self->tier1_probe.failed ? 1 : 0);
    {
        char lab_ctx[64];
        if (nido_engine_lab_enabled(self, lab_ctx, sizeof(lab_ctx))) {
            char esc_sha[256];
            nido_lab_escape_str(self->core.shadow, esc_sha, sizeof(esc_sha));
            nido_lab_write_event_ex(
                &g_lab_spool, false, lab_ctx, "RESET", 0,
                "text=\"%s\" t1f=%d", esc_sha, self->tier1_probe.failed ? 1 : 0
            );
        }
    }
    flush_pending_now(self, true);
    nido_queue_clear(&self->queue);
    core_reset(&self->core);
    sur_cache_clear(&self->sur_cache);
    /* Preserve transient_sink & tier1_probe.failed across reset() within the same
     * focus session so canvas/spreadsheet editors (Univer/NidoOffice Excel switching
     * cells) and Firefox don't keep re-failing Tier 1 or losing first-word state. */
    bool prev_transient_sink = self->sur_guard.transient_sink;
    sur_guard_clear(&self->sur_guard);
    self->sur_guard.transient_sink = prev_transient_sink;
    self->tier1_probe.probe_pending = false;
    IBUS_ENGINE_CLASS(nido_vielotus_engine_parent_class)->reset(engine);
}

static void engine_enable(IBusEngine *engine) {
    NidoVielotusEngine *self = NIDO_VIELOTUS_ENGINE(engine);
    self->engine_enabled = true;
    const char *ename = ibus_engine_get_name(engine);
    reload_user_config_if_changed(self, true, false);
    self->core.method = (ename && strstr(ename, "vni") != NULL)
        ? VIELOTUS_INPUT_VNI
        : VIELOTUS_INPUT_TELEX;
    core_apply_config(&self->core);
    if (self->core.cfg.bs_backend == NIDO_BS_AUTO ||
        self->core.cfg.bs_backend == NIDO_BS_UINPUT) {
        uinput_ensure_open(&g_uinput, &self->core.cfg);
    }
    if (save_config_key_atomic(self->config_dir, "INPUT_METHOD",
                               self->core.method == VIELOTUS_INPUT_VNI ? "vni" : "telex")) {
        gchar *cfg_path = g_build_filename(self->config_dir, "config.env", NULL);
        struct stat st;
        if (stat(cfg_path, &st) == 0) {
            record_config_stat(self, &st);
        }
        g_free(cfg_path);
    }
    build_properties(self);
    if (self->prop_list) {
        ibus_engine_register_properties(engine, self->prop_list);
    }
    if (engine->client_capabilities & IBUS_CAP_SURROUNDING_TEXT) {
        ibus_engine_get_surrounding_text(engine, NULL, NULL, NULL);
    }
    IBUS_ENGINE_CLASS(nido_vielotus_engine_parent_class)->enable(engine);
}

static void engine_disable(IBusEngine *engine) {
    NidoVielotusEngine *self = NIDO_VIELOTUS_ENGINE(engine);
    self->engine_enabled = false;
    self->synthetic_bs_guard_until_us = 0;
    flush_pending_now(self, true);
    nido_queue_clear(&self->queue);
    core_reset(&self->core);
    sur_cache_clear(&self->sur_cache);
    sur_guard_clear(&self->sur_guard);
    tier1_probe_clear(&self->tier1_probe);
    IBUS_ENGINE_CLASS(nido_vielotus_engine_parent_class)->disable(engine);
}

static void engine_set_content_type(IBusEngine *engine, guint purpose, guint hints) {
    NidoVielotusEngine *self = NIDO_VIELOTUS_ENGINE(engine);
    nido_trace(&self->core.cfg, "CONTENT_TYPE purpose=%u hints=0x%x", purpose, hints);
    self->core.purpose = purpose;
    {
        char lab_ctx[64];
        if (nido_engine_lab_enabled(self, lab_ctx, sizeof(lab_ctx))) {
            nido_lab_write_event_ex(
                &g_lab_spool, false, lab_ctx, "CONTENT", 0,
                "purpose=%u hints=0x%x", purpose, hints
            );
        }
    }
    if (purpose_requires_passthrough(purpose)) {
        self->synthetic_bs_guard_until_us = 0;
        flush_pending_now(self, false);
        nido_queue_clear(&self->queue);
        core_reset(&self->core);
        sur_cache_clear(&self->sur_cache);
        sur_guard_clear(&self->sur_guard);
        tier1_probe_clear(&self->tier1_probe);
    }
    if (IBUS_ENGINE_CLASS(nido_vielotus_engine_parent_class)->set_content_type) {
        IBUS_ENGINE_CLASS(nido_vielotus_engine_parent_class)->set_content_type(engine, purpose, hints);
    }
}

static void engine_property_activate(IBusEngine *engine, const gchar *prop_name, guint prop_state) {
    NidoVielotusEngine *self = NIDO_VIELOTUS_ENGINE(engine);
    if (!prop_name) {
        return;
    }

    if (strcmp(prop_name, "setup") == 0) {
        GError *err = NULL;
        const char *cmd = g_file_test("/usr/bin/vielotus-settings", G_FILE_TEST_IS_EXECUTABLE)
            ? "/usr/bin/vielotus-settings"
            : "vielotus-settings";
        if (!g_spawn_command_line_async(cmd, &err)) {
            if (err) {
                g_warning("nido-ibus-vielotus: failed to launch vielotus-settings: %s", err->message);
                g_error_free(err);
            }
        }
        return;
    }

    if (strncmp(prop_name, "clipboard-", 10) == 0) {
        const char *mode_arg = prop_name + 10;
        if (strcmp(mode_arg, "nfd") == 0 ||
            strcmp(mode_arg, "tcvn3") == 0 ||
            strcmp(mode_arg, "vni") == 0) {
            const char *bin = g_file_test("/usr/bin/vielotus-settings", G_FILE_TEST_IS_EXECUTABLE)
                ? "/usr/bin/vielotus-settings"
                : "vielotus-settings";
            gchar *argv_clip[4] = { (gchar *)bin, (gchar *)"--convert-clipboard", (gchar *)mode_arg, NULL };
            GError *err = NULL;
            if (!g_spawn_async(NULL, argv_clip, NULL, G_SPAWN_SEARCH_PATH, NULL, NULL, NULL, &err)) {
                if (err) {
                    g_warning("nido-ibus-vielotus: clipboard convert failed: %s", err->message);
                    g_error_free(err);
                }
            }
        }
        return;
    }

    bool checked = (prop_state == PROP_STATE_CHECKED);
    const char *env_key = NULL;
    const char *env_val = checked ? "true" : "false";
    char enabled_csv_buf[48] = {0};
    bool save_enabled_csv = false;

    if (strncmp(prop_name, "lang-", 5) == 0 && checked) {
        int new_lid = vl_typing_lang_to_id(prop_name + 5);
        uint32_t prev_mask = self->core.cfg.enabled_languages_mask;
        self->core.cfg.typing_lang = new_lid;
        self->core.cfg.enabled_languages_mask |= (1u << (uint32_t)new_lid);
        if (self->core.cfg.enabled_languages_mask != prev_mask) {
            vl_format_enabled_languages_csv(
                self->core.cfg.enabled_languages_mask,
                enabled_csv_buf,
                sizeof(enabled_csv_buf)
            );
            save_enabled_csv = true;
        }
        flush_pending_now(self, true);
        nido_queue_clear(&self->queue);
        core_reset(&self->core);
        env_key = "TYPING_LANGUAGE";
        env_val = vl_typing_lang_code(new_lid);
    } else if (strcmp(prop_name, "latin-auto-accent") == 0) {
        self->core.cfg.latin_auto_accent = checked;
        env_key = "LATIN_AUTO_ACCENT";
    } else if (strcmp(prop_name, "im-telex") == 0 && checked) {
        self->core.method = VIELOTUS_INPUT_TELEX;
        env_key = "INPUT_METHOD";
        env_val = "telex";
    } else if (strcmp(prop_name, "im-vni") == 0 && checked) {
        self->core.method = VIELOTUS_INPUT_VNI;
        env_key = "INPUT_METHOD";
        env_val = "vni";
    } else if (strcmp(prop_name, "grammar-flex") == 0) {
        self->core.cfg.grammar_profile = checked ? VIELOTUS_GRAMMAR_SEN_FLEX : VIELOTUS_GRAMMAR_CLASSIC;
        env_key = "GRAMMAR_PROFILE";
        env_val = checked ? "sen_flex" : "classic";
    } else if (strcmp(prop_name, "smart-bilingual") == 0) {
        self->core.cfg.smart_bilingual = checked;
        env_key = "SMART_BILINGUAL";
    } else if (strcmp(prop_name, "modern-orthography") == 0) {
        self->core.cfg.modern_orthography = checked;
        env_key = "MODERN_ORTHOGRAPHY";
    } else if (strcmp(prop_name, "quick-telex") == 0) {
        self->core.cfg.quick_telex = checked;
        env_key = "QUICK_TELEX";
    } else if (strcmp(prop_name, "extended-telex-w") == 0) {
        self->core.cfg.extended_telex_w = checked;
        env_key = "EXTENDED_TELEX_W";
    } else if (strcmp(prop_name, "relaxed-coda") == 0) {
        self->core.cfg.relaxed_coda = checked;
        env_key = "RELAXED_CODA";
    } else if (strcmp(prop_name, "macro-enabled") == 0) {
        self->core.cfg.macro_enabled = checked;
        env_key = "MACRO_ENABLED";
    } else if (strcmp(prop_name, "developer-mode") == 0) {
        self->core.cfg.developer_mode = checked;
        env_key = "DEVELOPER_MODE";
    }

    if (env_key) {
        core_apply_config(&self->core);
        sync_properties_ui(self);
        bool saved = save_config_key_atomic(self->config_dir, env_key, env_val);
        if (save_enabled_csv && enabled_csv_buf[0] != '\0') {
            saved |= save_config_key_atomic(self->config_dir, "ENABLED_LANGUAGES", enabled_csv_buf);
        }
        if (saved) {
            gchar *cfg_path = g_build_filename(self->config_dir, "config.env", NULL);
            struct stat st;
            if (stat(cfg_path, &st) == 0) {
                record_config_stat(self, &st);
            }
            g_free(cfg_path);
        }
    }
}

static GObject *engine_constructor(
    GType type,
    guint n_construct_params,
    GObjectConstructParam *construct_params
) {
#if IBUS_CHECK_VERSION(1, 5, 27)
    for (guint i = 0; i < n_construct_params; i++) {
        if (construct_params[i].pspec &&
            g_strcmp0(construct_params[i].pspec->name, "has-focus-id") == 0) {
            g_value_set_boolean(construct_params[i].value, TRUE);
        }
    }
#endif
    GObject *obj = G_OBJECT_CLASS(nido_vielotus_engine_parent_class)->constructor(
        type, n_construct_params, construct_params
    );
    NidoVielotusEngine *self = NIDO_VIELOTUS_ENGINE(obj);
    const char *ename = ibus_engine_get_name(IBUS_ENGINE(self));
    self->core.method = (ename && strstr(ename, "vni") != NULL)
        ? VIELOTUS_INPUT_VNI
        : VIELOTUS_INPUT_TELEX;
    reload_user_config_if_changed(self, true, false);
    build_properties(self);
    return obj;
}

static void engine_finalize(GObject *obj) {
    NidoVielotusEngine *self = NIDO_VIELOTUS_ENGINE(obj);
    self->synthetic_bs_guard_until_us = 0;
    flush_pending_now(self, false);
    nido_queue_clear(&self->queue);
    sur_cache_clear(&self->sur_cache);
    sur_guard_clear(&self->sur_guard);
    tier1_probe_clear(&self->tier1_probe);
    if (self->core.session) {
        g_vl.destroy_session(self->core.session);
        self->core.session = NULL;
    }
    if (self->config_dir_monitor) {
        if (self->config_dir_monitor_sig != 0) {
            g_signal_handler_disconnect(self->config_dir_monitor, self->config_dir_monitor_sig);
            self->config_dir_monitor_sig = 0;
        }
        g_file_monitor_cancel(self->config_dir_monitor);
        g_object_unref(self->config_dir_monitor);
        self->config_dir_monitor = NULL;
    }
    if (self->prop_list) {
        g_object_unref(self->prop_list);
        self->prop_list = NULL;
    }
    g_free(self->config_dir);
    self->config_dir = NULL;
    G_OBJECT_CLASS(nido_vielotus_engine_parent_class)->finalize(obj);
}

static void nido_vielotus_engine_init(NidoVielotusEngine *self) {
    memset(&self->core, 0, sizeof(self->core));
    memset(&self->sur_cache, 0, sizeof(self->sur_cache));
    memset(&self->sur_guard, 0, sizeof(self->sur_guard));
    memset(&self->tier1_probe, 0, sizeof(self->tier1_probe));
    memset(&self->queue, 0, sizeof(self->queue));
    self->lab_client_id[0] = '\0';
    vl_presentation_rules_init(&self->presentation_rules);
    nido_config_defaults(&self->core.cfg);
    self->core.method = VIELOTUS_INPUT_TELEX;
    self->core.purpose = IBUS_INPUT_PURPOSE_FREE_FORM;
    self->core.active_presentation_mode = VL_PRESENTATION_AUTOMATIC;
    self->core.session = g_vl.create_session();
    self->config_dir = get_vielotus_config_dir();
    start_config_dir_monitor(self);
    build_properties(self);
}

static void nido_vielotus_engine_class_init(NidoVielotusEngineClass *klass) {
    GObjectClass *obj_class = G_OBJECT_CLASS(klass);
    IBusEngineClass *eng_class = IBUS_ENGINE_CLASS(klass);

    obj_class->constructor = engine_constructor;
    obj_class->finalize = engine_finalize;

    eng_class->process_key_event = engine_process_key_event;
    eng_class->focus_in = engine_focus_in;
    eng_class->focus_in_id = engine_focus_in_id;
    eng_class->focus_out = engine_focus_out;
    eng_class->focus_out_id = engine_focus_out_id;
    eng_class->reset = engine_reset;
    eng_class->enable = engine_enable;
    eng_class->disable = engine_disable;
    eng_class->set_content_type = engine_set_content_type;
    eng_class->set_surrounding_text = engine_set_surrounding_text;
    eng_class->property_activate = engine_property_activate;
}

/* ============================================================================
 * Headless --self-test Suite (Zero Display / Zero IBus Daemon Required)
 * ============================================================================ */

typedef struct {
    GString *buf;
    int total_backspaces;
    int total_commits;
    int tier1_verified_hits;
    int tier1_mismatches;
} TestScreen;

static void test_screen_delete_chars(GString *buf, int n) {
    while (n > 0 && buf->len > 0) {
        const char *end = buf->str + buf->len;
        const char *prev = g_utf8_find_prev_char(buf->str, end);
        if (!prev) {
            g_string_truncate(buf, 0);
            break;
        }
        g_string_truncate(buf, (gsize)(prev - buf->str));
        n--;
    }
}

static void test_sink_commit(void *ctx, const char *utf8) {
    TestScreen *sc = (TestScreen *)ctx;
    if (utf8 && *utf8) {
        g_string_append(sc->buf, utf8);
        sc->total_commits++;
    }
}

static void test_sink_delete_and_commit(void *ctx, int bs, const char *utf8, const char *prev_shadow) {
    TestScreen *sc = (TestScreen *)ctx;
    if (bs > 0) {
        guint cursor_pos = (guint)utf8_codepoint_len(sc->buf->str);
        if (prev_shadow && *prev_shadow &&
            surrounding_matches_tail(sc->buf->str, cursor_pos, prev_shadow, bs)) {
            sc->tier1_verified_hits++;
        } else {
            sc->tier1_mismatches++;
        }
        test_screen_delete_chars(sc->buf, bs);
        sc->total_backspaces += bs;
    }
    if (utf8 && *utf8) {
        g_string_append(sc->buf, utf8);
        sc->total_commits++;
    }
}

static bool test_type_sequence(
    NidoCoreState *st,
    const char *seq,
    const char *expected,
    const char *label,
    int *out_bs_count
) {
    TestScreen sc = {
        .buf = g_string_new(NULL),
        .total_backspaces = 0,
        .total_commits = 0,
        .tier1_verified_hits = 0,
        .tier1_mismatches = 0,
    };
    const NidoSink sink = {
        .commit_text = test_sink_commit,
        .delete_and_commit = test_sink_delete_and_commit,
    };

    core_reset(st);
    for (const char *p = seq; *p; p++) {
        unsigned char c = (unsigned char)*p;
        guint keyval = (c == '\b') ? IBUS_KEY_BackSpace : (c == '\n') ? IBUS_KEY_Return : (guint)c;
        bool consumed = core_process_key_press(st, keyval, 0, &sink, &sc, false);
        if (!consumed) {
            if (keyval == IBUS_KEY_BackSpace) {
                test_screen_delete_chars(sc.buf, 1);
            } else if (keyval == IBUS_KEY_Return) {
                g_string_append_c(sc.buf, '\n');
            } else {
                g_string_append_c(sc.buf, (char)c);
            }
        }
    }

    bool ok = (strcmp(sc.buf->str, expected) == 0) && (sc.tier1_mismatches == 0);
    if (!ok) {
        fprintf(stderr, "[FAIL] %s: expected \"%s\", got \"%s\" (tier1_mismatches=%d)\n",
                label, expected, sc.buf->str, sc.tier1_mismatches);
    }
    if (out_bs_count) {
        *out_bs_count = sc.total_backspaces;
    }
    g_string_free(sc.buf, TRUE);
    return ok;
}

static int run_self_test(const char *capi_path) {
    if (!vielotus_api_load(capi_path)) {
        fprintf(stderr, "[FAIL] Could not load libVieLotusCAPI.so.0\n");
        return 1;
    }

    const char *ver = g_vl.get_version ? g_vl.get_version() : "unknown";
    int bs = 0;
    const char *ins = NULL;

    /* 1. LCP UTF-8 minimal diff checks */
    compute_utf8_lcp_diff("Việt", "Việt", &bs, &ins);
    if (bs != 0 || strcmp(ins, "") != 0) {
        fprintf(stderr, "[FAIL] LCP identical mismatch: bs=%d ins=%s\n", bs, ins);
        return 1;
    }
    compute_utf8_lcp_diff("tét", "test", &bs, &ins);
    if (bs != 2 || strcmp(ins, "est") != 0) {
        fprintf(stderr, "[FAIL] LCP Smart Bilingual mismatch: bs=%d ins=%s\n", bs, ins);
        return 1;
    }
    compute_utf8_lcp_diff("chao", "chào", &bs, &ins);
    if (bs != 2 || strcmp(ins, "ào") != 0) {
        fprintf(stderr, "[FAIL] LCP tone mismatch: bs=%d ins=%s\n", bs, ins);
        return 1;
    }

    /* 2. Surrounding-text suffix guard & UI language resolution */
    if (!surrounding_matches_tail("Xin chao", 8, "chao", 2) ||
        surrounding_matches_tail("Xin chao", 4, "chao", 2)) {
        fprintf(stderr, "[FAIL] surrounding_matches_tail check failed\n");
        return 1;
    }
    if (vl_ui_is_english("vi") || !vl_ui_is_english("en")) {
        fprintf(stderr, "[FAIL] vl_ui_is_english explicit override failed\n");
        return 1;
    }

    /* 3. PresentationRules (typing-modes.yml) glob matcher */
    VlPresentationRules rules;
    vl_presentation_rules_init(&rules);
    vl_presentation_rules_parse_text(&rules,
        "# Test rules\n"
        "*remmina*: passthrough\n"
        "org.mozilla.*: directReplacement\n"
        "code: passthrough\n"
    );
    if (vl_presentation_rules_resolve(&rules, "gtk-im:org.remmina.Remmina") != VL_PRESENTATION_PASSTHROUGH ||
        vl_presentation_rules_resolve(&rules, "org.mozilla.firefox") != VL_PRESENTATION_DIRECT_REPLACEMENT ||
        vl_presentation_rules_resolve(&rules, "nautilus") != VL_PRESENTATION_AUTOMATIC) {
        fprintf(stderr, "[FAIL] typing-modes.yml PresentationRules check failed\n");
        return 1;
    }

    /* 4. Config parser + atomic writer round-trip preserving unknown keys + UI_LANGUAGE + INPUT_METHOD */
    char tmp_dir[] = "/tmp/nido-ime-test-XXXXXX";
    if (!mkdtemp(tmp_dir)) {
        fprintf(stderr, "[FAIL] mkdtemp failed\n");
        return 1;
    }
    gchar *cfg_file = g_build_filename(tmp_dir, "config.env", NULL);
    const char *seed_cfg =
        "# Sen Viet config\n"
        "INPUT_METHOD=telex\n"
        "SMART_BILINGUAL=true\n"
        "UI_LANGUAGE=en\n"
        "CUSTOM_UPSTREAM_KEY=preserve_me\n"
        "NIDO_BS_BACKEND=forward\n"
        "NIDO_BS_DELAY_US=6000\n";
    g_file_set_contents(cfg_file, seed_cfg, -1, NULL);
    if (!save_config_key_atomic(tmp_dir, "MACRO_ENABLED", "true") ||
        !save_config_key_atomic(tmp_dir, "SMART_BILINGUAL", "false") ||
        !save_config_key_atomic(tmp_dir, "INPUT_METHOD", "vni")) {
        fprintf(stderr, "[FAIL] save_config_key_atomic failed\n");
        return 1;
    }
    gchar *saved_cfg = NULL;
    g_file_get_contents(cfg_file, &saved_cfg, NULL, NULL);
    NidoConfig parsed_cfg;
    parse_config_env_text(saved_cfg, &parsed_cfg);
    bool cfg_ok = saved_cfg &&
                  strstr(saved_cfg, "CUSTOM_UPSTREAM_KEY=preserve_me") != NULL &&
                  parsed_cfg.has_input_method &&
                  parsed_cfg.config_method == VIELOTUS_INPUT_VNI &&
                  strcmp(parsed_cfg.ui_language, "en") == 0 &&
                  parsed_cfg.macro_enabled == true &&
                  parsed_cfg.smart_bilingual == false &&
                  parsed_cfg.bs_backend == NIDO_BS_FORWARD &&
                  parsed_cfg.bs_delay_us == 6000u;
    g_free(saved_cfg);
    unlink(cfg_file);
    g_free(cfg_file);
    rmdir(tmp_dir);
    if (!cfg_ok) {
        fprintf(stderr, "[FAIL] config.env atomic round-trip check failed\n");
        return 1;
    }

    /* 5. Live libVieLotusCAPI zero-underline typing verification */
    NidoCoreState st;
    memset(&st, 0, sizeof(st));
    nido_config_defaults(&st.cfg);
    st.method = VIELOTUS_INPUT_TELEX;
    st.purpose = IBUS_INPUT_PURPOSE_FREE_FORM;
    st.active_presentation_mode = VL_PRESENTATION_AUTOMATIC;
    st.session = g_vl.create_session();
    core_apply_config(&st);

    bool ok = true;
    int synth_bs = 0;
    ok &= test_type_sequence(&st, "Xin chaof Vieejt Nam ", "Xin chào Việt Nam ", "Telex basic", &synth_bs);
    ok &= test_type_sequence(&st, "tieengs Vieejt nguwowif ddooij ", "tiếng Việt người đội ", "Telex complex", NULL);
    ok &= test_type_sequence(&st, "world server windows test ", "world server windows test ", "Smart Bilingual", NULL);
    ok &= test_type_sequence(&st, "arm64 he has been ", "arm64 he has been ", "v2.0.11 Smart Bilingual arm64/been", NULL);
    ok &= test_type_sequence(&st, "eees ", "ees ", "Undo diacritic", NULL);
    ok &= test_type_sequence(&st, "Vieej\bt ", "Vit ", "Mid-word BackSpace", NULL);
    ok &= test_type_sequence(&st, "chaof, ", "chào, ", "Punctuation commit", NULL);

    /* Post-commit BackSpace rehydration (Space -> BS -> BS -> edit tone/vowel) */
    ok &= test_type_sequence(&st, "dduocwj \b\b\br ", "đử ", "Post-commit BS rehydrate tone", NULL);
    ok &= test_type_sequence(&st, "dduocwj \b\b\b\bucj ", "đục ", "Post-commit BS rehydrate vowel", NULL);
    ok &= test_type_sequence(&st, "toanf \b\b ", "toà ", "Post-commit BS rehydrate coda", NULL);

    /* Zero-underline mid-word & existing-word surrounding adoption (fixes Lỗi 4) */
    {
        gint del_off = 0;
        guint del_len = 0;
        gchar *commit_txt = NULL;

        /* 5a. Mid-word edit: `gõ thử đư|c` (cursor=9) + `r` -> delete -1, len 1, commit `ử` (`gõ thử đử|c`) */
        core_reset(&st);
        if (!core_try_adopt_surrounding_modifier(&st, 'r', "gõ thử đưc", 9, 9, &del_off, &del_len, &commit_txt) ||
            del_off != -1 || del_len != 1 || !commit_txt || strcmp(commit_txt, "ử") != 0 ||
            strcmp(st.shadow, "đử") != 0) {
            fprintf(stderr, "[FAIL] Mid-word surrounding adoption (đư|c + r -> đử|c) failed: off=%d len=%u txt=%s shadow=%s\n",
                    del_off, del_len, commit_txt ? commit_txt : "(null)", st.shadow);
            ok = false;
        }
        g_free(commit_txt);
        commit_txt = NULL;

        /* 5b. End-of-word edit: `chao|` (cursor=4) + `f` -> delete -2, len 2, commit `ào` (`chào|`) */
        core_reset(&st);
        if (!core_try_adopt_surrounding_modifier(&st, 'f', "chao", 4, 4, &del_off, &del_len, &commit_txt) ||
            del_off != -2 || del_len != 2 || !commit_txt || strcmp(commit_txt, "ào") != 0) {
            fprintf(stderr, "[FAIL] End-of-word surrounding adoption (chao| + f -> chào|) failed\n");
            ok = false;
        }
        g_free(commit_txt);
        commit_txt = NULL;

        /* 5c. Plain English safety: `hello|` (cursor=5) + `s` must NOT adopt */
        core_reset(&st);
        if (core_try_adopt_surrounding_modifier(&st, 's', "hello", 5, 5, &del_off, &del_len, &commit_txt)) {
            fprintf(stderr, "[FAIL] English word 'hello' + 's' falsely adopted as Vietnamese!\n");
            g_free(commit_txt);
            ok = false;
        }
    }

    /* Surrounding-text cursor-jump / mouse-click guard regression checks */
    {
        NidoSurGuard sg;
        memset(&sg, 0, sizeof(sg));

        core_reset(&st);
        core_set_shadow(&st, "ụ");
        sg.expect_updates = true;
        if (sur_guard_on_update(&sg, &st, "gõ thử đục", 9, 9, false, 10000) || sg.expect_updates) {
            fprintf(stderr, "[FAIL] sur_guard failed on matching commit\n");
            ok = false;
        }
        if (!sur_guard_on_update(&sg, &st, "gõ thử đục", 10, 10, false, 20000) || st.shadow[0] != '\0') {
            fprintf(stderr, "[FAIL] sur_guard failed to reset on mouse click cursor move (9 -> 10)\n");
            ok = false;
        }

        sur_guard_clear(&sg);
        core_reset(&st);
        core_set_shadow(&st, "đươc");
        sg.expect_updates = true;
        if (sur_guard_on_update(&sg, &st, "gõ thử đươc", 8, 8, false, 10000) || st.shadow[0] == '\0') {
            fprintf(stderr, "[FAIL] sur_guard falsely reset on GTK phase-1 insert-text\n");
            ok = false;
        }
        if (sur_guard_on_update(&sg, &st, "gõ thử đươc", 11, 11, false, 15000) || strcmp(st.shadow, "đươc") != 0 || sg.expect_updates) {
            fprintf(stderr, "[FAIL] sur_guard falsely reset on GTK phase-2 cursor advance (8 -> 11)\n");
            ok = false;
        }
        if (!sur_guard_on_update(&sg, &st, "Hello world", 5, 5, false, 30000) || st.shadow[0] != '\0') {
            fprintf(stderr, "[FAIL] sur_guard failed to reset on cross-paragraph click\n");
            ok = false;
        }

        sur_guard_clear(&sg);
        core_reset(&st);
        core_set_shadow(&st, "goo");
        sg.expect_updates = true;
        if (sur_guard_on_update(&sg, &st, "google.com", 3, 10, false, 10000) || strcmp(st.shadow, "goo") != 0) {
            fprintf(stderr, "[FAIL] sur_guard falsely reset URL-bar autocomplete selection\n");
            ok = false;
        }

        sur_guard_clear(&sg);
        core_reset(&st);
        core_arm_post_commit(&st, "được");
        sg.expect_updates = true;
        if (sur_guard_on_update(&sg, &st, "gõ thử được ", 12, 12, false, 10000) || st.post_commit_state != 1) {
            fprintf(stderr, "[FAIL] sur_guard falsely cleared post_commit_state on matching space\n");
            ok = false;
        }
        if (!sur_guard_before_key(&sg, &st, IBUS_KEY_BackSpace, "hello ", 6, 6, 500000) || st.post_commit_state != 0) {
            fprintf(stderr, "[FAIL] sur_guard_before_key failed to disarm stale post-commit BackSpace\n");
            ok = false;
        }
        sur_guard_clear(&sg);

        /* 5d. Canvas/Excel empty surrounding_text must NEVER reset unverified clients */
        core_reset(&st);
        sg.last_text = g_strdup("");
        sg.last_cursor = 0;
        sg.last_anchor = 0;
        sg.has_last = true;
        core_set_shadow(&st, "tie");
        sg.expect_updates = true;
        sg.last_key_time_us = 1000;
        if (sur_guard_on_update(&sg, &st, "", 0, 0, false, 20000) || strcmp(st.shadow, "tie") != 0) {
            fprintf(stderr, "[FAIL] sur_guard_on_update falsely reset unverified Excel/canvas client\n");
            ok = false;
        }
        if (sur_guard_before_key(&sg, &st, 'e', "", 0, 0, 600000) || strcmp(st.shadow, "tie") != 0) {
            fprintf(stderr, "[FAIL] sur_guard_before_key falsely reset unverified Excel/canvas client after grace\n");
            ok = false;
        }
        sur_guard_clear(&sg);
    }

    /* Wayland zwp_text_input_v3 coalesced single-commit batching, deferred Return,
     * self-induced reset guard, and Tier-1 broken-client detection checks (v0.2.3) */
    {
        NidoKeyQueue q;
        NidoDrainResult dr;
        NidoDrainResult dr2;
        TestScreen dummy_sc = { .buf = g_string_new(NULL) };
        const NidoSink dummy_sink = { .commit_text = test_sink_commit, .delete_and_commit = test_sink_delete_and_commit };

        /* 6a. Fast queued `tieengs ` coalesces into ONE commit `"ếng "` with 0 extra BS */
        core_reset(&st);
        nido_queue_clear(&q);
        const char *prefix_tiee = "tiee";
        for (const char *p = prefix_tiee; *p; p++) {
            core_process_key_press(&st, (guint)(unsigned char)*p, 0, &dummy_sink, &dummy_sc, false);
        }
        nido_queue_push(&q, 'n', 0, 0);
        nido_queue_push(&q, 'g', 0, 0);
        nido_queue_push(&q, 's', 0, 0);
        nido_queue_push(&q, ' ', 0, 0);
        nido_drain_batch_step(&st, &q, "ê", &dr);
        if (strcmp(dr.commit_out->str, "ếng ") != 0 ||
            dr.has_reschedule_bs || dr.has_forward_key || dr.need_post_commit_tick || q.len != 0) {
            fprintf(stderr, "[FAIL] Wayland coalesced drain (tieengs ): got \"%s\" resched=%d fwd=%d tick=%d qlen=%zu\n",
                    dr.commit_out->str, dr.has_reschedule_bs, dr.has_forward_key, dr.need_post_commit_tick, q.len);
            ok = false;
        }
        drain_result_clear(&dr);

        /* 6b. Queued `t` + Return after `"ệ"` commits `"ệt"` first and defers Return to tick 2 */
        core_reset(&st);
        nido_queue_clear(&q);
        const char *prefix_vieej = "Vieej";
        for (const char *p = prefix_vieej; *p; p++) {
            core_process_key_press(&st, (guint)(unsigned char)*p, 0, &dummy_sink, &dummy_sc, false);
        }
        nido_queue_push(&q, 't', 0, 0);
        nido_queue_push(&q, IBUS_KEY_Return, 28, 0);
        nido_drain_batch_step(&st, &q, "ệ", &dr);
        if (strcmp(dr.commit_out->str, "ệt") != 0 ||
            dr.has_forward_key || !dr.need_post_commit_tick || q.len != 1) {
            fprintf(stderr, "[FAIL] Deferred Return tick-1 failed: got \"%s\" fwd=%d tick=%d qlen=%zu\n",
                    dr.commit_out->str, dr.has_forward_key, dr.need_post_commit_tick, q.len);
            ok = false;
        }
        drain_result_clear(&dr);
        nido_drain_batch_step(&st, &q, "", &dr2);
        if (dr2.commit_out->len != 0 || !dr2.has_forward_key ||
            dr2.forward_key.keyval != IBUS_KEY_Return || q.len != 0) {
            fprintf(stderr, "[FAIL] Deferred Return tick-2 failed: len=%zu fwd=%d kv=0x%x qlen=%zu\n",
                    dr2.commit_out->len, dr2.has_forward_key, dr2.forward_key.keyval, q.len);
            ok = false;
        }
        drain_result_clear(&dr2);

        /* 6c. Queued edit exceeding RAM batch reschedules only net screen backspaces */
        core_reset(&st);
        nido_queue_clear(&q);
        const char *prefix_chao = "chao";
        for (const char *p = prefix_chao; *p; p++) {
            core_process_key_press(&st, (guint)(unsigned char)*p, 0, &dummy_sink, &dummy_sc, false);
        }
        nido_queue_push(&q, 'f', 0, 0);
        nido_drain_batch_step(&st, &q, "", &dr);
        if (!dr.has_reschedule_bs || dr.reschedule_bs != 2 ||
            !dr.reschedule_text || strcmp(dr.reschedule_text, "ào") != 0) {
            fprintf(stderr, "[FAIL] Drain reschedule net-BS check failed: resched=%d bs=%d txt=%s\n",
                    dr.has_reschedule_bs, dr.reschedule_bs, dr.reschedule_text ? dr.reschedule_text : "(null)");
            ok = false;
        }
        drain_result_clear(&dr);
        g_string_free(dummy_sc.buf, TRUE);

        /* 6d. Self-induced engine_reset() guard */
        if (!nido_should_ignore_engine_reset(true, 0, 1000) ||
            !nido_should_ignore_engine_reset(false, 50000, 30000) ||
            nido_should_ignore_engine_reset(false, 50000, 60000)) {
            fprintf(stderr, "[FAIL] Self-induced engine_reset() guard check failed\n");
            ok = false;
        }

        /* 6e. Tier-1 self-verifying delete_surrounding_text probe + auto-heal signal */
        NidoTier1Probe tp;
        bool needs_heal = false;
        tier1_probe_clear(&tp);
        tier1_probe_arm(&tp, "tie", 1, "ê", "tiê", 1000, 10);
        if (tier1_probe_observe(&tp, "ti", 2, 2, 2000, 11, &needs_heal) || tp.failed || !tp.probe_pending || needs_heal) {
            fprintf(stderr, "[FAIL] Tier-1 probe falsely failed on GTK phase-1 delete\n");
            ok = false;
        }
        if (tier1_probe_observe(&tp, "tiê", 3, 3, 2500, 12, &needs_heal) || tp.failed || tp.probe_pending || needs_heal) {
            fprintf(stderr, "[FAIL] Tier-1 probe failed to accept GTK phase-2 commit\n");
            ok = false;
        }
        tier1_probe_arm(&tp, "go", 1, "õ", "gõ", 2000, 12);
        if (!tier1_probe_observe(&tp, "goõ", 3, 3, 3000, 13, &needs_heal) || !tp.failed || !needs_heal ||
            tp.orig_bs != 1 || strcmp(tp.inserted, "õ") != 0) {
            fprintf(stderr, "[FAIL] Tier-1 probe failed to flag & arm auto-heal for Firefox goõ\n");
            ok = false;
        }
        tier1_probe_clear(&tp);
        tier1_probe_arm(&tp, "tie", 1, "ê", "tiê", 3000, 13);
        if (!tier1_probe_observe(&tp, "tie", 2, 3, 4000, 14, &needs_heal) || !tp.failed || needs_heal) {
            fprintf(stderr, "[FAIL] Tier-1 probe failed to flag Mozilla #1832876 unexpected selection\n");
            ok = false;
        }

        /* 6f. GTK3/Firefox hidden URL-bar autocomplete detection vs normal mid-text editing (v0.2.4) */
        {
            NidoSurGuard sg;
            memset(&sg, 0, sizeof(sg));
            core_reset(&st);
            sg.last_text = g_strdup("");
            sg.last_suffix = g_strdup("");
            sg.has_last = true;
            core_set_shadow(&st, "g");
            sg.expect_updates = true;
            /* Firefox GTK3 lies anchor==cursor==1 while autocompleting "google.com" */
            sur_guard_on_update(&sg, &st, "google.com", 1, 1, false, 10000);
            if (!sg.autocomplete_suspected ||
                !sur_guard_needs_space_clear(&sg, "google.com", 2, 2, "go", 1)) {
                fprintf(stderr, "[FAIL] Hidden GTK3/Firefox URL-bar autocomplete not detected\n");
                ok = false;
            }
            /* Once cursor reaches end (no trailing text), autocomplete flag clears */
            core_set_shadow(&st, "gõ");
            sur_guard_on_update(&sg, &st, "gõ", 2, 2, false, 20000);
            if (sg.autocomplete_suspected ||
                sur_guard_needs_space_clear(&sg, "gõ", 2, 2, "gõ", 1)) {
                fprintf(stderr, "[FAIL] Autocomplete flag failed to clear at end-of-line\n");
                ok = false;
            }
            /* Explicit selection (Chromium/GTK4 URL bar) triggers Space-Clear */
            if (!sur_guard_needs_space_clear(&sg, "google.com", 2, 10, "go", 1)) {
                fprintf(stderr, "[FAIL] Explicit selection failed to trigger Space-Clear\n");
                ok = false;
            }
            sur_guard_clear(&sg);

            /* Normal mid-text editing ("hello |world" -> "hello go|world") must NOT trigger Space-Clear */
            core_reset(&st);
            sg.last_text = g_strdup("hello world");
            sg.last_suffix = g_strdup("world");
            sg.last_cursor = 6;
            sg.last_anchor = 6;
            sg.has_last = true;
            core_set_shadow(&st, "go");
            sg.expect_updates = true;
            sur_guard_on_update(&sg, &st, "hello goworld", 8, 8, false, 10000);
            if (sg.autocomplete_suspected ||
                sur_guard_needs_space_clear(&sg, "hello goworld", 8, 8, "go", 1)) {
                fprintf(stderr, "[FAIL] Normal mid-text editing falsely triggered Space-Clear\n");
                ok = false;
            }
            /* IDE auto-closed bracket ("(go|)") must NOT trigger Space-Clear */
            sur_guard_clear(&sg);
            sg.last_text = g_strdup("");
            sg.last_suffix = g_strdup("");
            sg.has_last = true;
            core_set_shadow(&st, "go");
            sur_guard_on_update(&sg, &st, "(go)", 3, 3, false, 10000);
            if (sg.autocomplete_suspected ||
                sur_guard_needs_space_clear(&sg, "(go)", 3, 3, "go", 1)) {
                fprintf(stderr, "[FAIL] IDE auto-closed bracket falsely triggered Space-Clear\n");
                ok = false;
            }
            sur_guard_clear(&sg);
        }

        /* 6g. Pre-BS settle & Multi-BS delay math (v0.2.4) */
        if (nido_compute_pre_bs_wait_ms(100000, 110000, false) != 20u ||
            nido_compute_pre_bs_wait_ms(100000, 135000, false) != 0u ||
            nido_compute_pre_bs_wait_ms(0, 100000, true) != NIDO_SPACE_CLEAR_SETTLE_MS ||
            nido_compute_post_bs_delay_ms(22000u, 1) != 22u ||
            nido_compute_post_bs_delay_ms(22000u, 3) != 34u ||
            nido_compute_post_bs_delay_ms(22000u, 20) != 100u) {
            fprintf(stderr, "[FAIL] Pre-BS / Multi-BS delay calculation mismatch\n");
            ok = false;
        }

        /* 6h. Trailing-char Tier-1 failure detection, stale TTL expiry & post-reset Space-Clear (v0.2.5) */
        tier1_probe_clear(&tp);
        tier1_probe_arm(&tp, "go", 1, "õ", "gõ", 10000, 20);
        if (!tier1_probe_observe(&tp, "goõ ", 4, 4, 20000, 21, &needs_heal) ||
            !tp.failed || tp.probe_pending || needs_heal) {
            fprintf(stderr, "[FAIL] Tier-1 trailing-space failure (goõ ) failed\n");
            ok = false;
        }
        tier1_probe_clear(&tp);
        tier1_probe_arm(&tp, "go", 1, "õ", "gõ", 10000, 21);
        if (tier1_probe_observe(&tp, "goõ", 3, 3, 10000 + NIDO_TIER1_PROBE_TTL_US + 1, 22, &needs_heal) ||
            tp.failed || tp.probe_pending || needs_heal) {
            fprintf(stderr, "[FAIL] Tier-1 stale probe expiry failed\n");
            ok = false;
        }
        {
            NidoSurGuard sg_reset;
            memset(&sg_reset, 0, sizeof(sg_reset));
            if (!sur_guard_needs_space_clear(&sg_reset, "google.com", 2, 2, "go", 1)) {
                fprintf(stderr, "[FAIL] Post-reset URL-bar autocomplete (go|ogle.com) did not trigger Space-Clear\n");
                ok = false;
            }
            if (sur_guard_needs_space_clear(&sg_reset, "hello goworld", 8, 8, "go", 1)) {
                fprintf(stderr, "[FAIL] Post-reset mid-text (hello go|world) falsely triggered Space-Clear\n");
                ok = false;
            }
        }

        /* 6i. Regression for libibus anchor cache desync (`gõ đuoc` + `j` + fast `w` -> `gõ được`),
         *     NidoSurCache monotonic seq, and /dev/uinput barrier + keycode helpers (v0.2.6) */
        {
            NidoSurCache sc_cache;
            memset(&sc_cache, 0, sizeof(sc_cache));
            sur_cache_set(&sc_cache, "gõ đuoc", 7, 7);
            if (!sc_cache.valid || sc_cache.seq != 1 || strcmp(sc_cache.text, "gõ đuoc") != 0) {
                fprintf(stderr, "[FAIL] NidoSurCache initial set failed\n");
                ok = false;
            }
            tier1_probe_clear(&tp);
            tier1_probe_arm(&tp, "đuoc", 2, "ọc", "đuọc", 50000, sc_cache.seq);
            /* Same-seq pre-echo observation (even with bogus cursor!=anchor) must NEVER trip Tier 1 */
            if (tier1_probe_observe(&tp, "gõ đu", 5, 7, 51000, sc_cache.seq, &needs_heal) ||
                tp.failed || !tp.probe_pending) {
                fprintf(stderr, "[FAIL] Tier-1 probe tripped on stale same-seq snapshot\n");
                ok = false;
            }
            /* Real GTK3 phase-1 client update (cursor==anchor==5) must NOT trip Tier 1 or reset core */
            sur_cache_set(&sc_cache, "gõ đu", 5, 5);
            if (tier1_probe_observe(&tp, sc_cache.text, sc_cache.cursor_pos, sc_cache.anchor_pos, 52000, sc_cache.seq, &needs_heal) ||
                tp.failed || !tp.probe_pending) {
                fprintf(stderr, "[FAIL] Tier-1 probe tripped on GTK3 phase-1 delete (gõ đu)\n");
                ok = false;
            }
            NidoSurGuard sg_fast;
            memset(&sg_fast, 0, sizeof(sg_fast));
            TestScreen sc_fast = { .buf = g_string_new("gõ ") };
            const NidoSink fast_sink = { .commit_text = test_sink_commit, .delete_and_commit = test_sink_delete_and_commit };
            core_reset(&st);
            const char *dduocj = "dduocj";
            for (const char *p = dduocj; *p; p++) {
                bool c = core_process_key_press(&st, (guint)(unsigned char)*p, 0, &fast_sink, &sc_fast, false);
                if (!c) {
                    g_string_append_c(sc_fast.buf, *p);
                }
            }
            sg_fast.client_echo_verified = true;
            sg_fast.has_last = true;
            sg_fast.last_text = g_strdup("gõ đuoc");
            sg_fast.last_cursor = 7;
            sg_fast.last_anchor = 7;
            sg_fast.expect_updates = true;
            sg_fast.last_key_time_us = 50000;
            if (sur_guard_on_update(&sg_fast, &st, sc_cache.text, sc_cache.cursor_pos, sc_cache.anchor_pos, false, 52000) ||
                sur_guard_before_key(&sg_fast, &st, 'w', sc_cache.text, sc_cache.cursor_pos, sc_cache.anchor_pos, 52000) ||
                strcmp(st.shadow, "đuọc") != 0) {
                fprintf(stderr, "[FAIL] sur_guard falsely reset 'đuọc' during fast j+w typing\n");
                ok = false;
            }
            bool w_cons = core_process_key_press(&st, 'w', 0, &fast_sink, &sc_fast, false);
            if (!w_cons || strcmp(sc_fast.buf->str, "gõ được") != 0 || strcmp(st.shadow, "được") != 0) {
                fprintf(stderr, "[FAIL] Fast dduocjw failed: cons=%d screen=\"%s\" shadow=\"%s\"\n",
                        w_cons ? 1 : 0, sc_fast.buf->str, st.shadow);
                ok = false;
            }
            sur_guard_clear(&sg_fast);
            g_string_free(sc_fast.buf, TRUE);
            uint64_t prev_seq = sc_cache.seq;
            sur_cache_clear(&sc_cache);
            if (sc_cache.valid || sc_cache.seq != prev_seq) {
                fprintf(stderr, "[FAIL] NidoSurCache clear failed to preserve monotonic seq\n");
                ok = false;
            }
            if (nido_compute_uinput_post_barrier_ms(1) != NIDO_UINPUT_POST_BARRIER_BASE_MS ||
                nido_compute_uinput_post_barrier_ms(3) != 22u ||
                nido_compute_uinput_post_barrier_ms(10) != NIDO_UINPUT_POST_BARRIER_MAX_MS ||
                uinput_map_keyval_to_evdev(IBUS_KEY_Return, 0) != KEY_ENTER ||
                uinput_map_keyval_to_evdev(IBUS_KEY_Tab, 0) != KEY_TAB ||
                uinput_map_keyval_to_evdev(IBUS_KEY_BackSpace, 0) != KEY_BACKSPACE ||
                uinput_map_keyval_to_evdev(IBUS_KEY_Escape, 0) != KEY_ESC ||
                uinput_map_keyval_to_evdev(IBUS_KEY_a, 30) != 30u) {
                fprintf(stderr, "[FAIL] uinput post-barrier or evdev keymap check failed\n");
                ok = false;
            }
        }
    }

    /* Macro expansion */
    if (g_vl.load_macros_json) {
        st.cfg.macro_enabled = true;
        core_apply_config(&st);
        g_vl.load_macros_json("{\"vn\":\"Việt Nam\"}");
        ok &= test_type_sequence(&st, "vn ", "Việt Nam ", "Macro expansion", NULL);
        st.cfg.macro_enabled = false;
        core_apply_config(&st);
    }

    /* VNI mode + VNI Numpad literal digit check */
    st.method = VIELOTUS_INPUT_VNI;
    core_apply_config(&st);
    ok &= test_type_sequence(&st, "Xin cha2o Vie65t Nam ", "Xin chào Việt Nam ", "VNI basic", NULL);
    {
        TestScreen sc = { .buf = g_string_new(NULL) };
        const NidoSink sink = { .commit_text = test_sink_commit, .delete_and_commit = test_sink_delete_and_commit };
        core_reset(&st);
        const guint seq[] = { 'a', IBUS_KEY_KP_1, ' ' };
        for (size_t i = 0; i < 3; i++) {
            bool c = core_process_key_press(&st, seq[i], 0, &sink, &sc, false);
            if (!c) {
                guint nkv = (guint)vl_normalize_numpad_keysym((uint32_t)seq[i]);
                g_string_append_c(sc.buf, (char)nkv);
            }
        }
        if (strcmp(sc.buf->str, "a1 ") != 0) {
            fprintf(stderr, "[FAIL] VNI Numpad literal digit: expected \"a1 \", got \"%s\"\n", sc.buf->str);
            ok = false;
        }
        g_string_free(sc.buf, TRUE);
    }

    /* XKB combining mark NFD->NFC normalization (`u` + `w` + combining hook U+0309 -> `ử`) */
    st.method = VIELOTUS_INPUT_TELEX;
    core_apply_config(&st);
    {
        TestScreen sc = { .buf = g_string_new(NULL) };
        const NidoSink sink = { .commit_text = test_sink_commit, .delete_and_commit = test_sink_delete_and_commit };
        core_reset(&st);
        const guint seq[] = { 't', 'h', 'u', 'w', 0xFE61u /* dead_hook */ };
        for (size_t i = 0; i < 5; i++) {
            bool c = core_process_key_press(&st, seq[i], 0, &sink, &sc, false);
            if (!c) {
                g_string_append_c(sc.buf, (char)seq[i]);
            }
        }
        if (strcmp(sc.buf->str, "thử") != 0) {
            fprintf(stderr, "[FAIL] XKB dead-key NFC normalization: expected \"thử\", got \"%s\"\n", sc.buf->str);
            ok = false;
        }
        /* v2.1.3 parity: JIS/Korean IME switch keys & EU dead keys pass through without swallowing */
        bool ime_sw_c = core_process_key_press(&st, 0xFF2Au /* Zenkaku_Hankaku */, 0, &sink, &sc, false);
        bool eu_dead_c = core_process_key_press(&st, 0xFE51u /* dead_acute */, 0, &sink, &sc, false);
        char eu_seq[16] = {0};
        bool eu_mapped = vl_keysym_to_raw_seq(0x00E9u /* é */, 0x00E9u, false, eu_seq, sizeof(eu_seq));
        if (ime_sw_c || eu_dead_c || eu_mapped) {
            fprintf(stderr, "[FAIL] v2.1.3 JIS/EU passthrough guard failed (ime_sw=%d eu_dead=%d eu_mapped=%d)\n",
                    ime_sw_c ? 1 : 0, eu_dead_c ? 1 : 0, eu_mapped ? 1 : 0);
            ok = false;
        }
        g_string_free(sc.buf, TRUE);
    }

    /* Password field & Per-app passthrough guards */
    st.purpose = IBUS_INPUT_PURPOSE_PASSWORD;
    core_apply_config(&st);
    ok &= test_type_sequence(&st, "Vieejt123", "Vieejt123", "Password passthrough", NULL);

    st.purpose = IBUS_INPUT_PURPOSE_FREE_FORM;
    st.active_presentation_mode = VL_PRESENTATION_PASSTHROUGH;
    ok &= test_type_sequence(&st, "Vieejt", "Vieejt", "App-rule passthrough", NULL);
    st.active_presentation_mode = VL_PRESENTATION_AUTOMATIC;

    /* Developer mode inline (`code`) and fenced (```code```) guard */
    st.cfg.developer_mode = true;
    core_apply_config(&st);
    ok &= test_type_sequence(&st, "`ddooij` ddooij ", "`ddooij` đội ", "Developer inline backtick guard", NULL);
    ok &= test_type_sequence(&st, "```\nddooij\n```\nddooij ", "```\nddooij\n```\nđội ", "Developer fenced backtick guard", NULL);

    /* Zero-overhead Diagnostic Lab trace spool: off by default, target filter, Wayland proxy passthrough & password block */
    {
        char tmp_tpl[] = "/tmp/nido-lab-selftest-XXXXXX";
        char *tmp_dir = mkdtemp(tmp_tpl);
        if (!tmp_dir) {
            fprintf(stderr, "[FAIL] Lab trace self-test: mkdtemp failed\n");
            ok = false;
        } else {
            NidoLabSpoolState tst = { .spool_dir_override = tmp_dir };
            gchar *flag_p = g_build_filename(tmp_dir, "active.flag", NULL);
            gchar *log_p = g_build_filename(tmp_dir, "events.log", NULL);

            /* 1. Without active.flag -> zero writes */
            nido_lab_write_event_ex(&tst, false, "nidooffice/z-uinput", "KEY", 42, "name=a text=\"a\"");
            if (g_file_test(log_p, G_FILE_TEST_EXISTS)) {
                fprintf(stderr, "[FAIL] Lab trace wrote events.log without active.flag!\n");
                ok = false;
            }

            /* 2. Activate target=nidooffice -> allow nidooffice + generic Wayland proxy; block firefox & password/protected */
            if (!g_file_set_contents(flag_p, "started=9999999999\ntarget=nidooffice\n", -1, NULL)) {
                fprintf(stderr, "[FAIL] Lab trace self-test: failed writing active.flag\n");
                ok = false;
            } else {
                tst.last_check_us = 0;
                nido_lab_write_event_ex(&tst, false, "nidooffice/z-uinput", "KEY", 55, "name=v raw=\"v\" text=\"v\"");
                nido_lab_write_event_ex(&tst, false, "gnome-shell/z-uinput", "COMMIT", 0, "text=\"việt\"");
                nido_lab_write_event_ex(&tst, false, "cap=0x29/z-uinput", "TIER2_UI", 0, "bs=2 text=\"việt\"");
                nido_lab_write_event_ex(&tst, false, "firefox/z-t1", "KEY", 10, "name=x text=\"BLOCKED_OTHER_APP\"");
                nido_lab_write_event_ex(&tst, true, "nidooffice/z-uinput", "KEY", 10, "name=p text=\"BLOCKED_PASSWORD\"");
                nido_lab_write_event_ex(&tst, false, "keepassxc/z-t1", "KEY", 10, "name=k text=\"BLOCKED_PROTECTED\"");

                gchar *log_txt = NULL;
                if (!g_file_get_contents(log_p, &log_txt, NULL, NULL) || !log_txt) {
                    fprintf(stderr, "[FAIL] Lab trace did not create events.log when active.flag present\n");
                    ok = false;
                } else {
                    if (!strstr(log_txt, "nido-ibus") ||
                        !strstr(log_txt, "[ctx:nidooffice/z-uinput") ||
                        !strstr(log_txt, "[ctx:gnome-shell/z-uinput") ||
                        !strstr(log_txt, "[ctx:cap=0x29/z-uinput") ||
                        !strstr(log_txt, "text=\"việt\"")) {
                        fprintf(stderr, "[FAIL] Lab trace missing expected nidooffice/Wayland events:\n%s\n", log_txt);
                        ok = false;
                    }
                    if (strstr(log_txt, "BLOCKED_OTHER_APP") ||
                        strstr(log_txt, "BLOCKED_PASSWORD") ||
                        strstr(log_txt, "BLOCKED_PROTECTED")) {
                        fprintf(stderr, "[FAIL] Lab trace leaked filtered/password/protected event:\n%s\n", log_txt);
                        ok = false;
                    }
                    g_free(log_txt);
                }
            }

            unlink(log_p);
            unlink(flag_p);
            rmdir(tmp_dir);
            g_free(flag_p);
            g_free(log_p);
        }

        /* 6k. Transient hidden-DOM input sink (Univer / NidoOffice Excel innerHTML="" clear)
         *     regression: replay empirical trace (`g` -> SUR "g" +9ms -> SUR "" +35ms -> `o` -> `x` => `gõ`)
         *     and verify persistent editors still reset on post-pause / multi-word clear (v0.2.8). */
        {
            NidoSurGuard sg_xl;
            memset(&sg_xl, 0, sizeof(sg_xl));
            TestScreen sc_xl = { .buf = g_string_new(NULL) };
            const NidoSink xl_sink = { .commit_text = test_sink_commit, .delete_and_commit = test_sink_delete_and_commit };
            core_reset(&st);

            /* Replay exact Univer Sheets sequence for "gox vieetj":
             * after every passthrough key, Chromium echoes 1-char SUR then innerHTML="" wipes to SUR "" */
            const char *seq = "gox vieetj";
            gint64 t = 1000000;
            for (const char *p = seq; *p; p++) {
                guint kv = (guint)(unsigned char)*p;
                if (sg_xl.has_last && !sg_xl.transient_sink) {
                    sur_guard_before_key(&sg_xl, &st, kv, sg_xl.last_text, sg_xl.last_cursor, sg_xl.last_anchor, t);
                }
                sg_xl.expect_updates = true;
                sg_xl.last_key_time_us = t;
                bool cons = core_process_key_press(&st, kv, 0, &xl_sink, &sc_xl, false);
                if (!cons) {
                    char ch_s[2] = { *p, '\0' };
                    g_string_append_c(sc_xl.buf, *p);
                    if (sur_guard_on_update(&sg_xl, &st, ch_s, 1, 1, false, t + 9000)) {
                        fprintf(stderr, "[FAIL] Excel transient sink falsely reset on 1-char echo '%c'\n", *p);
                        ok = false;
                    }
                    if (sur_guard_on_update(&sg_xl, &st, "", 0, 0, false, t + 35000)) {
                        fprintf(stderr, "[FAIL] Excel transient sink falsely reset on innerHTML=\"\" clear after '%c'\n", *p);
                        ok = false;
                    }
                } else {
                    if (sur_guard_on_update(&sg_xl, &st, "", 0, 0, false, t + 35000)) {
                        fprintf(stderr, "[FAIL] Excel transient sink falsely reset after consumed key '%c'\n", *p);
                        ok = false;
                    }
                }
                t += 120000;
            }
            if (!sg_xl.transient_sink || sg_xl.client_echo_verified || strcmp(sc_xl.buf->str, "gõ việt") != 0) {
                fprintf(stderr, "[FAIL] Excel transient sink replay failed: sink=%d ver=%d screen=\"%s\"\n",
                        sg_xl.transient_sink ? 1 : 0, sg_xl.client_echo_verified ? 1 : 0, sc_xl.buf->str);
                ok = false;
            }
            sur_guard_clear(&sg_xl);
            g_string_free(sc_xl.buf, TRUE);

            /* Negative 1: persistent editor cleared AFTER pause (>250ms) must STILL reset & NOT flag transient_sink */
            core_reset(&st);
            core_set_shadow(&st, "g");
            sg_xl.expect_updates = true;
            sg_xl.last_key_time_us = 1000000;
            if (sur_guard_on_update(&sg_xl, &st, "g", 1, 1, false, 1010000) || sg_xl.transient_sink) {
                fprintf(stderr, "[FAIL] Persistent editor falsely flagged transient_sink on normal echo\n");
                ok = false;
            }
            if (!sur_guard_on_update(&sg_xl, &st, "", 0, 0, false, 1400000) ||
                sg_xl.transient_sink || st.shadow[0] != '\0') {
                fprintf(stderr, "[FAIL] Persistent editor clear after 400ms failed to reset\n");
                ok = false;
            }
            sur_guard_clear(&sg_xl);

            /* Negative 2: persistent editor with existing text ("Hello g") cleared to "" must STILL reset */
            core_reset(&st);
            core_set_shadow(&st, "g");
            sg_xl.expect_updates = true;
            sg_xl.last_key_time_us = 1000000;
            sur_guard_on_update(&sg_xl, &st, "Hello g", 7, 7, false, 1010000);
            if (!sur_guard_on_update(&sg_xl, &st, "", 0, 0, false, 1030000) ||
                sg_xl.transient_sink || st.shadow[0] != '\0') {
                fprintf(stderr, "[FAIL] Persistent multi-word editor clear falsely triggered transient_sink\n");
                ok = false;
            }
            sur_guard_clear(&sg_xl);
        }
    }

    /* 7. SenBoard Global 8-Language Keyboard (EN Auto-Fix + 1-BS Undo, ES/PT/FR/DE/IT Auto-Accent,
     *    ID Clean Mode, language-filtered Clipboard C API & 8-lang config helpers) */
    if (g_vl.set_typing_language && g_vl.set_latin_auto_accent) {
        st.cfg.developer_mode = false;
        st.cfg.latin_auto_accent = true;

        /* 6b. Extended Telex W toggle (default OFF; ON enables ddw -> đư, ddwocj -> được) */
        if (g_vl.set_extended_telex_w) {
            st.cfg.typing_lang = VIELOTUS_LANG_VIETNAMESE;
            st.method = VIELOTUS_INPUT_TELEX;
            st.cfg.smart_bilingual = true;
            st.cfg.extended_telex_w = false;
            core_apply_config(&st);
            ok &= test_type_sequence(&st, "ddwocj ", "đợc ", "Extended Telex OFF ddwocj", NULL);

            st.cfg.extended_telex_w = true;
            core_apply_config(&st);
            ok &= test_type_sequence(&st, "w ww ", "w ww ", "Extended Telex ON standalone w/ww", NULL);
            ok &= test_type_sequence(&st, "ddw ddww ", "đư đw ", "Extended Telex ON ddw/ddww", NULL);
            ok &= test_type_sequence(&st, "ddwocj ddwjoc ", "được được ", "Extended Telex ON ddwocj/ddwjoc", NULL);

            st.cfg.extended_telex_w = false;
            core_apply_config(&st);
        }

        /* 7a. Probe whether optional 12_global_latin_autocorrect table is compiled in
         * (public VieLotus 2.0.13+ builds default to -DVIELOTUS_ENABLE_GLOBAL_LATIN=OFF). */
        st.cfg.typing_lang = VIELOTUS_LANG_ENGLISH;
        core_apply_config(&st);
        bool has_global_latin = false;
        {
            TestScreen probe_sc = { .buf = g_string_new(NULL) };
            const NidoSink probe_sink = { .commit_text = test_sink_commit, .delete_and_commit = test_sink_delete_and_commit };
            core_reset(&st);
            for (const char *p = "dont "; *p; p++) {
                bool c = core_process_key_press(&st, (guint)(unsigned char)*p, 0, &probe_sink, &probe_sc, false);
                if (!c) g_string_append_c(probe_sc.buf, *p);
            }
            has_global_latin = (strcmp(probe_sc.buf->str, "don't ") == 0);
            if (!has_global_latin && strcmp(probe_sc.buf->str, "dont ") != 0) {
                fprintf(stderr, "[FAIL] EN probe unexpected output: \"%s\"\n", probe_sc.buf->str);
                ok = false;
            }
            g_string_free(probe_sc.buf, TRUE);
        }

        if (has_global_latin) {
            /* English Auto-Fix (`dont ` -> `don't `) + 1-key BackSpace Undo (`don't ` + BS -> `dont `) */
            ok &= test_type_sequence(&st, "dont ", "don't ", "EN Auto-Fix dont", NULL);
            {
                TestScreen sc = { .buf = g_string_new(NULL) };
                const NidoSink sink = { .commit_text = test_sink_commit, .delete_and_commit = test_sink_delete_and_commit };
                core_reset(&st);
                const char *seq = "dont ";
                for (const char *p = seq; *p; p++) {
                    bool c = core_process_key_press(&st, (guint)(unsigned char)*p, 0, &sink, &sc, false);
                    if (!c) g_string_append_c(sc.buf, *p);
                }
                bool undo_c = core_process_key_press(&st, IBUS_KEY_BackSpace, 0, &sink, &sc, false);
                if (!undo_c || strcmp(sc.buf->str, "dont") != 0) {
                    fprintf(stderr, "[FAIL] EN 1-BS Undo: expected \"dont\" (cons=1), got \"%s\" (cons=%d)\n",
                            sc.buf->str, undo_c ? 1 : 0);
                    ok = false;
                }
                bool sp_after = core_process_key_press(&st, ' ', 0, &sink, &sc, false);
                if (!sp_after) {
                    g_string_append_c(sc.buf, ' ');
                }
                if (strcmp(sc.buf->str, "dont ") != 0) {
                    fprintf(stderr, "[FAIL] EN post-undo space: expected \"dont \", got \"%s\"\n", sc.buf->str);
                    ok = false;
                }
                g_string_free(sc.buf, TRUE);
            }

            /* 7b. ES / PT / FR / DE / IT Auto-Accent */
            st.cfg.typing_lang = VIELOTUS_LANG_SPANISH;
            core_apply_config(&st);
            ok &= test_type_sequence(&st, "espanol ", "español ", "ES Auto-Accent", NULL);

            st.cfg.typing_lang = VIELOTUS_LANG_PORTUGUESE;
            core_apply_config(&st);
            ok &= test_type_sequence(&st, "voce ", "você ", "PT Auto-Accent", NULL);

            st.cfg.typing_lang = VIELOTUS_LANG_FRENCH;
            core_apply_config(&st);
            ok &= test_type_sequence(&st, "l'etat ", "l'état ", "FR Auto-Accent", NULL);

            st.cfg.typing_lang = VIELOTUS_LANG_GERMAN;
            core_apply_config(&st);
            ok &= test_type_sequence(&st, "uber ", "über ", "DE Auto-Accent", NULL);

            st.cfg.typing_lang = VIELOTUS_LANG_ITALIAN;
            core_apply_config(&st);
            ok &= test_type_sequence(&st, "perche ", "perché ", "IT Auto-Accent", NULL);
        } else {
            /* Clean direct pass-through when optional global Latin table is omitted */
            st.cfg.typing_lang = VIELOTUS_LANG_SPANISH;
            core_apply_config(&st);
            ok &= test_type_sequence(&st, "espanol ", "espanol ", "ES Direct Pass-Through (table omitted)", NULL);

            st.cfg.typing_lang = VIELOTUS_LANG_FRENCH;
            core_apply_config(&st);
            ok &= test_type_sequence(&st, "l'etat ", "l'etat ", "FR Direct Pass-Through (table omitted)", NULL);
        }

        st.cfg.typing_lang = VIELOTUS_LANG_INDONESIAN;
        core_apply_config(&st);
        ok &= test_type_sequence(&st, "tidak apa ", "tidak apa ", "ID Clean Mode", NULL);

        /* 7c. Clipboard charset mode bitmask (low 3 bits) & NFD->NFC C API */
        uint32_t m_vi = vl_supported_clipboard_modes(VIELOTUS_LANG_VIETNAMESE);
        uint32_t m_en = vl_supported_clipboard_modes(VIELOTUS_LANG_ENGLISH);
        uint32_t m_es = vl_supported_clipboard_modes(VIELOTUS_LANG_SPANISH);
        uint32_t m_id = vl_supported_clipboard_modes(VIELOTUS_LANG_INDONESIAN);
        if ((m_vi & 0x7u) != 0x7u ||
            (m_en & 0x7u) != 0x0u ||
            (m_es & 0x7u) != 0x1u ||
            (m_id & 0x7u) != 0x0u) {
            fprintf(
                stderr,
                "[FAIL] Clipboard mode mask mismatch across 8 languages (vi=0x%x en=0x%x es=0x%x id=0x%x)\n",
                m_vi,
                m_en,
                m_es,
                m_id
            );
            ok = false;
        }
        if (g_vl.convert_text_charset) {
            char nfc_out[64] = {0};
            int32_t out_len = 0;
            /* "a" + U+0301 (combining acute) -> U+00E1 ("á") */
            const char *nfd_in = "a\xCC\x81";
            if (!g_vl.convert_text_charset(
                    nfd_in, VIELOTUS_CLIPBOARD_NFD_TO_NFC, VIELOTUS_LANG_SPANISH,
                    nfc_out, (int32_t)sizeof(nfc_out), &out_len) ||
                strcmp(nfc_out, "\xC3\xA1") != 0) {
                fprintf(stderr, "[FAIL] C API NFD->NFC conversion failed: got \"%s\"\n", nfc_out);
                ok = false;
            }
        }

        /* 7d. 8-language config parsing & normalization helpers */
        {
            NidoConfig lcfg;
            parse_config_env_text(
                "TYPING_LANGUAGE=\"fr\"\nENABLED_LANGUAGES=\"vi,en,fr,de\"\nLATIN_AUTO_ACCENT=\"false\"\nEXTENDED_TELEX_W=\"true\"\nUI_LANGUAGE=\"es\"\n",
                &lcfg
            );
            char csv[48];
            vl_format_enabled_languages_csv(lcfg.enabled_languages_mask, csv, sizeof(csv));
            if (lcfg.typing_lang != VIELOTUS_LANG_FRENCH ||
                strcmp(csv, "vi,en,fr,de") != 0 ||
                lcfg.latin_auto_accent != false ||
                lcfg.extended_telex_w != true ||
                strcmp(lcfg.ui_language, "es") != 0 ||
                !vl_ui_is_english(lcfg.ui_language)) {
                fprintf(stderr, "[FAIL] 8-language config.env parse check failed (lang=%d csv=%s ui=%s)\n",
                        lcfg.typing_lang, csv, lcfg.ui_language);
                ok = false;
            }
        }

        /* 7e. Dynamic GNOME Top Bar InputMode symbol mapping (<= 2 graphemes) */
        if (strcmp(vl_input_mode_symbol(VIELOTUS_LANG_VIETNAMESE, VIELOTUS_INPUT_TELEX), "\xF0\x9F\x87\xBB\xF0\x9F\x87\xB3T") != 0 ||
            strcmp(vl_input_mode_symbol(VIELOTUS_LANG_VIETNAMESE, VIELOTUS_INPUT_VNI), "\xF0\x9F\x87\xBB\xF0\x9F\x87\xB3V") != 0 ||
            strcmp(vl_input_mode_symbol(VIELOTUS_LANG_ENGLISH, VIELOTUS_INPUT_TELEX), "EN") != 0 ||
            strcmp(vl_input_mode_symbol(VIELOTUS_LANG_ENGLISH, VIELOTUS_INPUT_VNI), "EN") != 0 ||
            strcmp(vl_input_mode_symbol(VIELOTUS_LANG_SPANISH, VIELOTUS_INPUT_TELEX), "ES") != 0 ||
            strcmp(vl_input_mode_symbol(VIELOTUS_LANG_PORTUGUESE, VIELOTUS_INPUT_TELEX), "PT") != 0 ||
            strcmp(vl_input_mode_symbol(VIELOTUS_LANG_FRENCH, VIELOTUS_INPUT_TELEX), "FR") != 0 ||
            strcmp(vl_input_mode_symbol(VIELOTUS_LANG_GERMAN, VIELOTUS_INPUT_TELEX), "DE") != 0 ||
            strcmp(vl_input_mode_symbol(VIELOTUS_LANG_INDONESIAN, VIELOTUS_INPUT_TELEX), "ID") != 0 ||
            strcmp(vl_input_mode_symbol(VIELOTUS_LANG_ITALIAN, VIELOTUS_INPUT_TELEX), "IT") != 0) {
            fprintf(stderr, "[FAIL] Dynamic InputMode symbol mapping mismatch\n");
            ok = false;
        }

        st.cfg.typing_lang = VIELOTUS_LANG_VIETNAMESE;
        core_apply_config(&st);
        if (g_vl.clear_context) {
            g_vl.clear_context(st.session);
        }
    }

    g_vl.destroy_session(st.session);
    if (!ok) {
        return 1;
    }

    printf("nido-ibus-vielotus v%s self-test passed (libVieLotusCAPI=%s, 8-lang + zero-preedit verified).\n",
           NIDO_IME_VERSION, ver);
    return 0;
}

/* ============================================================================
 * Main Entry Point
 * ============================================================================ */

static void on_bus_disconnected(IBusBus *bus, gpointer user_data) {
    (void)bus;
    (void)user_data;
    ibus_quit();
}

int main(int argc, char **argv) {
    gboolean opt_ibus = FALSE;
    gboolean opt_self_test = FALSE;
    gboolean opt_version = FALSE;
    gchar *opt_capi_path = NULL;

    const GOptionEntry entries[] = {
        {"ibus", 'i', 0, G_OPTION_ARG_NONE, &opt_ibus, "Run as an IBus component launched by ibus-daemon", NULL},
        {"self-test", 0, 0, G_OPTION_ARG_NONE, &opt_self_test, "Run headless zero-underline verification suite", NULL},
        {"capi-path", 0, 0, G_OPTION_ARG_FILENAME, &opt_capi_path, "Optional path to libVieLotusCAPI.so.0", "PATH"},
        {"version", 'v', 0, G_OPTION_ARG_NONE, &opt_version, "Print version and exit", NULL},
        {NULL, 0, 0, G_OPTION_ARG_NONE, NULL, NULL, NULL}
    };

    GOptionContext *ctx = g_option_context_new("- NidoOS SenBoard Zero-Underline IBus Bridge");
    g_option_context_add_main_entries(ctx, entries, NULL);
    GError *err = NULL;
    if (!g_option_context_parse(ctx, &argc, &argv, &err)) {
        fprintf(stderr, "Option parse error: %s\n", err ? err->message : "unknown");
        if (err) {
            g_error_free(err);
        }
        g_option_context_free(ctx);
        return 2;
    }
    g_option_context_free(ctx);

    if (opt_version) {
        printf("nido-ibus-vielotus %s\n", NIDO_IME_VERSION);
        g_free(opt_capi_path);
        return 0;
    }

    if (opt_self_test) {
        int rc = run_self_test(opt_capi_path);
        g_free(opt_capi_path);
        return rc;
    }

    if (!vielotus_api_load(opt_capi_path)) {
        g_free(opt_capi_path);
        return 1;
    }
    g_free(opt_capi_path);

    ibus_init();
    IBusBus *bus = ibus_bus_new();
    if (!ibus_bus_is_connected(bus)) {
        g_warning("nido-ibus-vielotus: cannot connect to ibus-daemon");
        g_object_unref(bus);
        return 1;
    }

    g_signal_connect(bus, "disconnected", G_CALLBACK(on_bus_disconnected), NULL);

    IBusFactory *factory = ibus_factory_new(ibus_bus_get_connection(bus));
    ibus_factory_add_engine(factory, "nido-vielotus", NIDO_TYPE_VIELOTUS_ENGINE);
    ibus_factory_add_engine(factory, "nido-vielotus-vni", NIDO_TYPE_VIELOTUS_ENGINE);

    if (opt_ibus) {
        ibus_bus_request_name(bus, NIDO_BUS_NAME, 0);
    } else {
        IBusComponent *comp = ibus_component_new_from_file(NIDO_COMPONENT_XML);
        if (comp) {
            ibus_bus_register_component(bus, comp);
            g_object_unref(comp);
        }
    }

    ibus_main();

    uinput_close(&g_uinput);
    g_object_unref(factory);
    g_object_unref(bus);
    return 0;
}
