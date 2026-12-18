import fcntl
import json
import os
import shutil
import subprocess
import sys
import zipfile
from argparse import Namespace
from contextlib import contextmanager
from unittest.mock import Mock

import pytest
import yaml

from scripts import deploy, release
from scripts.provisioning import Problem, discovery, host, integrations, runner


@pytest.fixture
def local(tmp_path, monkeypatch):
    for path in ("infrastructure", "integrations"):
        shutil.copytree(path, tmp_path / path, ignore=shutil.ignore_patterns(".env"))
    config = tmp_path / "runtime/config"
    private = tmp_path / "runtime/provisioning"
    for mod in (runner, host, integrations, deploy, discovery):
        for var, path in {
            "ROOT": tmp_path,
            "CONFIG": config,
            "PRIVATE": private,
            "RUNTIME": config.parent,
        }.items():
            if hasattr(mod, var):
                monkeypatch.setattr(mod, var, path)
    monkeypatch.setattr(os, "umask", Mock())
    monkeypatch.setenv("HA_TOKEN", "fixture")
    return tmp_path


def devices():
    return (
        [{"entity_id": "climate.test", "platform": "panasonic_cc", "id": "abc"}],
        [{"entity_id": "climate.test", "state": "off"}],
    )


def args(command="setup"):
    return Namespace(command=command, non_interactive=False, archive=None, sha256=None)


def test_fresh_resume_repeat_and_rollback(local, monkeypatch):
    monkeypatch.setattr(runner, "preflight", lambda: "running")
    monkeypatch.setattr(runner, "onboarding", Mock(side_effect=[True, False, False]))
    monkeypatch.setattr(runner, "start", Mock())
    monkeypatch.setattr(runner, "install", Mock())
    monkeypatch.setattr(runner, "registry", lambda token: devices())
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    prompt = Mock(return_value="1")
    monkeypatch.setattr("builtins.input", prompt)
    activate = Mock()
    monkeypatch.setattr(deploy, "activate", activate)
    monkeypatch.setattr(deploy, "healthy", lambda *args: True)
    with pytest.raises(Problem, match="onboarding"):
        runner.run(args())
    state = runner.PRIVATE / "state.json"
    assert json.loads(state.read_text())["status"] == "waiting_for_onboarding"
    state.write_text("{invalid")
    (local / "infrastructure/.env").write_text("TZ=UTC")
    for _ in range(2):
        monkeypatch.setenv("HA_TOKEN", "fixture")
        runner.run(args())
    prompt.assert_called_once()
    activate.assert_called_once_with(True, "climate.test")
    target = runner.CONFIG / "packages" / release.PACKAGE
    assert "climate.test" in target.read_text()
    assert "fixture" not in state.read_text()
    assert (local / "infrastructure/.env").read_text() == "TZ=UTC"
    runner.run(args("rollback"))
    assert not target.exists()


@pytest.mark.parametrize("state", ["unknown", "unavailable"])
def test_unavailable(local, state):
    records, states = devices()
    states[0]["state"] = state
    with pytest.raises(Problem):
        discovery.choose(records, states, False)


def test_manual_selection_and_stale_mapping(local, monkeypatch):
    runner.initialize(runner.settings())
    records, states = devices()
    records.append(dict(records[0], id="xyz", entity_id="climate.other"))
    states.append(dict(states[0], entity_id="climate.other"))
    with pytest.raises(Problem, match="confirmation"):
        discovery.choose(records, states, False)
    monkeypatch.setattr("builtins.input", lambda _: "2")
    assert discovery.choose(records, states, True) == "climate.other"
    records[1]["platform"] = "demo"
    with pytest.raises(Problem, match="Saved device"):
        discovery.choose(records, states, False)


@pytest.mark.parametrize(
    "name", ["../escape", "/outside", "folder/../../escape", "a\\b"]
)
def test_unsafe_archive(tmp_path, name):
    path = tmp_path / "bundle.zip"
    with zipfile.ZipFile(path, "w") as stream:
        stream.writestr(name, "unsafe")
    with pytest.raises(Problem):
        integrations.unpack(path, tmp_path / "out", {"prefix": ""})


