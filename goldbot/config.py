"""Loads config.toml and the .env file (login details)."""
import os
import tomllib
from pathlib import Path

from .smc import StrategyConfig

ROOT = Path(__file__).resolve().parent.parent


def load_config(path: str | Path = ROOT / "config.toml") -> dict:
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    cfg["strategy_obj"] = StrategyConfig(**cfg["strategy"])
    return cfg


def load_env(path: str | Path = ROOT / ".env") -> None:
    """Reads KEY=VALUE lines into environment variables. Never commit or share .env."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
