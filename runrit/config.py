"""Configuration for Rúnrit.

Addresses, port and the data root live in a TOML file on the machine
that runs the hall — never as defaults in code (house law: no
hardcoded IP addresses; configuration belongs on the machine).
"""

from __future__ import annotations

import os
import pathlib
from pathlib import Path
import tomllib
from dataclasses import dataclass


class ConfigError(Exception):
    """Raised when the configuration is missing or incomplete."""


@dataclass
class Config:
    host: str
    port: int
    data_root: pathlib.Path
    cache_dir: pathlib.Path | None = None
    session_days: int = 30
    cookie_secure: bool = False
    lockout_threshold: int = 10
    lockout_minutes: int = 15

    def __post_init__(self):
        self.data_root = Path(self.data_root)
        if self.cache_dir is None:
            self.cache_dir = self.data_root / ".cache"
        else:
            self.cache_dir = Path(self.cache_dir)

    @property
    def files_dir(self) -> pathlib.Path:
        """DERIVED, never configured separately: data_root/files.

        Documented as derived in deploy/runrit.conf.example; the Store
        keeps its own on-disk layout under data_root (see
        docs/store-layout.md), this property names the derived home.
        """
        return self.data_root / "files"

    @property
    def meta_dir(self) -> pathlib.Path:
        """DERIVED, never configured separately: data_root/.runrit."""
        return self.data_root / ".runrit"


_REQUIRED_KEYS = ("host", "port", "data_root")


def load_config(path=None) -> Config:
    """Load configuration from a TOML file.

    The file is taken from *path* when given, otherwise from the
    RUNRIT_CONFIG environment variable.  host, port and data_root are
    required; a missing file or a missing key raises ConfigError
    naming exactly what is missing.
    """
    if path is None:
        env_path = os.environ.get("RUNRIT_CONFIG")
        if not env_path:
            raise ConfigError(
                "No configuration file was given: pass a path to "
                "load_config() or set the RUNRIT_CONFIG environment "
                "variable to the path of the hall's TOML config file."
            )
        path = env_path
    cfg_path = pathlib.Path(path)
    if not cfg_path.is_file():
        raise ConfigError(f"Configuration file is missing: {cfg_path}")
    try:
        with cfg_path.open("rb") as fh:
            raw = tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(
            f"Configuration file {cfg_path} is not valid TOML: {exc}"
        ) from exc
    missing = [key for key in _REQUIRED_KEYS if key not in raw]
    if missing:
        raise ConfigError(
            "Configuration file {} is missing required key(s): {}".format(
                cfg_path, ", ".join(missing)
            )
        )
    return Config(
        host=str(raw["host"]),
        port=int(raw["port"]),
        data_root=pathlib.Path(str(raw["data_root"])).expanduser(),
        cache_dir=(pathlib.Path(str(raw["cache_dir"])).expanduser()
                   if raw.get("cache_dir") else None),
        session_days=int(raw.get("session_days", 30)),
        cookie_secure=bool(raw.get("cookie_secure", False)),
        lockout_threshold=int(raw.get("lockout_threshold", 10)),
        lockout_minutes=int(raw.get("lockout_minutes", 15)),
    )


def ensure_dirs(cfg: Config) -> None:
    """Create the data root (and any parents) if it does not exist."""
    pathlib.Path(cfg.data_root).mkdir(parents=True, exist_ok=True)