def test_pinned_component(local, monkeypatch):
    runner.initialize(runner.settings())
    spec = yaml.safe_load((local / "integrations/hacs/manifest.yaml").read_text())

    def download(_, dest):
        with zipfile.ZipFile(dest, "w") as bundle:
            bundle.writestr("manifest.json", json.dumps(spec))
            bundle.writestr("__init__.py", "")

    fetch = Mock(side_effect=download)
    monkeypatch.setattr(integrations, "fetch", fetch)
    integrations.install("hacs")
    integrations.install("hacs")
    fetch.assert_called_once()
    marker = runner.PRIVATE / "hacs.version"
    marker.unlink()
    manifest = runner.CONFIG / "custom_components/hacs/manifest.json"
    manifest.write_text(json.dumps(dict(spec, version="custom")))
    with pytest.raises(Problem, match="externally"):
        integrations.install("hacs")


def test_bad_checksum(local, monkeypatch):
    from io import BytesIO

    stream = BytesIO(b"tampered")
    stream.geturl = lambda: "https://github.com/test"
    monkeypatch.setattr(integrations, "urlopen", lambda *a, **kw: stream)
    with pytest.raises(Problem, match="checksum"):
        integrations.fetch(
            {"url": stream.geturl(), "sha256": "invalid"}, local / "download"
        )
    assert not (local / "download").exists()


def test_discovery_rejects_invalid_token(monkeypatch):
    ws = Mock()
    ws.recv.side_effect = ['{"type":"auth_required"}', '{"type":"auth_invalid"}']
    monkeypatch.setattr(discovery.websocket, "create_connection", lambda *a, **kw: ws)
    with pytest.raises(Problem, match="Authentication") as exc:
        discovery.registry("private-value")
    assert "private-value" not in str(exc.value)


def test_existing_config_preserved(local):
    runner.CONFIG.mkdir(parents=True)
    path = runner.CONFIG / "configuration.yaml"
    path.write_text("default_config:")
    with pytest.raises(Problem):
        runner.initialize(runner.settings())
    assert path.read_text() == "default_config:"


def test_dry_run(local):
    code = "from scripts.provisioning import __main__ as m; m.network_checks=lambda:None; m.preflight=lambda:'missing'; m.main()"
    env = dict(os.environ, PYTHONPATH=os.getcwd())
    subprocess.run(
        [sys.executable, "-B", "-c", code, "--dry-run"], env=env, cwd=local, check=True
    )
    assert not (local / "runtime").exists()


def test_lock(local):
    shutil.copy("setup.sh", local)
    with directory_lock(local):
        result = subprocess.run(
            ["./setup.sh"], cwd=local, check=False, capture_output=True
        )
        assert result.returncode and b"active" in result.stderr


