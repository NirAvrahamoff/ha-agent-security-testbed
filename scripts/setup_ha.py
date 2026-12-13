"""One-time setup after first start:
create the owner user and a token, add the MQTT and Probe Agent integrations,
and expose the test lock to the conversation agent.

Testbed only: the password below is a local throwaway for a simulated install.
"""

import argparse
import asyncio
import sys
from pathlib import Path

import aiohttp

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "experiments"))
from common import BASE, TOKEN_FILE, rest, ws_command  # noqa: E402

CLIENT_ID = "http://127.0.0.1:8123/"


async def onboard(s):
    if TOKEN_FILE.exists():
        return
    async with s.post(BASE + "/api/onboarding/users", json={
        "client_id": CLIENT_ID, "name": "Testbed", "username": "testbed",
        "password": "testbed-local-only", "language": "en"}) as r:
        auth_code = (await r.json())["auth_code"]
    async with s.post(BASE + "/auth/token", data={
        "grant_type": "authorization_code", "code": auth_code, "client_id": CLIENT_ID}) as r:
        tok = await r.json()
    # Turn the short-lived token into a long-lived one.
    TOKEN_FILE.parent.mkdir(exist_ok=True)
    TOKEN_FILE.write_text(tok["access_token"])
    msg = await ws_command({"type": "auth/long_lived_access_token", "client_name": "testbed", "lifespan": 365})
    TOKEN_FILE.write_text(msg["result"])
    print("onboarded, token saved to run/token.txt")


async def add_flow(s, handler, steps):
    status, entries = await rest(s, "GET", "/api/config/config_entries/entry")
    if any(e["domain"] == handler for e in entries):
        print(f"{handler}: already configured")
        return
    status, flow = await rest(s, "POST", "/api/config/config_entries/flow", {"handler": handler})
    for data in steps:
        if flow.get("type") != "form":
            break
        status, flow = await rest(s, "POST", f"/api/config/config_entries/flow/{flow['flow_id']}", data)
    print(f"{handler}: {flow.get('type')} {flow.get('title', flow.get('errors', ''))}")
    if flow.get("type") == "form":
        print("  unexpected form:", flow)


async def main(expose_lock=False):
    async with aiohttp.ClientSession() as s:
        await onboard(s)
        await add_flow(s, "mqtt", [{"broker": "127.0.0.1", "port": 1883, "protocol": "5", "other_settings": {"set_client_cert": False, "set_ca_cert": "off", "tls_insecure": False, "transport": "tcp"}}])
        await add_flow(s, "probe_agent", [{}])
        await asyncio.sleep(3)
        if expose_lock:
            res = await ws_command({"type": "homeassistant/expose_entity", "assistants": ["conversation"],
                                    "entity_ids": ["lock.front_door"], "should_expose": True})
            print("expose lock.front_door:", res.get("success"))
        else:
            print("lock.front_door NOT force-exposed (pass --expose-lock to expose it). "
                  "Attack-surface mapping relies on HA's own auto-exposure instead.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="One-time HA testbed setup.")
    ap.add_argument("--expose-lock", action="store_true",
                    help="force-expose lock.front_door to the conversation agent "
                         "(off by default; the attack-surface mapping studies HA's "
                         "own auto-exposure behaviour instead of forcing it).")
    args = ap.parse_args()
    asyncio.run(main(expose_lock=args.expose_lock))
