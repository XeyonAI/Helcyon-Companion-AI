"""Opt-in capture of one turn's web-search decisions and post-search prompt.

Off unless settings.json has "search_diagnostic_capture": true (read per
request, no restart). When on, a turn that reaches a search decision writes
logs/search_diagnostics/<time>-<id>.json holding, in order:

* every routing decision (explicit request, declined lookup, follow-up topic,
  automatic candidate, intent gate verdict, model tag) and the query;
* every provider item with whether it was given to the model;
* the exact messages or prompt sent to the model after the search, the reply
  and the source links shown;
* names in the reply that appear in none of the evidence, the user's words or
  the earlier turns (a pointer for review, not a verdict).

These records contain conversation text, so they are written only when the
switch is on and are never printed to the console. Configured API keys and
key-shaped strings are replaced with "<redacted>" before anything is written.
Only the newest KEEP records are kept.

25 Oct: the Personal grounding failure had to be reconstructed from a replay
because the post-search prompt was never recorded anywhere.
"""
import datetime
import json
import os
import re
import threading
import uuid

SETTING = "search_diagnostic_capture"
KEEP = 20
_SUBDIR = "search_diagnostics"
# Key-shaped strings; group 1, when present, is a label kept in front of the redaction.
_SECRET_SHAPES = (
    re.compile(r"()\bsk-(?:ant-)?[A-Za-z0-9_-]{12,}"),
    re.compile(r"()\bBSA[A-Za-z0-9_-]{12,}"),
    re.compile(r"(?i)(\bbearer\s+)[A-Za-z0-9._-]{12,}"),
    re.compile(r"(?i)((?:x-subscription-token|x-api-key|api[_-]?key|authorization)[\"']?\s*[:=]\s*[\"']?)"
               r"[^\s\"',}]{8,}"),
)
_local = threading.local()


class _Record:
    def __init__(self, log_dir, request_id, route, secrets):
        stamp = datetime.datetime.now().astimezone()
        self.secrets = sorted({str(s) for s in secrets or () if s and len(str(s)) >= 8}, key=len, reverse=True)
        self.directory = os.path.join(log_dir, _SUBDIR)
        self.path = os.path.join(self.directory, f"{stamp:%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:8]}.json")
        self.data = {"created": stamp.isoformat(timespec="milliseconds"), "request_id": request_id,
                     "route": route, "decisions": [], "searches": []}
        self.written = False

    def scrub(self, value):
        if isinstance(value, str):
            for secret in self.secrets:
                value = value.replace(secret, "<redacted>")
            for shape in _SECRET_SHAPES:
                value = shape.sub(lambda m: m.group(1) + "<redacted>", value)
            return value
        if isinstance(value, dict):
            return {k: self.scrub(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.scrub(v) for v in value]
        return value

    def flush(self):
        try:
            os.makedirs(self.directory, exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as handle:
                json.dump(self.scrub(self.data), handle, ensure_ascii=False, indent=1, default=str)
            if not self.written:
                self.written = True
                _prune(self.directory)
        except Exception as exc:   # diagnostics must never break a reply
            print(f"⚠️ Search diagnostic capture failed; continuing: {exc!r}", flush=True)


def _prune(directory):
    files = sorted(f for f in os.listdir(directory) if f.endswith(".json"))
    for name in files[:-KEEP]:
        try:
            os.remove(os.path.join(directory, name))
        except OSError:
            pass


def begin(enabled, log_dir, request_id=None, route="", secrets=()):
    """Start (or, when disabled, clear) this thread's record for one /chat turn."""
    _local.record = _Record(log_dir, request_id, route, secrets) if enabled else None


def end():
    _local.record = None


def active():
    return getattr(_local, "record", None) is not None


def decision(stage, **fields):
    """Record one routing decision. Nothing is written until a search decision exists."""
    record = getattr(_local, "record", None)
    if record is None:
        return
    record.data["decisions"].append({"stage": stage, **fields})
    record.flush()


def search(query, provider_result=None, given_result=None, relevant=None, path=""):
    """Record one search: every provider item and whether the model was given it."""
    record = getattr(_local, "record", None)
    if record is None:
        return
    given_urls = set()
    if isinstance(given_result, dict):
        given_urls = {i.get("url") for key in ("pages", "results") for i in given_result.get(key) or []
                      if isinstance(i, dict)}
    items = []
    if isinstance(provider_result, dict):
        for key in ("pages", "results"):
            for item in provider_result.get(key) or []:
                if isinstance(item, dict):
                    items.append({"kind": key[:-1], "title": item.get("title", ""), "url": item.get("url", ""),
                                  "given_to_model": item.get("url") in given_urls})
    record.data["searches"].append({
        "path": path, "query": query, "relevant": relevant,
        "provider_error": (provider_result or {}).get("error") if isinstance(provider_result, dict) else None,
        "summary_given": bool(isinstance(given_result, dict) and given_result.get("summary")),
        "items": items,
    })
    record.flush()


def post_search_prompt(messages=None, prompt=None):
    """Record exactly what was sent to the model after the search."""
    record = getattr(_local, "record", None)
    if record is None or not record.data["searches"]:
        return
    entry = record.data["searches"][-1]
    if messages is not None:
        entry["post_search_messages"] = messages
    if prompt is not None:
        entry["post_search_prompt"] = prompt
    record.flush()


def response(text, links=(), evidence="", context=()):
    """Record the reply, the links shown and the names no evidence supports."""
    record = getattr(_local, "record", None)
    if record is None or not record.data["searches"]:
        return
    from search_grounding import unsupported_names
    entry = record.data["searches"][-1]
    entry["response"] = text
    entry["links_shown"] = list(links)
    entry["links_not_given_to_model"] = [url for url in links if url not in str(evidence)]
    entry["names_without_evidence"] = unsupported_names(text, evidence, *context)
    record.flush()