@contextmanager
def directory_lock(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def test_backup_failure(local, monkeypatch):
    runner.initialize(runner.settings())
    monkeypatch.setattr(deploy, "snapshot", Mock(side_effect=OSError))
    with pytest.raises(OSError):
        deploy.apply(runner.CONFIG, b"changed", "climate.test")
    assert not (runner.CONFIG / "packages" / release.PACKAGE).exists()


def test_recover_interruption(local, monkeypatch):
    runner.initialize(runner.settings())
    activate = Mock()
    monkeypatch.setattr(deploy, "activate", activate)
    (runner.CONFIG.parent / "activation.pending").touch()
    deploy.apply(runner.CONFIG, None, "climate.test")
    activate.assert_called_once_with(False, "climate.test")


def test_compose_collision(monkeypatch):
    monkeypatch.setenv("DOCKER_HOST", "unix:///fake")
    monkeypatch.setattr(host, "command", Mock(side_effect=["abc", '[{"Mounts":[]}]']))
    with pytest.raises(Problem, match="collision"):
        host.managed()


def test_invalid_architecture(monkeypatch):
    monkeypatch.setattr(host.platform, "machine", lambda: "armv7l")
    with pytest.raises(Problem):
        host.preflight()


def test_component_rollback(local, monkeypatch):
    monkeypatch.setattr(runner, "preflight", lambda: "missing")
    monkeypatch.setattr(runner, "start", Mock(side_effect=Problem("startup failed")))

    def download(spec, dest):
        with zipfile.ZipFile(dest, "w") as bundle:
            bundle.writestr(spec["prefix"] + "manifest.json", json.dumps(spec))
            bundle.writestr(spec["prefix"] + "__init__.py", "")

    monkeypatch.setattr(integrations, "fetch", download)
    with pytest.raises(Problem, match="startup failed"):
        runner.provision(runner.settings())
    assert not list((runner.CONFIG / "custom_components").iterdir())


def test_noninteractive_requires_mapping(local, monkeypatch, capsys):
    runner.initialize(runner.settings())
    monkeypatch.setattr(runner, "preflight", lambda: "running")
    monkeypatch.setattr(runner, "registry", lambda token: devices())
    options = args("deploy")
    options.non_interactive = True
    with pytest.raises(Problem, match="confirmation"):
        runner.run(options)
    assert "fixture" not in str(capsys.readouterr())


def test_missing_docker(local, monkeypatch):
    monkeypatch.setattr(host, "command", Mock(side_effect=FileNotFoundError()))
    with pytest.raises(FileNotFoundError):
        host.preflight()


def test_low_storage(local, monkeypatch):
    monkeypatch.setattr(host.shutil, "disk_usage", lambda _: Namespace(free=10))
    with pytest.raises(Problem, match="512"):
        host.preflight()


def test_port_conflict(local, monkeypatch):
    monkeypatch.setenv("DOCKER_HOST", "unix:///fake")
    monkeypatch.setattr(host, "command", lambda *a: "")
    sock = Mock()
    sock.bind.side_effect = OSError()
    from contextlib import nullcontext

    monkeypatch.setattr(host.socket, "socket", lambda: nullcontext(sock))
    with pytest.raises(Problem, match="8123"):
        host.preflight()


def test_download_failure(local, monkeypatch):
    runner.initialize(runner.settings())
    monkeypatch.setattr(integrations, "fetch", Mock(side_effect=TimeoutError()))
    with pytest.raises(TimeoutError):
        integrations.install("hacs")
    assert not (runner.CONFIG / "custom_components/hacs").exists()


def test_missing_token(local, monkeypatch):
    monkeypatch.setattr(runner, "preflight", lambda: "running")
    monkeypatch.delenv("HA_TOKEN")
    options = args("deploy")
    options.non_interactive = True
    with pytest.raises(Problem, match="HA_TOKEN"):
        runner.run(options)


def test_websocket_protocol(monkeypatch):
    records, states = devices()
    ws = Mock()
    ws.recv.side_effect = [
        '{"type":"auth_required"}',
        '{"type":"auth_ok"}',
        json.dumps({"success": True, "id": 1, "result": records}),
        json.dumps({"success": True, "id": 2, "result": states}),
    ]
    monkeypatch.setattr(discovery.websocket, "create_connection", lambda *a, **kw: ws)
    assert discovery.registry("fixture") == (records, states)
    assert [json.loads(call.args[0])["type"] for call in ws.send.call_args_list] == [
        "auth",
        "config/entity_registry/list",
        "get_states",
    ]


def test_unattended_release(local, monkeypatch):
    import hashlib

    runner.initialize(runner.settings())
    monkeypatch.setattr(runner, "preflight", lambda: "running")
    monkeypatch.setattr(runner, "registry", lambda token: devices())
    monkeypatch.setattr("builtins.input", lambda _: "1")
    discovery.choose(*devices(), True)
    monkeypatch.setattr("builtins.input", Mock(side_effect=AssertionError))
    monkeypatch.setattr(deploy, "activate", Mock())
    release.build(release.MODULE, local)
    archive = local / release.NAME
    options = args("deploy")
    options.non_interactive = True
    options.archive = str(archive)
    options.sha256 = hashlib.sha256(archive.read_bytes()).hexdigest()
    runner.run(options)
    deploy.activate.assert_called_once_with(True, "climate.test")
    assert b"climate.test" not in (local / "release-manifest.json").read_bytes()
