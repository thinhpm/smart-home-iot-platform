"""Reconcile actual installation state on every invocation."""

import getpass
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from argparse import Namespace
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen
from zoneinfo import ZoneInfo

import yaml

from scripts import deploy, release

from . import COMPOSE, CONFIG, PRIVATE, ROOT, Problem
from .discovery import choose, registry
from .host import managed, preflight
from .integrations import install, restore


def settings() -> dict:
    values = yaml.safe_load((ROOT / "infrastructure/provisioning.yaml").read_text())
    ZoneInfo(values["timezone"])
    for key in ("startup_timeout", "backup_retention"):
        if type(values[key]) is not int or values[key] < 1:
            raise Problem("Invalid timeout or retention.")
    flags = values["integrations"]
    if set(flags) != {"panasonic", "hacs"} or any(
        type(v) is not bool for v in flags.values()
    ):
        raise Problem("Invalid integration settings.")
    return values


def checkpoint(status: str) -> None:
    data = {"schema_version": 1, "platform_version": release.VERSION, "status": status}
    deploy.atomic_write(PRIVATE / "state.json", json.dumps(data).encode())


def initialize(options: dict) -> None:
    for folder in (PRIVATE, CONFIG / "packages", CONFIG / "custom_components"):
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = CONFIG / "configuration.yaml"
    if not path.exists():
        deploy.atomic_write(
            path,
            (ROOT / "infrastructure/homeassistant/configuration.yaml").read_bytes(),
        )
    elif not re.search(
        r"^ +packages:\s*!include_dir_named +packages/?\s*$",
        path.read_text(),
        re.MULTILINE,
    ):
        raise Problem("Merge the HA packages include into configuration.yaml first.")
    env = ROOT / "infrastructure/.env"
    if not env.exists():
        deploy.atomic_write(env, f"TZ={options['timezone']}\n".encode())
    checkpoint("configuration_ready")


def start(state: str, timeout: int) -> None:
    marker = PRIVATE / "restart"
    if state != "running":
        subprocess.run(
            COMPOSE + ["up", "-d", "--wait", "--wait-timeout", str(timeout)],
            check=True,
            timeout=timeout + 900,
        )
    elif marker.exists():
        subprocess.run(COMPOSE + ["restart", "homeassistant"], check=True, timeout=120)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urlopen("http://127.0.0.1:8123/", timeout=4):
                marker.unlink(missing_ok=True)
                return
        except OSError:
            time.sleep(5)
    raise Problem("HA startup timed out. Inspect the container locally.")


def onboarding() -> bool:
    try:
        with urlopen("http://127.0.0.1:8123/api/onboarding", timeout=5) as response:
            return any(
                not step["done"]
                for step in json.load(response)
                if step["step"] == "user"
            )
    except HTTPError as exc:
        if exc.code == 404:
            return False
        raise


def provision(options: dict) -> None:
    state = preflight()
    initialize(options)
    changes = []
    try:
        for name, enabled in options["integrations"].items():
            if enabled:
                backup = install(name)
                if backup:
                    changes.append(backup)
        checkpoint("components_installed")
        start(state, options["startup_timeout"])
    except BaseException:
        for backup in reversed(changes):
            restore(backup)
        checkpoint("setup_failed")
        if changes and state == "running":
            start(state, options["startup_timeout"])
        raise
    checkpoint("waiting_for_authentication")

    print(
        f"Dashboard: http://{socket.gethostname()}.local:8123 (or use the LAN address)"
    )
    if onboarding():
        checkpoint("waiting_for_onboarding")
        raise Problem(
            "Complete HA onboarding, configure Panasonic Comfort Cloud, create "
            "a profile access token and run ./setup.sh --resume."
        )


def run(args: Namespace) -> None:
    os.umask(0o077)
    action = args.command
    options = settings()
    token = os.environ.pop("HA_TOKEN", "")
    if action == "setup":
        provision(options)
    else:
        state = (
            preflight()
            if action in ("deploy", "rollback", "backup", "discover")
            else managed()
        )
        if action == "status":
            print("Container:", state)
            for name in ["hacs", "panasonic_cc"]:
                print(
                    name,
                    "installed"
                    if (CONFIG / "custom_components" / name / "manifest.json").exists()
                    else "missing",
                )
            if (PRIVATE / "state.json").exists():
                print(
                    "Last checkpoint:",
                    json.loads((PRIVATE / "state.json").read_text())["status"],
                )
            return
        if state == "missing":
            raise Problem("Run ./setup.sh first.")
        if action in ("start", "stop", "restart", "logs"):
            if action in ("start", "restart"):
                preflight()
            subprocess.run(
                COMPOSE
                + ([action, "--tail", "100"] if action == "logs" else [action])
                + ["homeassistant"],
                check=True,
            )
            return
        if action == "backup":
            print("Saved package snapshot:", deploy.snapshot(CONFIG).name)
            return
        if state != "running":
            raise Problem("Home Assistant is stopped. Run make start.")
    interactive = sys.stdin.isatty() and not args.non_interactive
    if not token and interactive:
        token = getpass.getpass("Home Assistant token (not saved): ")
    if not token:
        raise Problem(
            "Provide HA_TOKEN privately or resume in an interactive terminal."
        )
    entity = choose(
        *registry(token),
        interactive and action in ("setup", "discover"),
        reset=action == "discover",
    )
    if action == "discover":
        print("Device saved. Run make deploy.")
        return
    if action == "doctor":
        target = CONFIG / "packages" / release.PACKAGE
        if (
            not target.is_file()
            or deploy.source_entity(target.read_bytes(), "") != entity
        ):
            raise Problem("Local device mapping is not deployed. Run make deploy.")
        if not deploy.healthy(token, True, entity):
            raise Problem(
                "Switch unavailable or inconsistent with the selected device."
            )
        print(
            "HA API, Panasonic entity and switch are healthy. Verify voice control manually."
        )
        return
    os.environ["HA_TOKEN"] = token
    if action == "rollback":
        target = CONFIG / "packages" / release.PACKAGE
        current = target.read_bytes() if target.exists() else None
        for folder in deploy.history(CONFIG):
            file = folder / release.PACKAGE
            data = file.read_bytes() if file.exists() else None
            if data != current:
                deploy.apply(CONFIG, data, deploy.source_entity(data, entity))
                checkpoint("rolled_back")
                return
        raise Problem("No distinct snapshot to restore.")
    if args.archive or args.sha256:
        if not args.archive or not args.sha256:
            raise Problem("Both --archive and --sha256 are required.")
        archive, digest = Path(args.archive), args.sha256
    else:
        if args.non_interactive and action == "deploy":
            raise Problem("Unattended deployment requires an approved release.")
        release.build(release.MODULE, ROOT / "dist")
        archive = ROOT / "dist" / release.NAME
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    checkpoint("deploying")
    try:
        deploy.deploy(archive, digest, entity)
    except BaseException:
        checkpoint("deployment_failed")
        raise
    for old in deploy.history(CONFIG)[options["backup_retention"] :]:
        if all(p.name in (release.PACKAGE, "absent") for p in old.iterdir()):
            shutil.rmtree(old)
    checkpoint("waiting_for_voice_verification")
    print(
        "Deployment verified. Expose only Voice AC Power in Google Assistant, "
        "link Google Home and verify physical operation manually."
    )
