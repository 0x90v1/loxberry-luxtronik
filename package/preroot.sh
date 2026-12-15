#!/bin/sh
# LoxBerry 4 removes the previous plugin directories before preinstall.
set -eu
folder=${3:?}
home=${5:?}
case "$folder" in *[!a-zA-Z0-9_-]*|'') exit 2 ;; esac
case "$home" in /*) ;; *) exit 2 ;; esac
case "$home" in *[!a-zA-Z0-9_./-]*) exit 2 ;; esac
unit="loxberry-warmwasser-$folder.service"
check() {
    runuser -u loxberry -- /usr/bin/python3 -I -B "$1/bin/configure.py" --check-idle "$home/data/plugins/$folder/state.json"
}
# Check prerequisites before any destructive installer step.
runuser -u loxberry -- /bin/sh "$6/preinstall.sh" "$@" || exit 2
if systemctl is-active --quiet "$unit"; then
    systemctl stop "$unit" || exit 2
    if ! check "$6"; then
        systemctl start "$unit" || exit 2
        exit 2
    fi
fi
