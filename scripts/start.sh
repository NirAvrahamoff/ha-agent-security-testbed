#!/usr/bin/env bash
# Start the broker and Home Assistant in the background.
# Usage: scripts/start.sh  (run from the repo root, with the venv active or HASS set)
set -euo pipefail
cd "$(dirname "$0")/.."
HASS="${HASS:-hass}"
mkdir -p run
# MQTT broker: pure-Python amqtt (mosquitto has no Intel x86_64 Homebrew bottle).
# Needs the venv active so the `amqtt` console script is on PATH.
pkill -f "amqtt -c scripts/amqtt.conf.yaml" 2>/dev/null || true
amqtt -c scripts/amqtt.conf.yaml > run/mqtt.log 2>&1 &
echo $! > run/mqtt.pid
"$HASS" -c config > run/hass.log 2>&1 &
echo $! > run/hass.pid
echo "Waiting for Home Assistant on :8123 ..."
for i in $(seq 1 180); do
  if curl -s -o /dev/null http://127.0.0.1:8123/api/onboarding; then echo "up"; exit 0; fi
  sleep 2
done
echo "Home Assistant did not start, see run/hass.log"; exit 1
