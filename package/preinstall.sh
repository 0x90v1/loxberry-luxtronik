#!/bin/sh
set -eu

/usr/bin/python3 -I -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' || {
    echo 'Luxtronik Warmwasser requires Python 3.9 or newer at /usr/bin/python3.'
    exit 2
}
command -v systemctl >/dev/null || {
    echo 'Luxtronik Warmwasser requires systemd.'
    exit 2
}
folder=${3:?}
home=${5:?}
case "$folder" in *[!a-zA-Z0-9_-]*|'') exit 2 ;; esac
/usr/bin/python3 -I "$6/bin/configure.py" --check-idle "$home/data/plugins/$folder/state.json" || exit 2
