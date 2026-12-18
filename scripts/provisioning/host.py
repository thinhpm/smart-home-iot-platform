"""Inspect local Docker ownership before any service operation."""

import json
import os
import platform
import shutil
import socket
import subprocess
import sys
from pathlib import Path

from . import COMPOSE, CONFIG, ROOT, Problem


def command(*args: str) -> str:
    return subprocess.check_output(
        args, text=True, timeout=30, stderr=subprocess.DEVNULL
    ).strip()


def managed() -> str:
    endpoint = os.getenv("DOCKER_HOST") or command(
        "docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"
    )
    if not endpoint.startswith("unix://"):
        raise Problem("Use the local Docker daemon.")
    cid = command(*COMPOSE, "ps", "-aq", "homeassistant")
    if not cid:
        return "missing"
    info = json.loads(command("docker", "inspect", cid))[0]
    if not any(
        m["Destination"] == "/config" and m["Source"] == str(CONFIG)
        for m in info["Mounts"]
    ):
        raise Problem(
            "Compose project collision. Another checkout owns this container."
        )
    return info["State"]["Status"]


def preflight() -> str:
    if (
        sys.version_info < (3, 10)
        or platform.system() != "Linux"
        or platform.machine() not in {"aarch64", "arm64", "x86_64"}
    ):
        raise Problem("Use Linux ARM64 or x86_64 with Python 3.10+.")
    print(platform.freedesktop_os_release()["PRETTY_NAME"], platform.machine())
    if not os.access(ROOT, os.W_OK) or shutil.disk_usage(ROOT).free < 512 * 1024**2:
        raise Problem("Check project permissions and free at least 512 MiB.")
    if os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") < 1024**3:
        raise Problem("Insufficient host memory for Home Assistant.")
    for path in (
        CONFIG.parent,
        CONFIG,
        CONFIG / "packages",
        CONFIG / "custom_components",
        CONFIG.parent / "provisioning",
        CONFIG.parent / "backups",
        CONFIG / "configuration.yaml",
        ROOT / "infrastructure/.env",
    ):
        if path.is_symlink():
            raise Problem(
                "Linked runtime or configuration path requires manual review."
            )
    command("docker", "info", "--format", "{{.ServerVersion}}")
    command("docker", "compose", "version")
    image = command(*COMPOSE, "config", "--images")
    state = managed()
    if state not in ("running", "exited", "created", "missing"):
        raise Problem("Check the existing container state before continuing.")
    if state != "running":
        try:
            with socket.socket() as sock:
                sock.bind(("", 8123))
        except OSError:
            raise Problem(
                "Port 8123 is occupied. Check the existing service."
            ) from None
    if not command("docker", "image", "ls", "-q", image):
        print("Image download required. Check ghcr.io access and Docker disk capacity.")
        if shutil.disk_usage(Path(ROOT)).free < 8 * 1024**3:
            print("Warning: less than 8 GiB free on the project filesystem.")
    return state


def network_checks() -> None:
    from urllib.error import HTTPError
    from urllib.request import Request, urlopen

    for host in ("ghcr.io", "github.com", "codeload.github.com", "pypi.org"):
        try:
            with urlopen(Request(f"https://{host}/", method="HEAD"), timeout=4):
                pass
        except HTTPError:
            # Registry endpoints often require authentication even for HEAD.
            continue
        except OSError:
            print(f"Warning: check HTTPS connectivity to {host} before downloads.")
