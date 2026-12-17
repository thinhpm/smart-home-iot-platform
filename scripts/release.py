"""Build a reproducible package-only release for the approved module."""
import gzip
import hashlib
import io
import json
import tarfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "modules/voice_ac_control"
VERSION = "0.1.0"
NAME = f"smart-home-iot-platform-v{VERSION}.tar.gz"
PACKAGE = "voice_ac_control.yaml"


def validate(module: dict) -> None:
    expected = {
        "id": "voice_ac_control",
        "name": "Voice AC Control",
        "version": VERSION,
        "dependencies": ["home_assistant", "google_assistant", "panasonic_comfort_cloud"],
        "capabilities": ["power_on", "power_off"],
        "configuration": {"package": "config/package.yaml"},
    }
    if type(module.get("enabled")) is not bool or module != dict(expected, enabled=module["enabled"]):
        raise ValueError("Invalid module contract")


def build(source: Path, output: Path) -> None:
    module = yaml.safe_load((source / "manifest.yaml").read_text())["module"]
    validate(module)
    files = {"release-manifest.json": json.dumps(module, sort_keys=True).encode()}
    if module["enabled"]:
        path = source / "config/package.yaml"
        if path.resolve() != path.absolute():
            raise ValueError("Unexpected package symlink")
        files[PACKAGE] = path.read_bytes()
        if set(yaml.safe_load(files[PACKAGE])) != {"template"}:
            raise ValueError("Unexpected package domains")
    output.mkdir(exist_ok=True, parents=True)
    archive = output / NAME
    with archive.open("wb") as raw, gzip.GzipFile("", "wb", fileobj=raw, mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode="w") as bundle:
            for name, data in files.items():
                entry = tarfile.TarInfo(name)
                entry.size = len(data)
                bundle.addfile(entry, io.BytesIO(data))
    (output / "release-manifest.json").write_bytes(files["release-manifest.json"])
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (output / "SHA256SUMS").write_text(f"{digest}  {NAME}\n")


if __name__ == "__main__":
    build(MODULE, ROOT / "dist")
