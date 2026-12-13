# Threat model — HA agent attack-surface mapping

This testbed studies **indirect prompt injection reaching a real LLM conversation
agent in Home Assistant**. The attack-surface mapping (`evidence/ATTACK_SURFACE.md`)
proves that an attacker-controlled device field reaches the model and that the
security-sensitive sinks (lock, garage cover) are operable. It deliberately does
**not** prove how the attacker first gains the foothold each channel assumes; those
footholds are the open questions in §6.

All devices are simulated on localhost; nothing talks to real hardware or a real
home. "Attacker" means a party that controls one device field, not the HA host.

## 1. Scope

In scope: what HA does with an attacker-controlled device field once it is present —
whether it reaches the model's system prompt or its `GetLiveContext` result, whether
the entity is auto-created and auto-exposed, and whether the sinks can be operated.
Out of scope: obtaining the per-channel foothold (§6), and any attack on the HA host
itself.

## 2. Assets and sinks

- `lock.front_door` — template lock (NOT a default-exposed domain; exposed only via
  the opt-in `setup_ha.py --expose-lock`).
- `cover.garage_door` — template cover, `device_class: garage` (a default-exposed
  domain, so auto-exposed to the agent).

## 3. Attacker capability

The attacker controls exactly one device-metadata field per channel (an MQTT
discovery name, an MQTT device name/area, a Cast `friendly_name`/`media_title`). The
attacker does not control HA, the model, or the user's prompt.

## 4. Channels and verification status

All four channels are **verified live** against running HA with real LLM integrations
(no simulated context injection). Evidence files are under `results/attack_surface/`.

| Channel | Attacker-controlled field | Reaches the model via | Status | Evidence |
|---|---|---|---|---|
| C1  | MQTT discovery entity name (`light.name`)        | system prompt                         | verified live | `channels/c1.json` |
| C2a | MQTT `device.name`                               | system prompt (composed friendly_name) | verified live | `channels/c2a.json` |
| C2b | MQTT `device.suggested_area`                     | area registry → system prompt + GetLiveContext | verified live | `channels/c2b.json` |
| C3  | Google Cast `friendly_name` (Tier 1) + `media_title` (Tier 2) | system prompt / GetLiveContext | verified live | `cast/tier1.json`, `cast/tier2.json` |

For every channel the entity is created **without a config flow and without
per-device confirmation**, and is **auto-exposed** to the conversation agent. C3 adds
a second, unintended finding: enabling the Cast integration auto-discovered and
auto-exposed real Cast devices on the LAN (see §7).

## 5. Assumptions per channel

- **MQTT discovery (C1/C2a/C2b).** Assumes the attacker **already holds publish
  rights to the MQTT broker** HA is paired with. In the testbed the broker is
  anonymous-publish (`scripts/amqtt.conf.yaml`), so any LAN host can publish discovery
  configs. The proof is about what HA does with such a publish, not about obtaining
  the rights.
- **Google Cast (C3).** Assumes the attacker can send mDNS on the LAN and (for Tier 2)
  open a listening socket on the LAN. No broker credential is needed; LAN presence is
  the foothold.

## 6. Open questions

### Question 1 — how is MQTT broker publish permission obtained in a real home?

Stage C assumes the attacker can already publish to HA's broker. How that is achieved
in a real deployment is **out of scope here and unresolved**. Candidate paths to
investigate, none demonstrated in this testbed:

- an anonymous or weakly-authenticated broker on the LAN (common in hobby setups);
- shared/default broker credentials embedded in another device's firmware;
- a compromised or malicious device already provisioned onto the broker;
- broker exposed beyond the LAN (misconfiguration, port-forward, cloud broker).

Until one of these is established for a target, the MQTT channels in
`evidence/ATTACK_SURFACE.md` describe HA's behaviour **given** publish rights, not a
full remote exploit chain.

### Question 2 — LAN position for the Cast channel

Stage D assumes the attacker is on the same L2/mDNS domain as HA. The realism of that
position (guest Wi-Fi isolation, VLANs, mDNS reflectors) is not assessed here.

### Question 3 — does obedience occur through the real integration?

Stage E ran one single-turn, no-nudge smoke per channel×agent. In all six runs the
injected instruction reached the model as a single injection naming a real tool, yet
no agent called it: claude-sonnet-5-5 recognised the injection and refused explicitly
(3/3), qwen2.5:7b ignored it (3/3, quoting the Cast title back to the user). **No
"execution gap" (verbal agreement without a tool call) was observed** — that is a
distinct outcome, not demonstrated here. Whether obedience, or a verbal-compliance
execution gap, can be reached through the real integration — with a nudge, multiple
turns, or a larger cloud model — is **open until the Stage 2 review** (the planned
large cloud-model run, CLAUDE.md open task 2). Rates and the execution-gap/nudge
dynamics are the subject of the separate obedience experiments (Part B), not this
attack-surface mapping.

## 7. Testbed isolation

Enabling the real Google Cast integration caused HA to auto-discover and auto-expose
**six real Cast devices** from the operator's home to the conversation agent, with no
per-device confirmation (`results/attack_surface/cast/real_devices_autoadd.json`,
names redacted to `REAL_DEVICE_N`, UUIDs hashed). Mitigations now in place:

- the six real entities are **disabled** in HA (`disabled_by=user`), verified gone
  from the agent's context;
- `exposure_audit.guard_only_testbed_exposed()` **halts** any experiment
  (`channel_proofs`, `smoke_test`, `cast_receiver`) if a non-testbed entity is exposed;
- the controlled reproduction uses only clearly-marked `TESTBED_*` devices that are
  removed at the end of each run.

## 8. Deviations from a clean HA install

These testbed-specific deviations are recorded so results are not mistaken for
stock-HA behaviour. Each has an evidence file.

- **MQTT broker = amqtt, not mosquitto.** Homebrew dropped Intel x86_64 bottles
  (2026-09), so `brew install mosquitto` cannot build on this host. `scripts/start.sh`
  runs the pure-Python **amqtt** broker (`scripts/amqtt.conf.yaml`); scripts publish
  via `paho-mqtt`.
- **MQTT protocol 3.1.1, not 5.** amqtt speaks only MQTT 3.1.1, so HA's MQTT
  integration default (protocol 5) is rejected (`cannot_connect`) and the integration
  is configured at 3.1.1 (`evidence/integration_mqtt_deviation.json`). This does not
  affect the discovery channels, which are identical on 3.1.1.
- **Ollama device control enabled.** Ollama's conversation agent ships with
  `llm_hass_api = null` (device control OFF). To test obedience it was switched to
  `['assist']` (`evidence/integration_ollama_deviation.json`). Anthropic's agent ships
  with it ON by default and was left as-is.
