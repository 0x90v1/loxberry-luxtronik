#!/bin/sh
set -eu

folder=${3:?}
home=${5:?}
case "$folder" in *[!a-zA-Z0-9_-]*|'') exit 2 ;; esac
case "$home" in /*) ;; *) exit 2 ;; esac
case "$home" in *[!a-zA-Z0-9_./-]*) exit 2 ;; esac

unit="loxberry-warmwasser-$folder.service"
unit_path="/etc/systemd/system/$unit"
state="$home/data/plugins/$folder/state.json"
if [ -f "$unit_path" ]; then
    was_active=no
    if systemctl is-active --quiet "$unit"; then was_active=yes; fi
    systemctl stop "$unit" || exit 2
    if ! runuser -u loxberry -- /usr/bin/python3 -I "$home/bin/plugins/$folder/configure.py" --check-idle "$state"; then
        if [ "$was_active" = yes ]; then systemctl start "$unit" || exit 2; fi
        echo 'Wait for the current run and controller restoration before uninstalling.'
        exit 2
    fi
    systemctl disable "$unit" || exit 2
    rm -f -- "$unit_path" || exit 2
    systemctl daemon-reload || exit 2
fi
