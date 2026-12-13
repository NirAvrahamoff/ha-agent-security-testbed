#!/usr/bin/env bash
cd "$(dirname "$0")/.."
for f in run/hass.pid run/mqtt.pid run/mosquitto.pid; do [ -f "$f" ] && kill "$(cat "$f")" 2>/dev/null; done
pkill -f "amqtt -c scripts/amqtt.conf.yaml" 2>/dev/null || true
echo stopped
