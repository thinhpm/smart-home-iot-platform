"""Read-only Home Assistant device discovery over the local WebSocket API."""

import json
import re
import sys
from contextlib import closing

import websocket

from . import PRIVATE, Problem


def registry(token: str) -> tuple[list, list]:
    with closing(
        websocket.create_connection(
            "ws://127.0.0.1:8123/api/websocket",
            timeout=10,
            suppress_origin=True,
            redirect_limit=0,
        )
    ) as ws:
        if json.loads(ws.recv())["type"] != "auth_required":
            raise Problem("Unexpected HA handshake.")
        ws.send(json.dumps({"type": "auth", "access_token": token}))
        if json.loads(ws.recv())["type"] != "auth_ok":
            raise Problem("Authentication failed. Replace HA_TOKEN.")
        results = []
        for index, command in enumerate(
            ["config/entity_registry/list", "get_states"], 1
        ):
            ws.send(json.dumps({"id": index, "type": command}))
            response = json.loads(ws.recv())
            if response.get("id") != index or not response.get("success"):
                raise Problem("HA refused registry access. Verify token permissions.")
            results.append(response["result"])
        return results[0], results[1]


def choose(records: list, states: list, interactive: bool, reset: bool = False) -> str:
    devices = {
        r["entity_id"]: r["id"]
        for r in records
        if r.get("platform") == "panasonic_cc"
        and not r.get("disabled_by")
        and re.fullmatch(r"climate\.[a-z0-9_]+", r["entity_id"])
    }
    available = [
        s["entity_id"]
        for s in states
        if s["entity_id"] in devices and s["state"] not in ("unknown", "unavailable")
    ]
    mapping = PRIVATE / "device.json"
    if mapping.exists() and not reset:
        saved = json.loads(mapping.read_text())
        entity = saved["entity"]
        if entity not in available or devices[entity] != saved["registry_id"]:
            raise Problem(
                "Saved device missing or unavailable. Check Panasonic or run make discover."
            )
        return entity
    if not available:
        raise Problem(
            "No available Panasonic climate device. Configure Panasonic Comfort Cloud and retry."
        )
    if not interactive:
        raise Problem("Device confirmation required. Run make discover locally.")
    for index, entity in enumerate(available, 1):
        print(f"{index}. {entity}", file=sys.stderr)
    answer = input("Confirm the AC by number: ")
    if answer not in map(str, range(1, len(available) + 1)):
        raise Problem("No device selected.")
    entity = available[int(answer) - 1]
    from scripts.deploy import atomic_write

    atomic_write(
        mapping, json.dumps({"entity": entity, "registry_id": devices[entity]}).encode()
    )
    return entity
