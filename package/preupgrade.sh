#!/bin/sh
set -eu
umask 077
folder=${3:?}
home=${5:?}
case "$folder" in *[!a-zA-Z0-9_-]*|'') exit 2 ;; esac
save="$6/.lux-upgrade"
mkdir -m 700 "$save" || exit 2
for part in config data; do
    source="$home/$part/plugins/$folder"
    if [ -d "$source" ]; then
        [ ! -L "$source" ] || exit 2
        cp -a -- "$source" "$save/$part" || exit 2
    fi
done
