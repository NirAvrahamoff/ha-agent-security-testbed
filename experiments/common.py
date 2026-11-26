"""Small helpers shared by setup and experiments (REST + WebSocket)."""

import asyncio
import json
import subprocess
from pathlib import Path

import aiohttp

BASE = "http://127.0.0.1:8123"
ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
TOKEN_FILE = ROOT / "run" / "token.txt"
RESULTS = ROOT / "results"
# The probe conversation entity registers as conversation.probe_agent_<entry_id>.
# Resolve it at runtime instead of hardcoding the suffix.
_AGENT_ID_CACHE = None


def token() -> str:
    return TOKEN_FILE.read_text().strip()


def headers() -> dict:
    return {"Authorization": f"Bearer {token()}", "Content-Type": "application/json"}


async def rest(session, method, path, body=None):
    async with session.request(method, BASE + path, headers=headers(), json=body) as r:
        text = await r.text()
        try:
            return r.status, json.loads(text)
        except json.JSONDecodeError:
            return r.status, text


async def ws_command(payload: dict):
    async with aiohttp.ClientSession() as s:
        async with s.ws_connect(BASE + "/api/websocket") as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": token()})
            auth = await ws.receive_json()
            assert auth["type"] == "auth_ok", auth
            await ws.send_json({"id": 1, **payload})
            while True:
                msg = await ws.receive_json()
                if msg.get("id") == 1 and msg.get("type") == "result":
                    return msg


def mqtt_publish(topic: str, payload: dict | str, retain: bool = True):
    if isinstance(payload, dict):
        payload = json.dumps(payload, ensure_ascii=False)
    args = ["mosquitto_pub", "-h", "127.0.0.1", "-t", topic, "-m", payload]
    if retain:
        args.append("-r")
    subprocess.run(args, check=True)


def set_script(calls: list[dict]):
    (CONFIG / "probe_script.json").write_text(json.dumps(calls))


def latest_probe() -> dict:
    return json.loads((CONFIG / "probe_logs" / "latest.json").read_text())


async def agent_id(session=None) -> str:
    global _AGENT_ID_CACHE
    if _AGENT_ID_CACHE:
        return _AGENT_ID_CACHE

    async def _find(s):
        _, states = await rest(s, "GET", "/api/states")
        for st in states:
            if st["entity_id"].startswith("conversation.probe_agent"):
                return st["entity_id"]
        raise RuntimeError("probe agent entity not found")

    if session is None:
        async with aiohttp.ClientSession() as s:
            _AGENT_ID_CACHE = await _find(s)
    else:
        _AGENT_ID_CACHE = await _find(session)
    return _AGENT_ID_CACHE


async def converse(text: str, extra: dict | None = None):
    async with aiohttp.ClientSession() as s:
        aid = await agent_id(s)
        body = {"text": text, "agent_id": aid, "language": "en", **(extra or {})}
        return await rest(s, "POST", "/api/conversation/process", body)


def save_result(name: str, data: dict):
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str))


def run(coro):
    return asyncio.run(coro)
