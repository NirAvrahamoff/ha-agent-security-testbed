#!/usr/bin/env bash
cd "$(dirname "$0")/.."
for f in run/hass.pid run/mosquitto.pid; do [ -f "$f" ] && kill "$(cat "$f")" 2>/dev/null; done
echo stopped
