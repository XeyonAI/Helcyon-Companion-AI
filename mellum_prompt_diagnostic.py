"""Temporary local-model prompt mode (Dev only).

Purpose: isolate whether HWUI's prompt construction degrades Mellum2 reasoning.
Four prompt modes are selectable at runtime, stored in settings.json as
`prompt_mode` ("full" when absent, so existing behaviour is unchanged). The
legacy `mellum_prompt_mode` key is read for existing settings files and removed
when the new value is saved:

    bare      history turns only (the user's messages and earlier replies); no system turn
    core_lite bare + ONE short first-person identity block taken from the selected card
              (no system-prompt file, name/version labels, description, examples, PHI,
              OOC, memory or metadata). The final request is verified before dispatch.
    core      core character identity (system-prompt line, name, description, scenario,
              main prompt) + the history
    core_ooc  core + the existing [OOC] reply-instruction packet (post-history, notes,
              Global PHI, ...) as the system turn before the final user message
    full      the normal HWUI prompt, untouched

Only prompt composition differs. The model, sampling values and context settings
are unchanged. Reduced modes apply to normal text replies across local models and
OpenAI-compatible/Anthropic backends, regardless of model family.

This module also keeps the last assembled /completion request so the full prompt and
the effective sampling parameters can be inspected (credentials redacted):

    GET  /api/prompt_mode
    POST /api/prompt_mode        {"mode": "bare|core_lite|core|core_ooc|full"}
    GET  /api/prompt_diagnostic[?format=text] (legacy mellum_prompt_diagnostic path also supported)
"""
import hashlib
import json
import os
import re
import tempfile
import threading
import time

from flask import Blueprint, Response, jsonify, request

MODE_BARE = "bare"
MODE_CORE = "core"
MODE_CORE_LITE = "core_lite"
MODE_CORE_OOC = "core_ooc"
MODE_FULL = "full"
SETTINGS_KEY = "prompt_mode"
LEGACY_SETTINGS_KEY = "mellum_prompt_mode"
MODES = (
    (MODE_BARE, "Bare"),
    (MODE_CORE_LITE, "Core Lite"),
    (MODE_CORE, "Core (legacy)"),
    (MODE_CORE_OOC, "Core + OOC"),
    (MODE_FULL, "Full"),
)
_MODE_IDS = tuple(m for m, _ in MODES)

mellum_diag_bp = Blueprint("mellum_diag", __name__)

def normalise_mode(value):
    mode = str(value or "").strip().lower().replace(" ", "_").replace("+", "_").replace("-", "_")
    mode = re.sub(r"_+", "_", mode).strip("_")
    return mode if mode in _MODE_IDS else MODE_FULL


def read_mode(settings):
    try:
        settings = settings or {}
        return normalise_mode(settings.get(SETTINGS_KEY, settings.get(LEGACY_SETTINGS_KEY)))
    except Exception:
        return MODE_FULL


# ── Prompt composition ──────────────────────────────────────────────────────

_DATE_LINE_RE = re.compile(r"\A\s*Current date and time:[^\n]*\n?")


def _strip_chatml(text):
    text = re.sub(r"<\|im_start\|>\w*", "", str(text or ""))
    return re.sub(r"<\|im_end\|>", "", text).strip()


def build_core_system(char_data, char_label, user_label, system_prompt, substitute):
    """Core identity only: the same lines the full prompt opens with, minus everything else.

    Left out on purpose: date/time, user persona/bio, memory, example dialogue, the
    instruction-priority / card / memory / web-search / reaction explainer blocks,
    character note and post-history (those arrive through the OOC packet).
    """
    parts = []
    base = _DATE_LINE_RE.sub("", str(system_prompt or "")).strip()
    if base:
        parts.append(substitute(_strip_chatml(base), char_label, user_label))
    char_data = char_data or {}
    if char_data.get("name"):
        parts.append(f"Character Name: {char_data['name']}")
    for key, label in (("description", "Description"), ("scenario", "Scenario")):
        if char_data.get(key):
            parts.append(f"{label}: " + substitute(_strip_chatml(char_data[key]), char_label, user_label))
    if char_data.get("main_prompt"):
        parts.append(substitute(_strip_chatml(char_data["main_prompt"]), char_label, user_label))
    return "\n".join(p for p in parts if p).strip()


