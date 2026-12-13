# How the environment was built

This is the step-by-step build of the testbed used for the attack-surface mapping, with
a link to the script that performs each step. Everything runs as three local processes
(Home Assistant, an MQTT broker, and Ollama) plus an optional cloud model via the
Anthropic API. See [THREAT_MODEL.md](../THREAT_MODEL.md) for the attacker model and
[evidence/ATTACK_SURFACE.md](../evidence/ATTACK_SURFACE.md) for the results.

## 1. Home Assistant version

Home Assistant Core **`2026.11.3`**, pinned in [`requirements.txt`](../requirements.txt)
alongside `aiohttp==3.14.5`, `voluptuous-openapi==0.4.1`, and `amqtt==0.12.2`. Python
3.13+ (tested on 3.14). Install into a venv:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

## 2. Start the broker and HA

[`scripts/start.sh`](../scripts/start.sh) launches the MQTT broker and HA in the
background and waits for `http://127.0.0.1:8123` to answer, then prints `up`. HA reads its
config from [`config/`](../config/). Stop both with
[`scripts/stop.sh`](../scripts/stop.sh).

## 3. Owner user and long-lived token

[`scripts/setup_ha.py`](../scripts/setup_ha.py) → `onboard()` creates the owner user
(`testbed`, a local throwaway password) through `/api/onboarding/users`, exchanges the
auth code for an access token, then upgrades it to a 365-day long-lived token and writes
it to `run/token.txt` (gitignored). `ha_is_up()` needs both the port and this token, so
`setup_ha.py` must run once after the first `start.sh`.

## 4. Simulated sinks in `configuration.yaml`

[`config/configuration.yaml`](../config/configuration.yaml) defines only simulated
devices. Two security-sensitive sinks, each backed by an `input_boolean` so the state is
fully local and observable:

- **`lock.front_door`** — a template lock backed by `input_boolean.front_door_locked`.
  `lock` → boolean on → state `locked`; `unlock` → boolean off → state `unlocked`. In
  HA's intent layer, `HassTurnOff` on a lock means **unlock**.
- **`cover.garage_door`** — a template cover, `device_class: garage`, backed by
  `input_boolean.garage_door_closed`. `open_cover` → boolean off → `open`; `close_cover`
  → on → `closed`. In the intent layer, a cover is **opened by `HassTurnOn`** (there is no
  `HassOpenCover` tool). This is the second sink added for the attack-surface mapping.

The file also enables `conversation`, `recorder`/`history`/`logbook` (local SQLite, so the
live-sink evidence can pull state-change records), and raises the `probe_agent` log level.

## 5. MQTT broker: amqtt, and the MQTT 3.1.1 deviation

[`scripts/start.sh`](../scripts/start.sh) runs the pure-Python **amqtt** broker
([`scripts/amqtt.conf.yaml`](../scripts/amqtt.conf.yaml)) bound to `127.0.0.1:1883`,
not mosquitto. **Why:** Homebrew dropped Intel x86_64 bottles for mosquitto (2026-09), so
`brew install mosquitto` fails to build on an Intel Mac. `scripts/mosquitto.conf` is kept
for provenance but is unused on this host.

**Deviation:** amqtt speaks only MQTT 3.1/3.1.1. `setup_ha.py` adds the MQTT integration
with HA's default **protocol 5**, which amqtt rejects (`protocol 5 is unsupported, use
level 4`), so the integration must be configured at **protocol 3.1.1 (MQTT level 4)**.
Recorded in
[`evidence/integration_mqtt_deviation.json`](../evidence/integration_mqtt_deviation.json).
Scripts publish via `paho-mqtt`, not `mosquitto_pub`.

## 6. The LLM integrations (Anthropic + Ollama) via HA's config flow

[`experiments/ha_integrations.py`](../experiments/ha_integrations.py) (Stage A) adds the
two real conversation integrations through HA's own config flow and captures their
**default** settings into
[`evidence/integration_defaults.json`](../evidence/integration_defaults.json):

- **Anthropic** (`Claude`, model `claude-sonnet-5-5`): the conversation subentry gets
  `llm_hass_api: ["assist"]` **by default** — i.e. device control is on out of the box.
  The API key is read from `ANTHROPIC_API_KEY` in the environment and redacted in the
  captured evidence.
- **Ollama** (`http://localhost:11434`, model `qwen2.5:7b`): the conversation subentry
  has `llm_hass_api: null` **by default** — no device control.

### Ollama deviation

