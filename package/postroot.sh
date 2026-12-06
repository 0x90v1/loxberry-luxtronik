#!/bin/sh
set -eu

folder=${3:?}
home=${5:?}
case "$folder" in *[!a-zA-Z0-9_-]*|'') exit 2 ;; esac
case "$home" in /*) ;; *) exit 2 ;; esac
case "$home" in *[!a-zA-Z0-9_./-]*) exit 2 ;; esac

unit="loxberry-warmwasser-$folder.service"
bin="$home/bin/plugins/$folder"
config="$home/config/plugins/$folder"
data="$home/data/plugins/$folder"
tmp=$(mktemp /etc/systemd/system/.luxwarmwasser.XXXXXXXX) || exit 2
trap 'rm -f -- "$tmp"' EXIT
cat >"$tmp" <<EOF || exit 2
[Unit]
Description=Luxtronik Warmwasser for LoxBerry ($folder)
Wants=network-online.target
After=network-online.target
ConditionPathExists=$config/configured

[Service]
Type=simple
User=loxberry
Group=loxberry
UMask=0077
ExecStart=/usr/bin/python3 -I -B $bin/launch.py $config $data
Restart=on-failure
RestartSec=5s
NoNewPrivileges=true
ProtectSystem=strict
PrivateTmp=true
ReadWritePaths=$data

[Install]
WantedBy=multi-user.target
EOF
chmod 0644 -- "$tmp" || exit 2
mv -fT -- "$tmp" "/etc/systemd/system/$unit" || exit 2
systemctl daemon-reload || exit 2
systemctl enable "$unit" || exit 2
systemctl restart "$unit" || exit 2