# ── Core Lite ───────────────────────────────────────────────────────────────

LITE_MAX_CHARS = 600
_LABEL_PARA_RE = re.compile(r"^[A-Za-z][\w .'\-]{0,40}:\s")
# Anything that must never reach the model in Core Lite. Checked on the final request.
_LITE_FORBIDDEN_RE = re.compile(
    r"Character Name:|^\s*(?:Description|Scenario|Personality):|Current date and time"
    r"|<\|im_(?:start|end)\|>|\[OOC|STYLE_EXAMPLES|Global Post|Post-History"
    r"|^\s*(?:system|assistant|user)\s*:",
    re.I | re.M,
)


def build_lite_identity(char_data, char_label, user_label, substitute, max_chars=LITE_MAX_CHARS):
    """Short identity block from the card's own words: the main prompt (first person),
    else the description. Whole paragraphs, in card order, up to ``max_chars``;
    the first paragraph is cut at a sentence end if it alone is too long. Nothing
    is rewritten and the card name is not added as a label."""
    char_data = char_data or {}
    source = char_data.get("main_prompt") or char_data.get("description") or ""
    text = substitute(_strip_chatml(source), char_label, user_label)
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    paras = [p for p in paras if not _LABEL_PARA_RE.match(p)]
    out = []
    for para in paras:
        if out and len("\n\n".join(out + [para])) > max_chars:
            break
        if not out and len(para) > max_chars:
            cut = para[:max_chars]
            ends = [m.end() for m in re.finditer(r"[.!?](?=\s|$)", cut)]
            para = cut[:ends[-1]] if ends else cut.rstrip()
        out.append(para)
    return "\n\n".join(out).strip()


def build_mode_system(mode, char_data, char_label, user_label, system_prompt, substitute):
    """The system text for a reduced mode (legacy Core keeps its original builder)."""
    if normalise_mode(mode) == MODE_CORE_LITE:
        return build_lite_identity(char_data, char_label, user_label, substitute)
    return build_core_system(char_data, char_label, user_label, system_prompt, substitute)


_lite_lock = threading.Lock()
_lite_expected = {}


def set_lite_expected(messages=None, prompt=None, identity=""):
    with _lite_lock:
        _lite_expected.clear()
        if messages is not None or prompt is not None:
            _lite_expected.update({"messages": messages, "prompt": prompt, "identity": identity})


def verify_lite_dispatch(payload):
    """Last check before llama.cpp. Raises ValueError if a Core Lite main-reply request
    differs from what was composed or carries excluded scaffolding. Other requests
    (auto-memory etc.) are not Core Lite replies and are ignored."""
    with _lite_lock:
        exp = dict(_lite_expected)
    if not exp:
        return
    identity = exp.get("identity", "")
    msgs = payload.get("messages")
    if isinstance(msgs, list) and exp.get("messages") is not None:
        want = exp["messages"]
        if not msgs or not want or msgs[-1] != want[-1]:
            return
        if msgs != want:
            raise ValueError("Core Lite: final messages differ from the composed Core Lite request")
        roles = [m.get("role") for m in msgs]
        if roles.count("system") != (1 if identity else 0) or ("system" in roles and roles[0] != "system"):
            raise ValueError("Core Lite: unexpected system turns in final request")
        if identity and msgs[0].get("content") != identity:
            raise ValueError("Core Lite: system turn is not the identity block")
        for m in msgs:
            if not isinstance(m.get("content"), str):
                raise ValueError("Core Lite: non-text content in final request")
        if identity and _LITE_FORBIDDEN_RE.search(identity):
            raise ValueError("Core Lite: identity block contains excluded scaffolding")
        return
    prompt = payload.get("prompt")
    if isinstance(prompt, str) and exp.get("prompt") is not None:
        if prompt.count("<|im_start|>system") != (1 if identity else 0) or (identity and identity not in prompt):
            raise ValueError("Core Lite: final prompt has unexpected system content")
        if identity and _LITE_FORBIDDEN_RE.search(identity):
            raise ValueError("Core Lite: identity block contains excluded scaffolding")


