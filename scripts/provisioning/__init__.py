"""Local platform provisioning."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "runtime"
CONFIG = RUNTIME / "config"
PRIVATE = RUNTIME / "provisioning"
COMPOSE = ["docker", "compose", "-f", str(ROOT / "infrastructure/docker-compose.yml")]


class Problem(Exception):
    """Operator-safe error message."""
