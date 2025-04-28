import argparse
import logging
from pathlib import Path

import uvicorn

from .app import create_app
from .config import load_settings
from .tracing import LOG


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve Model Ferry on loopback by default.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8311)
    parser.add_argument("--config", type=Path, help="TOML file with ordered [[routes]]")
    args = parser.parse_args()
    try:
        app = create_app(load_settings(args.config))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    LOG.addHandler(logging.StreamHandler())
    LOG.setLevel(logging.INFO)
    LOG.propagate = False
    uvicorn.run(app, host=args.host, port=args.port, access_log=False)


if __name__ == "__main__":
    main()