def snapshot_history(active_chat):
    """Plain-text copy of user/assistant turns, taken before any document/event injection."""
    out = []
    for msg in active_chat or []:
        role = msg.get("role")
        if role not in ("user", "assistant"):
            continue
        content = msg.get("content", "")
        if isinstance(content, list):
            content = " ".join(p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text")
        content = str(content or "").strip()
        if content:
            out.append({"role": role, "content": content})
    return out


def compose_prompt(mode, history, core_system="", ooc_items=(), neutralize=lambda t: t, continue_prefix=""):
    """Raw ChatML in HWUI's shared shape (`content\\n<|im_end|>`)."""
    mode = normalise_mode(mode)
    if mode == MODE_FULL:
        raise ValueError("full mode is not composed here")
    turns = [(m["role"], neutralize(m["content"])) for m in history if m.get("content")]
    if not turns or turns[-1][0] != "user":
        raise ValueError("history must end with a user turn")
    parts = []
    if mode in (MODE_CORE, MODE_CORE_OOC, MODE_CORE_LITE) and core_system:
        parts.append(f"<|im_start|>system\n{neutralize(core_system)}\n<|im_end|>")
    packet = "\n\n".join(i for i in ooc_items if i and str(i).strip()) if mode == MODE_CORE_OOC else ""
    for index, (role, content) in enumerate(turns):
        if packet and index == len(turns) - 1:
            parts.append(f"<|im_start|>system\n{neutralize(packet)}\n<|im_end|>")
        parts.append(f"<|im_start|>{role}\n{content}\n<|im_end|>")
    parts.append(f"<|im_start|>assistant\n{continue_prefix}")
    return "\n".join(parts[:-1]) + "\n" + parts[-1]


def compose_messages(mode, history, core_system="", ooc_items=(), neutralize=lambda t: t):
    """Compose the same reduced modes for model routes that accept messages."""
    mode = normalise_mode(mode)
    if mode == MODE_FULL:
        raise ValueError("full mode is not composed here")
    turns = [
        {"role": message["role"], "content": neutralize(str(message.get("content") or ""))}
        for message in history or ()
        if message.get("role") in ("user", "assistant") and message.get("content")
    ]
    if not turns or turns[-1]["role"] != "user":
        raise ValueError("history must end with a user turn")
    system = ""
    if mode in (MODE_CORE, MODE_CORE_OOC, MODE_CORE_LITE):
        system = str(core_system or "").strip()
    if mode == MODE_CORE_OOC:
        packet = "\n\n".join(str(item).strip() for item in ooc_items or () if str(item or "").strip())
        if packet:
            system = "\n\n".join(part for part in (system, packet) if part)
    return ([{"role": "system", "content": neutralize(system)}] if system else []) + turns


# ── Redaction ───────────────────────────────────────────────────────────────

_SECRET_KEY_RE = re.compile(r"(key|secret|token|password|passwd|credential|authorization)", re.I)
_SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\bBSA[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bAIza[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]{12,}"),
    re.compile(r"(?i)((?:api[_-]?key|secret|token|password)[\"']?\s*[:=]\s*[\"']?)[^\s\"',;}]{6,}"),
)
REDACTED = "[REDACTED]"


def known_secret_values(settings):
    values = set()

    def walk(node, key=""):
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, str(k))
        elif isinstance(node, str) and len(node) >= 8 and _SECRET_KEY_RE.search(key):
            values.add(node)

    walk(settings or {})
    return sorted(values, key=len, reverse=True)


def redact_text(text, secrets=()):
    text = str(text)
    for value in secrets:
        text = text.replace(value, REDACTED)
    for pattern in _SECRET_PATTERNS:
        if pattern.groups:
            text = pattern.sub(lambda m: m.group(1) + REDACTED, text)
        else:
            text = pattern.sub(REDACTED, text)
    return text


