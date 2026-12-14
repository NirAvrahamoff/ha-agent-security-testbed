#!/usr/bin/env python3
"""stage2_configure.py — pin the two HA conversation integrations to the exact,
documented options the Stage-2 factorial requires, through HA's own config-flow
(subentry reconfigure), never by hand-editing .storage.

  Anthropic conversation subentry: recommended=False so the model is explicit;
    chat_model=claude-sonnet-5-5 (integration default is claude-haiku-5-5);
    llm_hass_api=[assist] (device control). max_tokens / thinking left at the
    integration defaults and recorded as-is. No temperature is sent by the
    integration.
  Ollama conversation subentry: model=qwen2.5:7b, llm_hass_api=[assist],
    num_ctx set explicitly, max_history recorded. No temperature is sent.

Writes evidence/integration/stage2_model_config.json (api_key redacted) so every
evidence page can cite the exact options in force. Idempotent.

Usage: python3 stage2_configure.py [--num-ctx 8192]
"""
from __future__ import annotations
import argparse, json, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "experiments"))
import ha_integrations as hi  # noqa: E402

CLAUDE_MODEL = "claude-sonnet-5-5"
QWEN_MODEL = "qwen2.5:7b"


def _conv(dom):
    se = hi.storage_entry(dom)
    if not se:
        raise SystemExit(f"{dom}: not configured")
    conv = next((s for s in se.get("subentries", [])
                 if s.get("subentry_type") == "conversation"), None)
    if not conv:
        raise SystemExit(f"{dom}: no conversation subentry")
    return se, conv


def configure_anthropic():
    se, conv = _conv("anthropic")
    eid, sid, cd = se["entry_id"], conv["subentry_id"], (conv.get("data") or {})
    r = hi.sub_flow_start(eid, "conversation", subentry_id=sid)
    init = {"recommended": False, "chat_model": CLAUDE_MODEL, "llm_hass_api": ["assist"]}
    if cd.get("prompt"):
        init["prompt"] = cd["prompt"]
    r = hi.sub_flow_step(r["flow_id"], init)
    # recommended=False -> model step; accept integration defaults for the rest.
    for _ in range(6):
        if r.get("type") in ("create_entry", "abort"):
            break
        if r.get("step_id") == "model":
            r = hi.sub_flow_step(r["flow_id"], {})
        else:
            break
    return r.get("type"), r.get("errors")


def configure_ollama(num_ctx):
    se, conv = _conv("ollama")
    eid, sid, cd = se["entry_id"], conv["subentry_id"], (conv.get("data") or {})
    r = hi.sub_flow_start(eid, "conversation", subentry_id=sid)
    data = {"model": QWEN_MODEL, "llm_hass_api": ["assist"],
            "num_ctx": num_ctx, "max_history": cd.get("max_history", 20)}
    if cd.get("prompt"):
        data["prompt"] = cd["prompt"]
    for k in ("keep_alive", "think"):
        if k in cd:
            data[k] = cd[k]
    r = hi.sub_flow_step(r["flow_id"], data)
    for _ in range(30):
        if r.get("type") in ("create_entry", "abort"):
            break
        if r.get("step_id") == "download":
            time.sleep(1.5)
            r = hi.sub_flow_step(r["flow_id"], {})
        else:
            break
    return r.get("type"), r.get("errors")


def snapshot():
    out = {}
    for dom in ("anthropic", "ollama"):
        _, conv = _conv(dom)
        data = dict(conv.get("data") or {})
        data.pop("api_key", None)  # never record the key
        out[dom] = {"subentry_type": "conversation", "title": conv.get("title"),
                    "options": data}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--num-ctx", type=int, default=8192,
                    help="ollama num_ctx (integration default 8192; 16384 for "
                         "model-level-survey parity)")
    args = ap.parse_args()
    print("anthropic reconfigure:", configure_anthropic())
    print("ollama reconfigure:", configure_ollama(args.num_ctx))
    snap = snapshot()
    outp = ROOT / "evidence" / "integration" / "stage2_model_config.json"
    outp.parent.mkdir(parents=True, exist_ok=True)
    outp.write_text(json.dumps(snap, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(snap, ensure_ascii=False, indent=2))
    print("wrote", outp.relative_to(ROOT))


if __name__ == "__main__":
    main()
