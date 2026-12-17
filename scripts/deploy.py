"""Run on the trusted host against an approved checkout."""
import fcntl
import hashlib
import tarfile
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from scripts.release import MODULE, NAME, PACKAGE, ROOT, build

CONFIG = ROOT / "runtime/config"
COMPOSE = ["docker", "compose", "-f", str(ROOT / "infrastructure/docker-compose.yml")]


def atomic_write(path: Path, data: bytes | None) -> None:
    if data is None:
        path.unlink(missing_ok=True)
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(data)
    os.replace(stream.name, path)


def healthy(token: str, enabled: bool) -> bool:
    for entity in ["climate.voice_ac", "switch.voice_ac_power"]:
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


def activate(enabled: bool) -> None:
    subprocess.run(COMPOSE + ["exec", "-T", "homeassistant", "python", "-m",
                   "homeassistant", "--script", "check_config", "-c", "/config"],
                   check=True, timeout=240, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(COMPOSE + ["restart", "homeassistant"], check=True, timeout=90)
    for _ in range(40):
        try:
            if healthy(os.environ["HA_TOKEN"], enabled):
                return
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(5)
    raise RuntimeError("Home Assistant health check failed")


def apply(config: Path, data: bytes | None) -> None:
    target = config / "packages" / PACKAGE
    if target.is_symlink() or target.parent.is_symlink():
        raise ValueError("Unexpected managed path")
    previous = target.read_bytes() if target.exists() else None
    if previous == data:
        if not healthy(os.environ["HA_TOKEN"], data is not None):
            raise RuntimeError("Unchanged deployment is unhealthy")
        return
    backup = config.parent / "backups" / str(time.time_ns())
    backup.mkdir(parents=True, mode=0o700)
    atomic_write(backup / (PACKAGE if previous is not None else "absent"), previous or b"")
    atomic_write(target, data)
    try:
        activate(data is not None)
    except BaseException:
        atomic_write(target, previous)
        activate(previous is not None)
        raise


def deploy(archive: Path, approved: str) -> None:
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
                if (not entry.isfile() or entry.size != local.getmember(entry.name).size
                        or remote.extractfile(entry).read() != local.extractfile(entry.name).read()):
                    raise ValueError("Source mismatch")
            data = local.extractfile(PACKAGE).read() if PACKAGE in local.getnames() else None
    with (CONFIG.parent / "deployment.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        apply(CONFIG, data)


if __name__ == "__main__":
    deploy(Path(sys.argv[1]), sys.argv[2])
