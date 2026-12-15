"""LoxBerry setup and lifecycle checks for the shared Luxtronik service."""

import argparse
import getpass
import ipaddress
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from settings import Settings, generate_token, load, save


ACTIVE = {"queued", "preparing", "confirming", "heating", "ending"}


def check_idle(path):
    if not path.exists():
        return
    try:
        run = json.loads(path.read_text(encoding="utf-8"))["run"]
        phase = run["phase"]
    except (OSError, ValueError, KeyError, TypeError):
        raise SystemExit("Stored run state could not be checked") from None
    if phase == "ready" and run.get("mode") == "legionella":
        finished = run.get("finished_at")
        if not isinstance(finished, (int, float)) or time.time() - finished <= 300:
            raise SystemExit("Wait for the electric heater handover window to end")
    if (phase in ACTIVE or phase not in {"idle", "ready", "failed"}
            or run.get("installer_cleanup_error") or run.get("extra_cleanup_pending")
            or run.get("reason") == "extra_stop_unverified"):
        raise SystemExit("A warm-water run or controller restoration is still pending")


def write_private(path, value):
    fd, name = tempfile.mkstemp(prefix=".configure-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="ascii") as stream:
            stream.write(value + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def get_credential(label, current, pattern):
    label = label + (" [Enter keeps stored value]" if current else "")
    value = getpass.getpass(label + ": ").strip()
    value = value or current
    if not re.fullmatch(pattern, value):
        raise SystemExit("An entered credential has an unexpected format")
    return value


def get_ipv4(label, current):
    entered = input(label + (" [Enter keeps stored address]" if current else "") + ": ").strip()
    try:
        return str(ipaddress.IPv4Address(entered or current))
    except ValueError:
        raise SystemExit("A valid IPv4 address is required") from None


def instance_paths():
    here = Path(__file__).resolve()
    return here.parents[3], here.parent.name


def migrate_legacy(config):
    current = load(config)
    save(config, current)
    for name in ("lux-host", "loxone-peer", "lux-web-password", "lux-installer-code", "api-token"):
        (config / name).unlink(missing_ok=True)


def configure():
    if not sys.stdin.isatty():
        raise SystemExit("Run configuration in a local or SSH terminal with a TTY")
    home, folder = instance_paths()
    unit = f"loxberry-warmwasser-{folder}.service"
    state = subprocess.run(["systemctl", "show", "-p", "ActiveState", "--value", unit],
                           capture_output=True, text=True, timeout=5, check=False)
    if state.returncode or state.stdout.strip() not in {"inactive", "failed"}:
        raise SystemExit("Stop the service before changing credentials")
    check_idle(home / "data" / "plugins" / folder / "state.json")
    config = home / "config" / "plugins" / folder
    config.mkdir(mode=0o700, parents=True, exist_ok=True)
    ready = config / "configured"
    current = load(config) if ready.exists() else Settings("", "", "", "", "")
    lux_address = get_ipv4("Luxtronik IPv4", current.lux_host)
    loxone_address = get_ipv4("Loxone Miniserver IPv4", current.loxone_peer)
    web_value = get_credential("Luxtronik web password", current.web_password, r"[0-9]{6}")
    installer_value = get_credential("Luxtronik installer code", current.installer_code, r"[0-9]{4}")
    api_value = getpass.getpass("API token [Enter keeps or generates value]: ").strip()
    save(config, Settings(lux_address, loxone_address, web_value, installer_value,
                          api_value or current.api_token or generate_token()))
    write_private(ready, "configured")
    print(f"Credentials saved. Start the service with sudo systemctl start {unit}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-idle", type=Path)
    parser.add_argument("--migrate-legacy", action="store_true")
    parser.add_argument("--show-token", action="store_true", help="Show the instance token in an interactive terminal")
    args = parser.parse_args()
    if args.check_idle is not None:
        check_idle(args.check_idle)
    elif args.show_token or args.migrate_legacy:
        home, folder = instance_paths()
        config = home / "config" / "plugins" / folder
        if args.migrate_legacy:
            migrate_legacy(config)
        else:
            if not sys.stdout.isatty():
                raise SystemExit("Use an interactive terminal")
            print(load(config).api_token)
    else:
        configure()


if __name__ == "__main__":
    main()
