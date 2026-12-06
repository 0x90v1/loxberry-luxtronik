"""Run the shared service with the appropriate vendored WebSocket wheel."""

import os
import sys
from pathlib import Path


def main():
    if sys.version_info < (3, 9) or len(sys.argv) not in (3, 4):
        raise SystemExit("Usage: launch.py CONFIG_DIR DATA_DIR [--probe] (Python 3.9+)")
    config, data = map(Path, sys.argv[1:3])
    if len(sys.argv) == 4 and sys.argv[3] != "--probe":
        raise SystemExit("Only --probe is supported as an optional argument")
    base = Path(__file__).resolve().parent
    version = "1.9.0" if sys.version_info[:2] == (3, 9) else "1.9.2"
    wheel = base / "vendor" / f"websocket_client-{version}-py3-none-any.whl"
    if not wheel.is_file():
        raise SystemExit("Packaged WebSocket dependency is missing")
    sys.path[:0] = [str(wheel), str(base)]
    os.environ.update(
        HTTP_BIND="0.0.0.0",
        HTTP_PORT="8074",
        LUX_PORT="502",
        LUX_UNIT="1",
        STATE_FILE=str(data / "state.json"),
    )
    from service import main as run_service
    from settings import load

    sys.argv[1:] = sys.argv[3:]
    run_service(lambda: load(config))


if __name__ == "__main__":
    main()
