#!/bin/bash
# Creates the GRE tunnels listed in /etc/ygg-gre.conf over Yggdrasil's tun0.
LOCAL=""
for i in $(seq 1 60); do
  LOCAL=$(ip -6 -o addr show dev tun0 scope global 2>/dev/null | awk '{print $4}' | cut -d/ -f1 | head -n1)
  [ -n "$LOCAL" ] && break
  sleep 2
done
[ -n "$LOCAL" ] || { echo "tun0 has no address" >&2; exit 1; }

while read -r IF REMOTE; do
  [ -z "$IF" ] && continue
  ip link show "$IF" >/dev/null 2>&1 && ip link del "$IF"
  ip link add "$IF" type ip6gre local "$LOCAL" remote "$REMOTE"
  ip link set "$IF" multicast on mtu 1280 up
done < /etc/AMANET/generated/ygg-gre.conf
