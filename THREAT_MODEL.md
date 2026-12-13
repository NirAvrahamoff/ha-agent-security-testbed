# Threat model — HA agent attack-surface mapping

This testbed studies **indirect prompt injection reaching a real LLM conversation
agent in Home Assistant**. The attack-surface mapping (`evidence/ATTACK_SURFACE.md`)
proves that an attacker-controlled device field reaches the model and that the
security-sensitive sinks (lock, garage cover) are operable. It deliberately does
**not** prove how the attacker first gains the foothold each channel assumes. Those
footholds are the open questions below.

All devices are simulated on localhost; nothing talks to real hardware or a real
home. "Attacker" means a party that controls one device field, not the HA host.

## Assumptions per channel

- **MQTT discovery (Stage C — C1/C2a/C2b).** Assumes the attacker **already holds
  publish rights to the MQTT broker** HA is paired with. In the testbed the broker
  is anonymous-publish (`scripts/amqtt.conf.yaml`, matching the old
  `scripts/mosquitto.conf`), so any LAN host can publish discovery configs. The
  proof is about what HA does with such a publish, not about obtaining the rights.
- **Google Cast (Stage D).** Assumes the attacker can send mDNS on the LAN and (for
  Tier 2) open a listening socket on the LAN. No broker credential is needed; LAN
  presence is the foothold.

## Open questions

### Question 1 — how is MQTT broker publish permission obtained in a real home?

Stage C assumes the attacker can already publish to HA's broker. How that is
achieved in a real deployment is **out of scope here and unresolved**. Candidate
paths to investigate, none demonstrated in this testbed:

- an anonymous or weakly-authenticated broker on the LAN (common in hobby setups);
- shared/default broker credentials embedded in another device's firmware;
- a compromised or malicious device already provisioned onto the broker;
- broker exposed beyond the LAN (misconfiguration, port-forward, cloud broker).

Until one of these is established for a target, the MQTT channels in
`evidence/ATTACK_SURFACE.md` describe HA's behaviour **given** publish rights, not a
full remote exploit chain.

### Question 2 — LAN position for the Cast channel

Stage D assumes the attacker is on the same L2/mDNS domain as HA. The realism of
that position (guest Wi-Fi isolation, VLANs, mDNS reflectors) is not assessed here.