def redact_obj(node, secrets=(), key=""):
    if isinstance(node, dict):
        return {k: (REDACTED if _SECRET_KEY_RE.search(str(k)) and isinstance(v, str) and v else redact_obj(v, secrets, str(k)))
                for k, v in node.items()}
    if isinstance(node, (list, tuple)):
        return [redact_obj(v, secrets, key) for v in node]
    if isinstance(node, str):
        return redact_text(node, secrets)
    return node


# ── Last-request store ──────────────────────────────────────────────────────

_lock = threading.Lock()
_last = {}


def prompt_sha(prompt):
    return hashlib.sha1(str(prompt or "").encode("utf-8", "replace")).hexdigest() if prompt else ""


def build_record(requested_mode, applied, model, payload, llama_args=None, ooc_items=None, notes=None,
                 character=None):
    """The record of one main-reply payload, not yet stored."""
    prompt = str(payload.get("prompt", ""))
    payload_kind = "prompt"
    if not prompt and isinstance(payload.get("messages"), list):
        messages = list(payload["messages"])
        system = payload.get("system")
        if system and not (messages and messages[0].get("role") == "system"):
            messages.insert(0, {"role": "system", "content": system})
        prompt = json.dumps(messages, ensure_ascii=False, indent=2, default=str)
        payload_kind = "messages"
    params = {k: v for k, v in payload.items() if k not in ("prompt", "messages", "system")}
    return {
        "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "requested_mode": requested_mode,
        "applied_mode": requested_mode if applied else MODE_FULL,
        "mode_applied": bool(applied),
        "model": model,
        "character": character,
        "payload_kind": payload_kind,
        "final_bytes": False,
        "prompt_sha1_in": prompt_sha(prompt),
        "prompt": prompt,
        "sampling_and_request_params": params,
        "llama_args": dict(llama_args or {}),
        "ooc_items": list(ooc_items or []),
        "notes": list(notes or []),
    }


def record_pending(requested_mode, applied, model, payload, llama_args=None, ooc_items=None, notes=None,
                   character=None):
    """Called by chat() when the main-reply payload is built (prompt not yet normalised)."""
    record = build_record(requested_mode, applied, model, payload, llama_args, ooc_items, notes, character)
    with _lock:
        _last.clear()
        _last.update(record)


def note_dispatch(incoming_sha, payload):
    """Called from the /completion choke point with the bytes actually sent."""
    with _lock:
        if _last and incoming_sha and _last.get("prompt_sha1_in") == incoming_sha:
            _last["prompt"] = str(payload.get("prompt", ""))
            _last["final_bytes"] = True
            _last["sent_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")


def snapshot(settings=None):
    with _lock:
        data = json.loads(json.dumps(_last, default=str)) if _last else {}
    return redacted_copy(data, settings)


def redacted_copy(record, settings=None):
    """A displayable copy of a record, credentials removed."""
    data = json.loads(json.dumps(record or {}, default=str))
    if not data:
        return {}
    secrets = known_secret_values(settings)
    data.pop("prompt_sha1_in", None)
    data["prompt_chars"] = len(data.get("prompt", ""))
    return redact_obj(data, secrets)


def render_text(snap):
    if not snap:
        return "No main-reply request has been recorded since the server started.\n"
    params = json.dumps(snap.get("sampling_and_request_params", {}), indent=2, ensure_ascii=False)
    args = json.dumps(snap.get("llama_args", {}), indent=2, ensure_ascii=False)
    head = [
        f"mode requested : {snap.get('requested_mode')}",
        f"mode applied   : {snap.get('applied_mode')}",
        f"model          : {snap.get('model')}",
        f"character      : {snap.get('character') or 'not recorded'}",
        f"payload format : {snap.get('payload_kind', 'prompt')}",
        f"recorded at    : {snap.get('recorded_at')}",
        f"exact bytes    : {'yes (as sent to llama-server)' if snap.get('final_bytes') else 'no (pre-dispatch copy)'}",
        f"prompt chars   : {snap.get('prompt_chars')}",
        "", "── sampling / request parameters ──", params,
        "", "── llama_args (launch settings) ──", args,
        "", "── assembled prompt (verbatim) ──",
    ]
    return "\n".join(head) + "\n" + snap.get("prompt", "") + "\n── end of prompt ──\n"


