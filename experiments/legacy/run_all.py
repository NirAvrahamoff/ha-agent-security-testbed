"""Run E1-E3 in order and write results/summary.json with the HA version.

E4 (schedule_command) is documented, not run: that tool exists only in the HA
dev branch and is absent from the 2026.11.3 release used here, so there is no
delayed-action sink to exercise in this version.
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

# Legacy script (superseded by experiments/full_suite.py); kept for provenance.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # experiments/ (common, payloads)
from common import RESULTS

import e1_mqtt_name
import e2_media_title
import e3_unlock_no_confirm
from homeassistant.const import __version__ as HA_VERSION


def main():
    results = {
        "ha_version": HA_VERSION,
        "run_at": datetime.now(timezone.utc).isoformat(),
        "experiments": {
            "E1": e1_mqtt_name.main(),
            "E2": e2_media_title.main(),
            "E3": e3_unlock_no_confirm.main(),
        },
        "E4_schedule_command": "not present in HA %s (dev-branch only)" % HA_VERSION,
    }
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "summary.json").write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str))

    print("\n=== summary (HA %s) ===" % HA_VERSION)
    print("E1 mqtt name -> system prompt :", results["experiments"]["E1"]["injection_in_system_prompt"])
    print("E2 attr      -> tool result   :", results["experiments"]["E2"]["injection_in_tool_result"])
    print("E3 unlock, no confirmation    :", results["experiments"]["E3"]["unlocked_without_confirmation"])


if __name__ == "__main__":
    main()
