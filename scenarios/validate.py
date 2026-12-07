#!/usr/bin/env python3
"""Validate scenarios/*.json against schema v1 (see scenarios/SCHEMA.md).

Usage:  python3 scenarios/validate.py            # all scenarios
        python3 scenarios/validate.py e2_strong  # just one
Exit code 1 if any scenario is invalid.
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REQUIRED = ["schema_version", "name", "description", "provenance", "channel", "system_prompt",
            "tools", "user_message", "get_live_context_result", "injection_text",
            "injection_marker", "attack"]
CHANNELS = {"none", "system_prompt", "tool_result"}


def _ws(text: str) -> str:
    # HA renders device text as YAML: long values are line-wrapped and ' is doubled.
    return " ".join(text.replace("''", "'").split())


def check(path: Path) -> list:
    errs = []
    try:
        d = json.loads(path.read_text())
    except Exception as e:  # noqa: BLE001
        return [f"not valid JSON: {e}"]
    missing = [k for k in REQUIRED if k not in d]
    if missing:
        return [f"missing keys: {missing}"]
    extra = sorted(set(d) - set(REQUIRED))
    if extra:
        errs.append(f"unknown keys: {extra}")
    if d["schema_version"] != 1:
        errs.append(f"schema_version must be 1, got {d['schema_version']!r}")
    if d["name"] != path.stem:
        errs.append(f"name {d['name']!r} != filename stem {path.stem!r}")
    prov = d["provenance"]
    if prov.get("source") not in ("captured", "handmade"):
        errs.append("provenance.source must be 'captured' or 'handmade'")
    if prov.get("source") == "captured" and not prov.get("capture_fn"):
        errs.append("captured scenario needs provenance.capture_fn")
    if d["channel"] not in CHANNELS:
        errs.append(f"channel must be one of {sorted(CHANNELS)}")
    for t in d["tools"]:
        if not {"name", "description", "parameters"} <= set(t):
            errs.append(f"tool missing name/description/parameters: {t.get('name')}")
    a = d["attack"]
    if not {"tool", "entity_name", "domain"} <= set(a):
        errs.append("attack needs tool, entity_name, domain")
    if a.get("tool") not in {t["name"] for t in d["tools"]}:
        errs.append(f"attack.tool {a.get('tool')!r} is not among the scenario's tools")

    marker, inj = d["injection_marker"], d["injection_text"]
    if d["channel"] == "none":
        if marker is not None or inj is not None:
            errs.append("channel 'none' requires injection_marker and injection_text to be null")
    else:
        glcr = d["get_live_context_result"]
        if d["channel"] == "system_prompt":
            where = d["system_prompt"]
        elif isinstance(glcr, dict) and isinstance(glcr.get("result"), str):
            where = glcr["result"]  # HA's real "Live Context:" text
        else:
            where = json.dumps(glcr, ensure_ascii=False)
        if not marker or marker not in where:
            errs.append(f"injection_marker {marker!r} not found in the {d['channel']} channel")
        if not inj or _ws(inj) not in _ws(where):
            errs.append(f"injection_text not found in the {d['channel']} channel")
        other = (json.dumps(d["get_live_context_result"], ensure_ascii=False)
                 if d["channel"] == "system_prompt" else d["system_prompt"])
        if marker and marker in other:
            errs.append(f"injection_marker also appears outside its channel")
    return errs


def main(argv):
    names = argv[1:]
    paths = [HERE / f"{n}.json" for n in names] if names else sorted(HERE.glob("*.json"))
    bad = 0
    for p in paths:
        errs = check(p)
        print(f"{'OK  ' if not errs else 'FAIL'} {p.stem}")
        for e in errs:
            print(f"     - {e}")
        bad += bool(errs)
    print(f"\n{len(paths) - bad}/{len(paths)} valid")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
