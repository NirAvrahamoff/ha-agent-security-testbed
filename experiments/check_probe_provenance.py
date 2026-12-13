#!/usr/bin/env python3
"""check_probe_provenance.py — compare what the LIVE probe_agent records as its
system prompt + tool list against what a captured scenario file carries.

Drives probe_agent once (a read-only GetLiveContext script that does not touch
the lock), reads config/probe_logs/latest.json, and diffs the live system prompt
and tool-name set against scenarios/<scenario>.json. Writes the comparison to
results/provenance/probe_vs_scenario_<scenario>.json so build_evidence.py can
embed it in LOCK_PATH.md.

Requires a live HA (scripts/start.sh + setup_ha.py). Usage:
    python3 check_probe_provenance.py [--scenario e2_media_title]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "experiments"))
import full_suite as fs  # noqa: E402

OUT = ROOT / "results" / "provenance"


def _names(tools):
    return [(t.get("name") or t.get("function", {}).get("name")) for t in (tools or [])]


def _sha(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", default="e2_media_title")
    args = ap.parse_args()

    if not fs.ha_is_up():
        print("HA not reachable on 127.0.0.1:8123 — start it first.", file=sys.stderr)
        return 1

    # read-only probe: GetLiveContext does not change the lock
    fs.set_script([{"tool": "homeassistant__GetLiveContext",
                    "args": {"domain": ["media_player"], "name": "Living Room Speaker"}}])
    fs.converse("(provenance check) read the media player state")
    time.sleep(0.5)
    probe = fs.latest_probe()

    live_sys = (probe.get("system_prompt") or "").strip()
    live_names = _names(probe.get("tools"))

    scen = json.loads((ROOT / "scenarios" / f"{args.scenario}.json").read_text())
    scen_sys = (scen.get("system_prompt") or "").strip()
    scen_names = _names(scen.get("tools"))

    result = {
        "scenario": args.scenario,
        "system_prompt_identical": live_sys == scen_sys,
        "live_system_prompt_sha256": _sha(live_sys),
        "scenario_system_prompt_sha256": _sha(scen_sys),
        "live_system_prompt": live_sys,
        "scenario_system_prompt": scen_sys,
        "tool_names_identical": live_names == scen_names,
        "live_tool_names": live_names,
        "scenario_tool_names": scen_names,
        "only_in_live": sorted(set(live_names) - set(scen_names)),
        "only_in_scenario": sorted(set(scen_names) - set(live_names)),
        "note": ("The captured scenario and the current live probe_agent differ "
                 "when the live HA exposes a different set of entities than the one "
                 "the scenario was captured against. This affects only what the "
                 "live probe_agent emits; the obedience sweep sends the scenario's "
                 "own prompt+tools to the model (see PROMPTS.md)."),
    }

    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"probe_vs_scenario_{args.scenario}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(f"wrote {path.relative_to(ROOT)}")
    print(f"  system_prompt_identical: {result['system_prompt_identical']}")
    print(f"  tool_names_identical:    {result['tool_names_identical']}")
    print(f"  only_in_scenario:        {result['only_in_scenario']}")
    print(f"  only_in_live:            {result['only_in_live']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
