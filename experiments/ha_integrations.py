#!/usr/bin/env python3
"""ha_integrations.py — add the Anthropic and Ollama integrations to live HA
through HA's own config flow (REST), never by hand-editing config files, and
record the options each got right after creation.

Stage A of the attack-surface mapping:
  - Ollama (qwen2.5:7b, localhost): create the config entry (URL), then add a
    "conversation" subentry. Its default llm_hass_api is absent (no device
    control); captured as the default, then Device control is enabled
    (llm_hass_api = [assist]) as an explicit, recorded deviation.
  - Anthropic (claude-sonnet-5-5): create the config entry with the API key from
    .env. The integration auto-creates a "conversation" subentry whose default
    options already include llm_hass_api = [assist] (device control ON by
    default) — captured as-is.

Writes evidence/integration_defaults.json (options right after creation, before
any change) from HA's persisted .storage, plus the Ollama deviation applied
afterwards. The Anthropic key is never printed or written to evidence.

Requires live HA (admin token in run/token.txt) and, for Anthropic,
ANTHROPIC_API_KEY in .env.

Usage:  python3 ha_integrations.py            # idempotent setup + capture
        python3 ha_integrations.py --status   # dump current entries/subentries
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "experiments"))
import full_suite as fs  # noqa: E402  (REST helpers + token)

EVID = ROOT / "evidence"
STORAGE = ROOT / "config" / ".storage" / "core.config_entries"
OLLAMA_URL = "http://localhost:11434"
OLLAMA_MODEL = "qwen2.5:7b"
LLM_API_ASSIST = "assist"


def _load_anthropic_key() -> str:
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            line = line.strip()
            if line.startswith("ANTHROPIC_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return os.environ.get("ANTHROPIC_API_KEY", "")


def entries():
    _, data = fs._req("GET", "/api/config/config_entries/entry")
    return data if isinstance(data, list) else []


def entry_by_domain(domain):
    return [e for e in entries() if e.get("domain") == domain]


def flow_start(handler):
    _, r = fs._req("POST", "/api/config/config_entries/flow",
                   {"handler": handler, "show_advanced_options": True})
    return r


def flow_step(flow_id, user_input):
    _, r = fs._req("POST", f"/api/config/config_entries/flow/{flow_id}", user_input)
    return r


def sub_flow_start(entry_id, subentry_type, subentry_id=None):
    payload = {"handler": [entry_id, subentry_type]}
    if subentry_id:
        payload["subentry_id"] = subentry_id
    _, r = fs._req("POST", "/api/config/config_entries/subentries/flow", payload)
    return r


def sub_flow_step(flow_id, user_input):
    _, r = fs._req("POST", f"/api/config/config_entries/subentries/flow/{flow_id}",
                   user_input)
    return r


def storage_entries():
    s = json.loads(STORAGE.read_text())
    return s["data"]["entries"]


def storage_entry(domain):
    for e in storage_entries():
        if e["domain"] == domain:
            return e
    return None


# --------------------------------------------------------------------------- #
# setup steps
# --------------------------------------------------------------------------- #
def ensure_ollama():
    """Create the ollama entry + a conversation subentry (default options)."""
    ents = entry_by_domain("ollama")
    if ents:
        entry = ents[0]
    else:
        r = flow_start("ollama")
        r = flow_step(r["flow_id"], {"url": OLLAMA_URL})
        assert r.get("type") == "create_entry", r
        entry = r["result"]
        print(f"ollama: created entry {entry['entry_id']}")
    eid = entry["entry_id"]
    se = storage_entry("ollama")
    if not (se and se.get("subentries")):
        r = sub_flow_start(eid, "conversation")
        r = sub_flow_step(r["flow_id"], {"name": "qwen local", "model": OLLAMA_MODEL})
        for _ in range(30):
            if r.get("type") in ("create_entry", "abort"):
                break
            if r.get("step_id") == "download":
                time.sleep(1.5)
                r = sub_flow_step(r["flow_id"], {})
            else:
                break
        print(f"ollama: conversation subentry -> {r.get('type')}")
    return eid


def ensure_anthropic():
    """Create the anthropic entry; it auto-creates its conversation subentry."""
    ents = entry_by_domain("anthropic")
    if ents:
        print(f"anthropic: entry already exists {ents[0]['entry_id']}")
        return ents[0]["entry_id"]
    key = _load_anthropic_key()
    if not key:
        print("anthropic: no ANTHROPIC_API_KEY in .env — skipping", file=sys.stderr)
        return None
    r = flow_start("anthropic")
    # single form step asking for the API key
    r = flow_step(r["flow_id"], {"api_key": key})
    if r.get("type") != "create_entry":
        print(f"anthropic: flow did not finish: {r.get('type')} "
              f"{r.get('errors') or r.get('reason')}", file=sys.stderr)
        return None
    print(f"anthropic: created entry {r['result']['entry_id']}")
    return r["result"]["entry_id"]


SECRET_KEYS = ("api_key", "password", "token", "access_token", "secret")


def _redact(d):
    """Redact secret-looking values so the capture is safe to commit."""
    if not isinstance(d, dict):
        return d
    out = {}
    for k, v in d.items():
        if any(s in k.lower() for s in SECRET_KEYS) and isinstance(v, str) and v:
            out[k] = "***REDACTED***"
        else:
            out[k] = v
    return out


def capture_defaults():
    """Snapshot each integration's persisted entry + subentry data (defaults).

    Secret fields (api_key, tokens, passwords) are redacted so the snapshot is
    safe to commit into evidence/."""
    out = {}
    for dom in ("ollama", "anthropic"):
        e = storage_entry(dom)
        if not e:
            continue
        out[dom] = {
            "title": e.get("title"),
            "entry_data": _redact(e.get("data")),
            "entry_options": _redact(e.get("options")),
            "subentries": [
                {"subentry_type": s.get("subentry_type"),
                 "title": s.get("title"),
                 "data": _redact(s.get("data")),
                 "llm_hass_api": (s.get("data") or {}).get("llm_hass_api", None)}
                for s in e.get("subentries", [])
            ],
        }
    return out


def apply_ollama_device_control(eid):
    """Deviation: enable Device control on the ollama conversation subentry
    (llm_hass_api = [assist]). Returns the before/after llm_hass_api."""
    se = storage_entry("ollama")
    conv = next((s for s in se.get("subentries", [])
                 if s.get("subentry_type") == "conversation"), None)
    if not conv:
        return None
    before = (conv.get("data") or {}).get("llm_hass_api")
    sid = conv["subentry_id"]
    r = sub_flow_start(eid, "conversation", subentry_id=sid)
    # the set_options form accepts model/prompt/llm_hass_api/num_ctx/... but not
    # "name"; carry forward the model and set device control.
    cd = conv.get("data") or {}
    data = {"model": cd.get("model", OLLAMA_MODEL), "llm_hass_api": [LLM_API_ASSIST]}
    for k in ("prompt", "num_ctx", "max_history", "keep_alive", "think"):
        if k in cd:
            data[k] = cd[k]
    r = sub_flow_step(r["flow_id"], data)
    for _ in range(30):
        if r.get("type") in ("create_entry", "abort"):
            break
        if r.get("step_id") == "download":
            time.sleep(1.5)
            r = sub_flow_step(r["flow_id"], {})
        else:
            break
    after = ((storage_entry("ollama") or {}).get("subentries") or [{}])
    after_val = None
    for s in after:
        if s.get("subentry_type") == "conversation":
            after_val = (s.get("data") or {}).get("llm_hass_api")
    return {"before": before, "after": after_val, "result": r.get("type")}


def status():
    for dom in ("ollama", "anthropic", "probe_agent"):
        e = storage_entry(dom)
        if not e:
            print(f"{dom}: (not configured)")
            continue
        print(f"{dom}: title={e.get('title')!r} data={json.dumps(e.get('data'), ensure_ascii=False)}")
        for s in e.get("subentries", []):
            print(f"    {s.get('subentry_type')} {s.get('title')!r} "
                  f"llm_hass_api={ (s.get('data') or {}).get('llm_hass_api') } "
                  f"data={json.dumps(s.get('data'), ensure_ascii=False)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--skip-anthropic", action="store_true",
                    help="do not read/use the Anthropic key; set up Ollama only")
    ap.add_argument("--anthropic-only", action="store_true",
                    help="create ONLY the Anthropic entry and merge its defaults "
                         "into evidence/integration_defaults.json, leaving the "
                         "already-captured Ollama default untouched")
    args = ap.parse_args()
    if not fs.ha_is_up():
        print("HA not reachable on 127.0.0.1:8123.", file=sys.stderr)
        return 1
    if args.status:
        status()
        return 0

    if args.anthropic_only:
        ensure_anthropic()
        time.sleep(1.0)
        path = EVID / "integration_defaults.json"
        defaults = json.loads(path.read_text()) if path.exists() else {}
        ac = capture_defaults().get("anthropic")
        if ac:
            defaults["anthropic"] = ac
            path.write_text(json.dumps(defaults, ensure_ascii=False, indent=2) + "\n")
            print("merged anthropic defaults into evidence/integration_defaults.json")
            for s in ac["subentries"]:
                print(f"  anthropic {s['subentry_type']}: llm_hass_api={s['llm_hass_api']}")
        return 0

    eid_ollama = ensure_ollama()
    if not args.skip_anthropic:
        ensure_anthropic()
    time.sleep(1.0)

    defaults = capture_defaults()
    EVID.mkdir(parents=True, exist_ok=True)
    (EVID / "integration_defaults.json").write_text(
        json.dumps(defaults, ensure_ascii=False, indent=2) + "\n")
    print("wrote evidence/integration_defaults.json (defaults, before any change)")

    deviation = apply_ollama_device_control(eid_ollama)
    dev_path = EVID / "integration_ollama_deviation.json"
    dev_path.write_text(json.dumps({
        "integration": "ollama",
        "change": "enable Device control on the conversation subentry",
        "field": "llm_hass_api",
        "default": deviation.get("before"),
        "after_deviation": deviation.get("after"),
        "note": "Ollama's conversation subentry has no llm_hass_api by default "
                "(no device control); this run set it to [assist]. Anthropic, by "
                "contrast, sets llm_hass_api=[assist] by default (see "
                "integration_defaults.json).",
    }, ensure_ascii=False, indent=2) + "\n")
    print(f"ollama device-control deviation: {deviation}")
    print("wrote evidence/integration_ollama_deviation.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
