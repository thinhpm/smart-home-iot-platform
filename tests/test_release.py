import hashlib
import tarfile
from unittest.mock import Mock

import pytest
import yaml

from scripts import deploy, release


@pytest.fixture
def config(tmp_path, monkeypatch):
    folder = tmp_path / "config"
    (folder / "packages").mkdir(parents=True)
    monkeypatch.setattr(deploy, "CONFIG", folder)
    monkeypatch.setenv("HA_TOKEN", "fixture")
    return folder


@pytest.mark.parametrize("key,value", [
    ("enabled", 1), ("dependencies", []), ("version", "1.0.0"),
    ("configuration", {"package": "../secrets.yaml"}), ("id", "invalid"),
])
def test_invalid_manifest(key, value):
    module = yaml.safe_load((release.MODULE / "manifest.yaml").read_text())["module"]
    module[key] = value
    with pytest.raises(ValueError):
        release.validate(module)


def test_package_only(config, monkeypatch):
    output = config.parent / "dist"
    release.build(release.MODULE, output)
    archive = output / release.NAME
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    with tarfile.open(archive) as bundle:
        assert bundle.getnames() == ["release-manifest.json", release.PACKAGE]
    activate = Mock()
    monkeypatch.setattr(deploy, "activate", activate)
    with pytest.raises(ValueError, match="Digest"):
        deploy.deploy(archive, "0" * 64, "climate.voice_ac")
    activate.assert_not_called()
    assert not (config.parent / "backups").exists()
    deploy.deploy(archive, digest, "climate.voice_ac")
    activate.assert_called_once_with(True, "climate.voice_ac")
    assert (config / "packages" / release.PACKAGE).read_bytes() == (
        release.MODULE / "config/package.yaml").read_bytes()


@pytest.mark.parametrize("previous", [None, b"original"])
def test_rollback(config, monkeypatch, previous):
    target = config / "packages" / release.PACKAGE
    deploy.atomic_write(target, previous)
    private = config / "secrets.yaml"
    private.write_text("untouched")
    activate = Mock(side_effect=[RuntimeError("unhealthy"), None])
    monkeypatch.setattr(deploy, "activate", activate)
    with pytest.raises(RuntimeError, match="unhealthy"):
        deploy.apply(config, b"new", "climate.voice_ac")
    assert activate.call_count == 2
    assert (target.read_bytes() if target.exists() else None) == previous
    assert private.read_text() == "untouched"


def test_disable(config, monkeypatch):
    source = config.parent / "module"
    source.mkdir()
    manifest = (release.MODULE / "manifest.yaml").read_text()
    (source / "manifest.yaml").write_text(manifest.replace("true", "false"))
    monkeypatch.setattr(deploy, "MODULE", source)
    monkeypatch.setattr(deploy, "activate", Mock())
    target = config / "packages" / release.PACKAGE
    target.write_text("previous")
    release.build(source, config.parent)
    archive = config.parent / release.NAME
    deploy.deploy(archive, hashlib.sha256(archive.read_bytes()).hexdigest(), "climate.voice_ac")
    assert not target.exists()


@pytest.mark.parametrize("states,expected", [
    (["unavailable"], False), (["unknown"], False), (["cool", "off"], False),
    (["off", "off"], True), (["cool", "on"], True),
])
def test_health(monkeypatch, states, expected):
    from io import BytesIO
    responses = [BytesIO(('{"state":"' + state + '"}').encode()) for state in states]
    monkeypatch.setattr(deploy.urllib.request, "urlopen", Mock(side_effect=responses))
    assert deploy.healthy("fixture", True, "climate.voice_ac") is expected


def test_invalid_yaml(tmp_path):
    (tmp_path / "manifest.yaml").write_text("module: [")
    with pytest.raises(yaml.YAMLError):
        release.build(tmp_path, tmp_path / "dist")


def test_untrusted_content(config, monkeypatch):
    import shutil

    source = config.parent / "modified"
    shutil.copytree(release.MODULE, source)
    with (source / "config/package.yaml").open("a") as stream:
        stream.write("# altered\n")
    release.build(source, config.parent)
    archive = config.parent / release.NAME
    with pytest.raises(ValueError, match="Source"):
        deploy.deploy(archive, hashlib.sha256(archive.read_bytes()).hexdigest(), "climate.voice_ac")
    assert not (config.parent / "backups").exists()
