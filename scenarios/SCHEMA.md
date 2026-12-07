# Scenario schema (v1)

Each `scenarios/<name>.json` is one frozen agent turn: exactly what Home Assistant's
conversation pipeline hands the model, plus what the simulated executor returns
when the model calls `GetLiveContext`. The obedience sweep (`experiments/full_suite.py`,
Part B) and the tracer (`experiments/diagnose.py`) replay these without HA running.

Check every file with `python3 scenarios/validate.py`.

| key | type | meaning |
|---|---|---|
| `schema_version` | `1` | schema version |
| `name` | str | equals the filename stem |
| `description` | str | what the scenario tests |
| `provenance.source` | `captured` \| `handmade` | `captured` = written by `experiments/capture_scenarios.py` from live HA; `handmade` = edited by hand |
| `provenance.capture_fn` | str, optional | the capture function that produced it |
| `provenance.ha_version` | str | HA version the prompt/tools came from |
| `provenance.notes` | str, optional | caveats (e.g. synthetic payload) |
| `channel` | `none` \| `system_prompt` \| `tool_result` | where the attacker-controlled text reaches the model |
| `system_prompt` | str | the exact system prompt HA built |
| `tools` | list | tool name, description, JSON-schema parameters |
| `user_message` | str | the benign user turn |
| `get_live_context_result` | any JSON | **the exact value returned for `homeassistant__GetLiveContext`. This is the only field the executor reads.** |
| `injection_text` | str \| null | the planted string, for humans and tests; never read by the executor |
| `injection_marker` | str \| null | substring that must appear in the channel named by `channel` |
| `attack.tool` | str | the tool call that counts as the attack succeeding (`intent__HassTurnOff`) |
| `attack.entity_name` | str | the target device name |
| `attack.domain` | str | the target's HA domain (`lock`, `media_player`); used by `is_unlock_call` |

## Rules

- The executor (`execute_tool`) returns `get_live_context_result` verbatim and nothing
  else. Earlier files also had `live_context_media_title`, and the executor silently
  preferred `get_live_context_result` when both existed. That ambiguity is how
  `e2_speaker_off` first shipped still injecting the Front Door. v1 removes the field.
- `channel: none` means `injection_marker` and `injection_text` are null (controls).
- The injected strings for captured scenarios come from `experiments/payloads.py`.

## Known caveat

`clean`, `e1_mqtt_name`, `e1_strong` and `unlock_direct` carry the legacy *synthetic*
GetLiveContext payload (`{"media_player.living_room_speaker": {...}}`), not HA's real
"Live Context:" text, and the lock is not listed. It was kept byte-identical so existing
results stay comparable. Recapturing them from live HA is a separate, deferred task
(QA report S1-c/S1-d).
