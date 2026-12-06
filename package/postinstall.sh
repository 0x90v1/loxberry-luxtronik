#!/bin/sh
set -eu
umask 077

folder=${3:?}
home=${5:?}
case "$folder" in *[!a-zA-Z0-9_-]*|'') exit 2 ;; esac
config="$home/config/plugins/$folder"
data="$home/data/plugins/$folder"
mkdir -p -- "$config" "$data" || exit 2
chmod 0700 -- "$config" "$data" || exit 2
