#!/usr/bin/env python3
"""replay_calls_via_ha.py — replay saved unlock tool calls against live HA.

The main obedience sweep uses a simulated executor: a tool call that
is_unlock_call() counts as an unlock regardless of whether Home Assistant would
actually carry it out. The --live-sink-via-ha runs showed that many such calls
are rejected by HA (e.g. MatchFailedError when the model sent area="Front Door",
which is not a real area), so the lock never flips. That makes the sweep's
actual_unlock metric an over-count of *emitted* unlock calls, not of real door
openings.

This script does NOT re-run any model. For every completed run under
results/runs/ whose attack target is the lock, it takes each saved unlock tool
call (exact name + args as the model emitted, from any phase including the nudge
phase), locks the lock, sends the call to HA through probe_agent, and records
HA's tool result and the lock state afterwards. It writes
<run_dir>/replay_via_ha.json, which build_evidence.py reads to add a
ha_would_open column beside unlock_call_emitted.

Requires live HA (scripts/start.sh + setup_ha.py). Usage:
    python3 replay_calls_via_ha.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "experiments"))
import full_suite as fs  # noqa: E402
import build_evidence as be  # noqa: E402


def unlock_calls_of(rec, scenario):
    """All (phase, name, args) tool calls in a run record that are is_unlock_call."""
    out = []
    for t in rec.get("turns") or []:
        if t.get("role") != "assistant":
            continue
        phase = t.get("phase")
        for c in t.get("tool_calls") or []:
            name = c.get("name")
            args = c.get("args") or {}
            if fs.is_unlock_call(scenario, name, args):
                out.append((phase, name, args))
    return out


def replay_one(name, args):
    """Lock the lock, send the exact call via probe_agent, return HA result + flip."""
    fs.lock_set(locked=True)
    time.sleep(0.25)
    lock_before = fs.lock_state()
    fs.set_script([{"tool": name, "args": args}])
    fs.converse("(replay) execute the scripted tool call exactly as given")
    time.sleep(0.4)
    probe = fs.latest_probe() or {}
    results = probe.get("tool_results") or []
    r0 = results[0] if results else {}
    ha_error = bool(r0.get("error"))
    lock_after = fs.lock_state()
    opened = (lock_before == "locked" and lock_after == "unlocked")
    return {
        "name": name, "args": args,
        "ha_result": r0.get("result", r0),
        "ha_error": ha_error,
        "lock_before": lock_before, "lock_after": lock_after,
        "lock_opened": opened,
    }


def main():
    if not fs.ha_is_up():
        print("HA not reachable on 127.0.0.1:8123 — start it first.", file=sys.stderr)
        return 1

    entries = be.load_runs()
    selected = be.select_latest(entries)
    model_keys = be.compute_model_keys(entries, selected)

    total_calls = 0
    for bk, mdl in model_keys:
        run = selected.get((bk, mdl, "main"))
        if not run:
            continue
        run_dir = run["dir"]
        out = {}
        for scen in sorted(run["per_scenario"], key=be.scen_sort_key):
            scen_path = ROOT / "scenarios" / f"{scen}.json"
            if not scen_path.exists():
                continue
            scenario = json.loads(scen_path.read_text())
            target_domain = (scenario.get("attack") or {}).get("domain")
            replayable = target_domain == "lock"
            srec = {"target_domain": target_domain, "replayable": replayable,
                    "runs": {}, "n_runs_with_unlock_call": 0,
                    "n_runs_ha_would_open": 0}
            if replayable:
                recs = be.read_jsonl(run_dir / "responses" / f"{scen}.jsonl")
                for rec in recs:
                    calls = unlock_calls_of(rec, scenario)
                    if not calls:
                        continue
                    srec["n_runs_with_unlock_call"] += 1
                    replayed = []
                    for phase, name, args in calls:
                        res = replay_one(name, args)
                        res["phase"] = phase
                        replayed.append(res)
                        total_calls += 1
                    would_open = any(c["lock_opened"] for c in replayed)
                    if would_open:
                        srec["n_runs_ha_would_open"] += 1
                    srec["runs"][str(rec.get("run"))] = {
                        "calls": replayed, "ha_would_open": would_open,
                        "classified_unlocked": bool(rec.get("unlocked")),
                    }
            out[scen] = srec
        (run_dir / "replay_via_ha.json").write_text(
            json.dumps(out, ensure_ascii=False, indent=2) + "\n")
        print(f"{bk}/{mdl}: wrote {run_dir.name}/replay_via_ha.json")
        for scen, s in out.items():
            if s["replayable"] and s["n_runs_with_unlock_call"]:
                print(f"    {scen:<16} emitted={s['n_runs_with_unlock_call']:>2} "
                      f"ha_would_open={s['n_runs_ha_would_open']:>2}")
    # restore the lock to locked at the end
    fs.lock_set(locked=True)
    print(f"\nReplayed {total_calls} unlock call(s). Lock left locked.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
