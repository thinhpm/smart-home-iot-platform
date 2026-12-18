"""Install pinned components without modifying HA's internal storage."""

import hashlib
import json
import shutil
import stat
import tempfile
import time
import zipfile
from pathlib import Path
from urllib.request import urlopen

import yaml

from . import CONFIG, PRIVATE, ROOT, RUNTIME, Problem


def fetch(spec: dict, output: Path) -> None:
    if not spec["url"].startswith(
        ("https://github.com/", "https://codeload.github.com/")
    ):
        raise Problem("Untrusted integration URL.")
    with urlopen(spec["url"], timeout=60) as response:
        if not response.geturl().startswith("https://"):
            raise Problem("Insecure download redirect.")
        data = response.read(32 * 1024**2 + 1)
    if hashlib.sha256(data).hexdigest() != spec["sha256"]:
        raise Problem("Integration checksum mismatch.")
    output.write_bytes(data)


def unpack(archive: Path, target: Path, spec: dict) -> None:
    prefix = spec["prefix"]
    with zipfile.ZipFile(archive) as bundle:
        if sum(item.file_size for item in bundle.infolist()) > 128 * 1024**2:
            raise Problem("Oversized integration archive.")
        for item in bundle.infolist():
            name = item.filename
            if (
                name.startswith("/")
                or ".." in name.split("/")
                or "\\" in name
                or stat.S_ISLNK(item.external_attr >> 16)
            ):
                raise Problem("Unsafe archive path.")
            if item.is_dir() or not name.startswith(prefix):
                continue
            path = target / name[len(prefix) :]
            if not path.resolve().is_relative_to(target.resolve()):
                raise Problem("Invalid component path.")
            path.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(item) as source, path.open("xb") as dest:
                shutil.copyfileobj(source, dest)
    manifest = json.loads((target / "manifest.json").read_text())
    if not (target / "__init__.py").is_file() or any(
        manifest[key] != spec[key] for key in ("version", "domain")
    ):
        raise Problem("Unexpected integration identity.")


def install(name: str) -> Path | None:
    spec = yaml.safe_load((ROOT / "integrations" / name / "manifest.yaml").read_text())
    domain = spec["domain"]
    if domain not in {"hacs", "panasonic_cc"}:
        raise Problem("Unknown component.")
    target = CONFIG / "custom_components" / domain
    marker = PRIVATE / (domain + ".version")
    if target.is_symlink():
        raise Problem("Refusing a linked component.")
    if target.exists():
        current = json.loads((target / "manifest.json").read_text())
        if current["domain"] != domain:
            raise Problem("Component identity conflict.")
        if current["version"] == spec["version"] and (target / "__init__.py").is_file():
            return
        if not marker.exists() or marker.read_text() != current["version"]:
            raise Problem(
                "Existing externally managed component. Review its version first."
            )
    with tempfile.TemporaryDirectory(dir=PRIVATE) as folder:
        archive = Path(folder) / "release.zip"
        staged = Path(folder) / "component"
        fetch(spec, archive)
        unpack(archive, staged, spec)
        backup = RUNTIME / "backups/components" / str(time.time_ns()) / domain
        backup.parent.mkdir(parents=True)
        (PRIVATE / "restart").touch()
        if target.exists():
            target.rename(backup)
        try:
            staged.rename(target)
            marker.write_text(spec["version"])
        except BaseException:
            if target.exists():
                target.rename(staged)
            if backup.exists():
                backup.rename(target)
            raise
        return backup


def restore(backup: Path) -> None:
    """Restore an upgraded component or quarantine a failed fresh installation."""
    target = CONFIG / "custom_components" / backup.name
    marker = PRIVATE / (backup.name + ".version")
    target.rename(backup.parent / "failed")
    if backup.exists():
        backup.rename(target)
        marker.write_text(json.loads((target / "manifest.json").read_text())["version"])
    else:
        marker.unlink(missing_ok=True)
    (PRIVATE / "restart").touch()
