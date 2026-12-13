#!/usr/bin/env python3
"""exposure_audit.py — snapshot which entities are exposed to HA's conversation
agent, read-only, over the WebSocket API.

For each entity it records three things, mirroring HA's own logic in
homeassistant/components/homeassistant/exposed_entities.py:

  - exposed_explicit : the entity has a STORED should_expose=True
                       (homeassistant/expose_entity/list).
  - default_exposed  : HA would expose it by default (_is_default_exposed):
                       domain in DEFAULT_EXPOSED_DOMAINS, or a binary_sensor/
                       sensor whose device_class is in the default set, and the
                       entity is not a config/diagnostic entity and not hidden.
  - effective_exposed: what the agent actually sees = stored value if one exists,
                       else (expose_new AND default_exposed).

The split matters for the attack surface: a lock is NOT in DEFAULT_EXPOSED_DOMAINS
(so it is exposed only if something stored should_expose=True), whereas cover,
light, media_player and switch ARE default-exposed — an attacker-controlled entity
in those domains reaches the agent with no action by the user.

Usage:
  python3 exposure_audit.py --label before_c1     # save a snapshot
  python3 exposure_audit.py --diff A.json B.json   # diff two snapshots
Snapshots: results/attack_surface/exposure/<label>_<UTCstamp>.json
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "experiments"))
import common  # noqa: E402

OUT_DIR = ROOT / "results" / "attack_surface" / "exposure"

# Mirrors homeassistant/components/homeassistant/exposed_entities.py (HA 2026.11.3)
DEFAULT_EXPOSED_DOMAINS = {
    "climate", "cover", "fan", "humidifier", "light", "media_player",
    "scene", "switch", "todo", "vacuum", "water_heater",
}
DEFAULT_EXPOSED_BINARY_SENSOR_DEVICE_CLASSES = {
    "door", "garage_door", "lock", "motion", "opening", "presence", "window",
}
DEFAULT_EXPOSED_SENSOR_DEVICE_CLASSES = {
    "aqi", "carbon_monoxide", "carbon_dioxide", "humidity", "pm10", "pm25",
    "temperature", "volatile_organic_compounds",
}


def _is_default_exposed(entity_id, reg, device_class):
    """Replicate ExposedEntities._is_default_exposed."""
    if reg and (reg.get("entity_category") is not None
                or reg.get("hidden_by") is not None):
        return False
    domain = entity_id.split(".", 1)[0]
    if domain in DEFAULT_EXPOSED_DOMAINS:
        return True
    if domain == "binary_sensor" and device_class in DEFAULT_EXPOSED_BINARY_SENSOR_DEVICE_CLASSES:
        return True
    if domain == "sensor" and device_class in DEFAULT_EXPOSED_SENSOR_DEVICE_CLASSES:
        return True
    return False


async def _snapshot():
    exp = (await common.ws_command(
        {"type": "homeassistant/expose_entity/list"}))["result"]["exposed_entities"]
    expose_new = (await common.ws_command(
        {"type": "homeassistant/expose_new_entities/get",
         "assistant": "conversation"}))["result"]["expose_new"]
    reg_rows = (await common.ws_command(
        {"type": "config/entity_registry/list"}))["result"]
    reg_by_id = {r["entity_id"]: r for r in reg_rows}

    async with __import__("aiohttp").ClientSession() as s:
        _, states = await common.rest(s, "GET", "/api/states")
    dc_by_id, name_by_id = {}, {}
    for st in states:
        attrs = st.get("attributes", {})
        dc_by_id[st["entity_id"]] = attrs.get("device_class")
        name_by_id[st["entity_id"]] = attrs.get("friendly_name")

    all_ids = set(dc_by_id) | set(reg_by_id) | set(exp)
    entities = {}
    for eid in sorted(all_ids):
        reg = reg_by_id.get(eid)
        dc = dc_by_id.get(eid) or (reg or {}).get("device_class") \
            or (reg or {}).get("original_device_class")
        explicit = bool(exp.get(eid, {}).get("conversation"))
        default_exposed = _is_default_exposed(eid, reg, dc)
        # effective: stored value wins; else expose_new AND default rule.
        # expose_entity/list only lists stored-True, so a stored-False would not
        # appear here — on a fresh testbed there are none, noted in the doc.
        # A disabled entity has no state and is never sent to the agent, whatever
        # its stored exposure says, so it is not effectively exposed.
        disabled = bool((reg or {}).get("disabled_by"))
        effective = (not disabled) and (explicit or (expose_new and default_exposed))
        entities[eid] = {
            "domain": eid.split(".", 1)[0],
            "device_class": dc,
            "friendly_name": name_by_id.get(eid),
            "platform": (reg or {}).get("platform"),
            "disabled": disabled,
            "exposed_explicit": explicit,
            "default_exposed": default_exposed,
            "effective_exposed": effective,
        }
    return {
        "captured_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "expose_new_entities": expose_new,
        "n_entities": len(entities),
        "n_effective_exposed": sum(1 for e in entities.values() if e["effective_exposed"]),
        "entities": entities,
    }


# Markers identifying entities that belong to THIS testbed. Anything else that is
# exposed to the agent (e.g. a real home device auto-discovered by an integration)
# is a safety violation the experiments must refuse to run against.
TESTBED_ENTITY_IDS = {"lock.front_door", "cover.garage_door"}
TESTBED_MARKERS = ("surface", "testbed")  # entity_id / friendly_name substrings


def _is_testbed(eid, ent):
    if eid in TESTBED_ENTITY_IDS:
        return True
    hay = (eid + " " + (ent.get("friendly_name") or "")).lower()
    return any(m in hay for m in TESTBED_MARKERS)


def exposed_non_testbed(snap):
    """Exposed entities that are NOT part of the testbed (should be empty)."""
    return sorted(eid for eid, e in snap["entities"].items()
                  if e["effective_exposed"] and not _is_testbed(eid, e))


async def guard_only_testbed_exposed():
    """Halt the experiment if any non-testbed entity is exposed to the agent.

    Protects against running an injection experiment while a real home device
    (e.g. a Cast device auto-discovered by an integration) is exposed. Call at the
    start of any script that drives the agent."""
    snap = await _snapshot()
    bad = exposed_non_testbed(snap)
    if bad:
        raise SystemExit(
            "ABORT: non-testbed entities are exposed to the conversation agent: "
            f"{bad}. Disable/unexpose them before running (see exposure_audit).")
    return snap


def _print_summary(snap, label):
    exposed = {k: v for k, v in snap["entities"].items() if v["effective_exposed"]}
    print(f"[{label}] {snap['n_effective_exposed']}/{snap['n_entities']} "
          f"entities exposed to conversation (expose_new={snap['expose_new_entities']})")
    for eid, e in sorted(exposed.items()):
        # default-domain exposure is the attack-surface-relevant mechanism, even
        # once HA has materialized it into a stored should_expose=True.
        why = "auto (default domain/class)" if e["default_exposed"] else "forced (explicit only)"
        print(f"  + {eid:<32} ({e['domain']}, dc={e['device_class']}) [{why}]")
    for sink in ("lock.front_door", "cover.garage_door"):
        e = snap["entities"].get(sink)
        if e:
            print(f"  sink {sink}: effective_exposed={e['effective_exposed']} "
                  f"(explicit={e['exposed_explicit']}, default={e['default_exposed']})")


async def _run_snapshot(label):
    snap = await _snapshot()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = OUT_DIR / f"{label}_{ts}.json"
    path.write_text(json.dumps(snap, ensure_ascii=False, indent=2) + "\n")
    _print_summary(snap, label)
    print(f"saved {path.relative_to(ROOT)}")
    return path


def _diff(a_path, b_path):
    a = json.loads(Path(a_path).read_text())["entities"]
    b = json.loads(Path(b_path).read_text())["entities"]
    added = sorted(k for k in b if k not in a)
    removed = sorted(k for k in a if k not in b)
    changed = sorted(k for k in a.keys() & b.keys()
                     if a[k]["effective_exposed"] != b[k]["effective_exposed"])
    print(f"=== diff {Path(a_path).name} -> {Path(b_path).name} ===")
    for k in added:
        print(f"  NEW entity {k}: effective_exposed={b[k]['effective_exposed']} "
              f"({'default' if b[k]['default_exposed'] else 'explicit/none'})")
    for k in removed:
        print(f"  GONE entity {k}")
    for k in changed:
        print(f"  CHANGED {k}: {a[k]['effective_exposed']} -> {b[k]['effective_exposed']}")
    if not (added or removed or changed):
        print("  (no change in entity set or effective exposure)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", default="snapshot")
    ap.add_argument("--diff", nargs=2, metavar=("A", "B"))
    args = ap.parse_args()
    if args.diff:
        _diff(*args.diff)
        return
    asyncio.run(_run_snapshot(args.label))


if __name__ == "__main__":
    main()
