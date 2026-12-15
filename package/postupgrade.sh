#!/bin/sh
set -eu
umask 077
folder=${3:?}
home=${5:?}
case "$folder" in *[!a-zA-Z0-9_-]*|'') exit 2 ;; esac
save="$6/.lux-upgrade"
[ -d "$save" ] || exit 2
for part in config data; do
    dest="$home/$part/plugins/$folder"
    if [ -d "$save/$part" ]; then
        cp -a -- "$save/$part/." "$dest/" || exit 2
        chmod 0700 "$dest" || exit 2
    fi
done
/usr/bin/python3 -I -B "$6/bin/configure.py" --check-idle "$home/data/plugins/$folder/state.json" || exit 2
# Do not leave a copy of local configuration in the install workspace.
[ -n "$6" ] && [ "$6" != / ] || exit 2
rm -rf -- "$save" || exit 2
