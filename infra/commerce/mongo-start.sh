#!/bin/bash
set -eu
mkdir -p /data/commerce-key
if [ ! -s /data/commerce-key/replica.key ]; then
  (umask 177; head -c 64 /dev/urandom | base64 | tr -d '\n' > /data/commerce-key/replica.key)
fi
chown mongodb:mongodb /data/commerce-key /data/commerce-key/replica.key
chmod 400 /data/commerce-key/replica.key
if [ -d /data/db/journal ]; then chmod u+rwx /data/db/journal; fi
exec docker-entrypoint.sh mongod --bind_ip_all --replSet commerce --keyFile /data/commerce-key/replica.key --wiredTigerCacheSizeGB 0.35
