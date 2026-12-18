"""Rúnrit entry point: python -m runrit --config /etc/runrit/runrit.conf

Loads the TOML config (WS-1 shape: host/port/data_root, optional
cache_dir), builds the unified server (door + account + file/carve +
static web) and serves forever. Stdlib only.
"""
from __future__ import annotations

import argparse

from runrit.app import build_server
from runrit.config import ensure_dirs, load_config


def main(argv=None):
    parser = argparse.ArgumentParser(prog="runrit")
    parser.add_argument("--config", default=None,
                        help="path to the TOML config (or set RUNRIT_CONFIG)")
    args = parser.parse_args(argv)
    cfg = load_config(args.config)
    ensure_dirs(cfg)
    server = build_server(cfg)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
