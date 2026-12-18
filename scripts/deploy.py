"""Run on the trusted host against an approved checkout."""

import hashlib
import json
import os
import re
import subprocess
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from scripts.provisioning import COMPOSE, CONFIG
from scripts.release import MODULE, NAME, PACKAGE, build


def atomic_write(path: Path, data: bytes | None) -> None:
    if data is None:
        path.unlink(missing_ok=True)
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(data)
    os.replace(stream.name, path)


def healthy(token: str, enabled: bool, climate: str) -> bool:
    for entity in [climate, "switch.voice_ac_power"]:
        request = urllib.request.Request(
            "http://127.0.0.1:8123/api/states/" + entity,
            headers={"Authorization": "Bearer " + token},
        )
        try:
            with urllib.request.urlopen(request, timeout=4) as response:
                state = json.load(response)["state"]
        except urllib.error.HTTPError as error:
            return entity.startswith("switch.") and not enabled and error.code == 404
        if entity.startswith("climate."):
            if state in ("unknown", "unavailable"):
                return False
            expected = "off" if state == "off" else "on"
        elif not enabled or state != expected:
            return False
    return True


def activate(enabled: bool, climate: str) -> None:
    child_env = {k: v for k, v in os.environ.items() if k != "HA_TOKEN"}
    subprocess.run(
        COMPOSE
        + [
            "exec",
            "-T",
            "homeassistant",
            "python",
            "-m",
            "homeassistant",
            "--script",
            "check_config",
            "-c",
            "/config",
        ],
        env=child_env,
        check=True,
        timeout=240,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    subprocess.run(
        COMPOSE + ["restart", "homeassistant"], env=child_env, check=True, timeout=90
    )
    for _ in range(40):
        try:
            if healthy(os.environ["HA_TOKEN"], enabled, climate):
                return
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(5)
    raise RuntimeError("Home Assistant health check failed")


def source_entity(data: bytes | None, default: str) -> str:
    found = re.search(rb"entity_id: (climate[.][a-z0-9_]+)\s", data or b"")
    return found[1].decode() if found else default


def snapshot(config: Path) -> Path:
    target = config / "packages" / PACKAGE
    if target.is_symlink() or target.parent.is_symlink():
        raise ValueError("Unexpected managed path")
    backup = config.parent / "backups" / str(time.time_ns())
    backup.mkdir(parents=True, mode=0o700)
    if target.exists():
        atomic_write(backup / PACKAGE, target.read_bytes())
    else:
        atomic_write(backup / "absent", b"")
    return backup


def history(config: Path) -> list[Path]:
    return sorted(
        (
            p
            for p in (config.parent / "backups").glob("*")
            if p.name.isdigit()
            and p.is_dir()
            and not p.is_symlink()
            and ((p / PACKAGE).is_file() or (p / "absent").is_file())
        ),
        reverse=True,
    )


def apply(config: Path, data: bytes | None, climate: str) -> None:
    target = config / "packages" / PACKAGE
    if target.is_symlink() or target.parent.is_symlink():
        raise ValueError("Unexpected managed path")
    previous = target.read_bytes() if target.exists() else None
    pending = config.parent / "activation.pending"
    if previous == data and pending.exists():
        activate(data is not None, climate)
        pending.unlink()
        return
    if previous == data:
        if not healthy(os.environ["HA_TOKEN"], data is not None, climate):
            raise RuntimeError("Unchanged deployment is unhealthy")
        return
    snapshot(config)
    atomic_write(pending, b"")
    atomic_write(target, data)
    try:
        activate(data is not None, climate)
        pending.unlink()
    except BaseException:
        atomic_write(target, previous)
        activate(previous is not None, source_entity(previous, climate))
        pending.unlink()
        raise


def deploy(archive: Path, approved: str, climate: str) -> None:
    if not re.fullmatch(r"climate[.][a-z0-9_]+", climate):
        raise ValueError("Invalid climate entity")
    if not os.environ.get("HA_TOKEN"):
        raise ValueError("Missing HA_TOKEN")
    with tempfile.TemporaryDirectory() as folder:
        output = Path(folder)
        build(MODULE, output)
        if hashlib.sha256(archive.read_bytes()).hexdigest() != approved:
            raise ValueError("Digest mismatch")
        # Deploy only bytes from trusted source matching the approved release.
        with tarfile.open(archive) as remote, tarfile.open(output / NAME) as local:
            if remote.getnames() != local.getnames():
                raise ValueError("Unexpected release contents")
            for entry in remote:
                if (
                    not entry.isfile()
                    or entry.size != local.getmember(entry.name).size
                    or remote.extractfile(entry).read()
                    != local.extractfile(entry.name).read()
                ):
                    raise ValueError("Source mismatch")
            data = (
                local.extractfile(PACKAGE).read()
                if PACKAGE in local.getnames()
                else None
            )
    if data is not None:
        data = data.replace(b"climate.voice_ac", climate.encode())
    apply(CONFIG, data, climate)


if __name__ == "__main__":
    raise SystemExit(
        "Use ./setup.sh deploy --archive PATH --sha256 DIGEST to acquire the deployment lock."
    )