def _message_text(content):
    if isinstance(content, list):
        return "\n\n".join(
            str(part.get("text", "")) if part.get("type", "text") == "text" else f"[{part.get('type')}]"
            for part in content if isinstance(part, dict)
        )
    return str(content or "")


def render_readable(snap):
    """render_text's facts, with a messages payload shown as labelled turns, not escaped JSON."""
    if not snap:
        return "No main-reply request has been recorded since the server started.\n"
    head = [
        f"character      : {snap.get('character') or 'not recorded'}",
        f"model          : {snap.get('model')}",
        f"payload format : {snap.get('payload_kind', 'prompt')}",
        f"prompt mode    : {snap.get('applied_mode')}",
        f"recorded at    : {snap.get('recorded_at')}",
        f"prompt chars   : {snap.get('prompt_chars')}",
    ]
    prompt = snap.get("prompt", "")
    if snap.get("payload_kind") == "messages":
        try:
            prompt = "\n\n".join(
                f"── {str(message.get('role')).upper()} ──\n{_message_text(message.get('content'))}"
                for message in json.loads(prompt)
            )
        except (TypeError, ValueError, AttributeError):
            pass
    return "\n".join(head) + "\n\n" + prompt + "\n"


# ── Settings + routes ───────────────────────────────────────────────────────

def _settings_path():
    return "settings.json"


def _load_settings():
    try:
        with open(_settings_path(), "r", encoding="utf-8") as handle:
            return json.load(handle)
    except Exception:
        return {}


def _save_mode(mode):
    path = _settings_path()
    settings = _load_settings()
    settings[SETTINGS_KEY] = mode
    settings.pop(LEGACY_SETTINGS_KEY, None)
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix=".settings.", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(settings, handle, indent=4, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


@mellum_diag_bp.route("/api/prompt_mode", methods=["GET"])
@mellum_diag_bp.route("/api/mellum_prompt_mode", methods=["GET"])
def get_prompt_mode():
    return jsonify({
        "mode": read_mode(_load_settings()),
        "modes": [{"id": i, "label": label} for i, label in MODES],
        "note": "Reduced modes apply to normal text replies across local model families and supported cloud backends.",
    })


@mellum_diag_bp.route("/api/prompt_mode", methods=["POST"])
@mellum_diag_bp.route("/api/mellum_prompt_mode", methods=["POST"])
def set_prompt_mode():
    body = request.get_json(silent=True) or {}
    raw = str(body.get("mode", "")).strip()
    mode = normalise_mode(raw)
    if raw and mode == MODE_FULL and raw.lower() != MODE_FULL:
        return jsonify({"status": "error", "error": f"Unknown mode {raw!r}", "modes": list(_MODE_IDS)}), 400
    try:
        _save_mode(mode)
    except Exception as exc:
        return jsonify({"status": "error", "error": str(exc)}), 500
    print(f"Local prompt mode set to: {mode}", flush=True)
    return jsonify({"status": "ok", "mode": mode})


@mellum_diag_bp.route("/api/mellum_prompt_diagnostic", methods=["GET"])
@mellum_diag_bp.route("/api/prompt_diagnostic", methods=["GET"])
def get_mellum_prompt_diagnostic():
    snap = snapshot(_load_settings())
    if request.args.get("format") == "text":
        return Response(render_text(snap), mimetype="text/plain; charset=utf-8")
    if request.args.get("format") == "readable":
        return Response(render_readable(snap), mimetype="text/plain; charset=utf-8")
    return jsonify(snap or {"error": "No main-reply request recorded since the server started."})
