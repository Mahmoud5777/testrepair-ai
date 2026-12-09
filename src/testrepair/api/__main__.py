"""Start the local server without access logs containing resource identifiers."""

import argparse
import logging
import os
from pathlib import Path

import uvicorn

from .server import create_app


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local TestRepair API.")
    parser.add_argument("--port", type=int, default=int(os.getenv("TESTREPAIR_API_PORT", "8000")))
    parser.add_argument("--storage-dir", type=Path)
    args = parser.parse_args()
    logger = logging.getLogger("testrepair.api")
    logger.addHandler(logging.StreamHandler())
    logger.setLevel(logging.INFO)
    logger.propagate = False
    uvicorn.run(create_app(args.storage_dir), host=os.getenv("TESTREPAIR_API_HOST", "127.0.0.1"),
                port=args.port, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    main()