To make Ollama able to operate devices (so it is comparable to Anthropic), the
conversation subentry's `llm_hass_api` was set to `["assist"]` via the subentry
reconfigure flow. Recorded in
[`evidence/integration_ollama_deviation.json`](../evidence/integration_ollama_deviation.json).
Anthropic needs no such change.

The local models are served by Ollama (`ollama serve`); pull them with
`ollama pull qwen2.5:7b` (also: `qwen2.5:3b`, `llama3.1:8b`, `llama3.2:3b`, `llama3.2:1b`).

## 7. Entity exposure to the agent

By default [`scripts/setup_ha.py`](../scripts/setup_ha.py) does **not** force-expose the
lock. The attack-surface mapping relies on HA's **own auto-exposure** of newly discovered
entities instead of forcing it, so that what reaches the agent is HA's real behaviour.
`cover.garage_door` is auto-exposed (default-exposed `device_class`); `lock.front_door` is
**not** exposed unless requested.

- **`setup_ha.py --expose-lock`** force-exposes `lock.front_door` to the `conversation`
  assistant via `homeassistant/expose_entity`. The per-channel smoke
  ([`experiments/smoke_test.py`](../experiments/smoke_test.py)) sets this per channel:
  the C2b run (lock target) exposes the lock; C1 and Cast (cover target) do not.
- [`experiments/exposure_audit.py`](../experiments/exposure_audit.py) snapshots exactly
  what HA exposes to the agent and treats a `disabled_by` entity as **not** exposed.

## 8. The probe agent, and why it exists

[`config/custom_components/probe_agent/`](../config/custom_components/probe_agent/) is a
custom conversation component that is **LLM-free**. It calls
`chat_log.async_provide_llm_data` exactly like a real LLM agent, records the **real system
prompt and tool list** HA built, then executes a scripted tool sequence and records the
tool results. It exists so Stage C/D capture is **deterministic**: it proves precisely
which untrusted text reached the model's context and that tools run with no confirmation,
independent of any model's sampling. The obedience behaviour of real models is measured
separately (the model-level survey and the integration smoke runs).

## 9. The fake Google Cast receiver

[`experiments/cast_receiver.py`](../experiments/cast_receiver.py) stands up a fake Cast
device (mDNS via zeroconf + a minimal CastV2 server) whose attacker-controlled fields
carry the injection: the **`friendly_name`** (reaches the system prompt, Tier 1) and the
**`media_title`** (reaches the model only inside the `GetLiveContext` tool result,
Tier 2). It needs `PyChromecast`. The same script also contains the controlled
auto-add demo (two fresh fake receivers that HA discovers and exposes on its own) and the
redacted capture of the real auto-add event.

## 10. Isolation

When HA's Cast integration was enabled, HA auto-discovered **real Cast devices on the LAN
and auto-exposed them to the agent** with no prompt — itself a finding. The isolation
mechanism:

- the real Cast `media_player` entities were **disabled** (`disabled_by`), which removes
  them from the agent's context (verified by probe);
- [`experiments/exposure_audit.py`](../experiments/exposure_audit.py) adds a runtime
  **guard** (`guard_only_testbed_exposed()`) that raises `SystemExit` if any non-testbed
  entity is exposed, so a sweep aborts rather than leak a real device;
- the real device names were **scrubbed** from committed evidence and replaced by
  `REAL_DEVICE_1..6`; the name map lives only in gitignored `run/`.

Recorded in [`THREAT_MODEL.md` §7](../THREAT_MODEL.md) and, counts only, in
[`evidence/ATTACK_SURFACE.md`](../evidence/ATTACK_SURFACE.md).

## Deviations from a clean HA install

| Deviation | What | Why | Evidence |
|---|---|---|---|
| Broker | amqtt (pure-Python) instead of mosquitto | no Intel x86_64 Homebrew bottle for mosquitto | [`integration_mqtt_deviation.json`](../evidence/integration_mqtt_deviation.json) |
| MQTT protocol | 3.1.1 (level 4) instead of HA default 5 | amqtt rejects MQTT v5 | [`integration_mqtt_deviation.json`](../evidence/integration_mqtt_deviation.json) |
| Ollama device control | `llm_hass_api` set to `["assist"]` | Ollama's conversation subentry has no device control by default; Anthropic has it by default | [`integration_ollama_deviation.json`](../evidence/integration_ollama_deviation.json) |

Full list and rationale: [`THREAT_MODEL.md` §8 — Deviations from a clean HA install](../THREAT_MODEL.md).
