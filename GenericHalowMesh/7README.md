# Tor-Backed Overlay Tunnel for Babel Mesh Nodes

How to give every field node a tunnel back to a central **core** node, carried over Tor, so that client subnets behind different nodes can reach each other even when no wireless path exists. Babel (`babeld`) picks the best path (wlan1, wlan2, or the tunnel) automatically.

Status: the two-node proof of concept was built and tested layer by layer (Yggdrasil peering, GRE tunnel, Babel). Sections marked **(untested)** are design recommendations for scaling, not things that have been run yet. There is **no application-level encryption design here yet**; see "Security and anonymity notes".

---

## 1. Architecture

```
 Field node A                                   Core node                                  Field node B
 ------------                                   ---------                                  ------------
 eth0  10.10.100.1/24  (client LAN)             eth0  10.10.1.1/24  (client LAN)           eth0  10.10.207.1/24
 wlan1/wlan2  <-- Babel over radio -->  ...     wlan1/wlan2                    ...         wlan1/wlan2
 ygg-gre  (GRE tunnel, Babel runs here)  <-->   ygg-gre-A  <-- one per field -->  ygg-gre-B  <--> ygg-gre
    |                                              |                                  |
 tun0  (Yggdrasil address, 200::/7)              tun0                                tun0
    |                                              |                                  |
 Yggdrasil peer link, dials out through Tor ----> Tor onion service (Listen 127.0.0.1:56603)
 (sockstls://127.0.0.1:9050/<core>.onion:56603)
```

The layers, from the bottom up:

| Layer | What it is | Why it is needed |
|---|---|---|
| **Tor** | Carries TCP streams only (no UDP, no ICMP, no raw IP). The core runs an onion service; field nodes reach it through their local SOCKS proxy on port 9050. | Anonymity: the core's and field nodes' real IPs are never exposed to each other. |
| **Yggdrasil** | Turns a TCP stream into a virtual IPv6 interface (`tun0`) with a stable `200::/7` address derived from the node's key. | Tor cannot carry IP packets by itself. Yggdrasil can peer over a SOCKS/TCP connection and gives every node an IPv6 address that works end to end. |
| **ip6gre tunnel** (`ygg-gre`) | A GRE tunnel whose outer addresses are the two nodes' Yggdrasil addresses. | Yggdrasil carries IPv6 only. GRE gives a proper point-to-point interface that can carry IPv4 and Babel's multicast, so your IPv4 client subnets can route across it. |
| **Babel** (`babeld`) | Routing daemon that treats `ygg-gre` as just another link, next to `wlan1` and `wlan2`. | Automatically chooses the best path to every other node's client subnet. |

### Topology for many nodes: hub and spoke

- **Field nodes** open exactly one outbound Yggdrasil peering, to the core (through Tor), and build exactly one GRE tunnel, to the core.
- **The core** only listens (onion service). It has **one GRE tunnel per field node**, each with its own interface name (`ygg-gre-<name>`).
- Babel on the core learns each field node's client subnet on one tunnel and re-announces it on the others, so field A can reach field B through the core without any extra configuration.
- Cost: field-to-field traffic goes through the core, so it crosses Tor twice. A full mesh of tunnels between field nodes is possible but not recommended; it multiplies Tor circuits and tunnels per node.

---

## 2. Planning (do this before touching any node)

Keep an inventory table. Every value below must be unique per node.

| Node | Role | Client LAN (eth0) | Yggdrasil address | Onion address | GRE interface |
|---|---|---|---|---|---|
| core | core | 10.10.1.1/24 | 200:... | (core onion) | one per field node |
| field-01 | field | 10.10.100.1/24 | 201:... | not needed | ygg-gre |
| field-02 | field | 10.10.207.1/24 | 202:... | not needed | ygg-gre |

Rules:

1. **Every node gets its own client subnet**, a /24 carved out of one parent range (this guide uses `10.10.0.0/16`). Subnets must not overlap.
2. **Never copy an SD card image from one node to another** after Yggdrasil or Tor are configured. A cloned image has the same Yggdrasil key (so the same address) and the same onion key. On every cloned node, regenerate the Yggdrasil config (section 4.3) and delete `/var/lib/tor/yggdrasil_service/` before Tor first starts.
3. Interface names are limited to 15 characters on Linux. Keep names short, such as `ygg-gre-f01`.
4. Keep the uplink network (the wlan0 / DHCP network) outside your parent range. In this guide the uplink is `10.211.203.0/24`, which is outside `10.10.0.0/16`, so Babel never learns or announces it.

---

## 3. Prerequisites

- Debian-based OS (tested on Raspberry Pi OS), kernel **5.2 or newer** (`uname -r`). Babel carries IPv4 routes through an IPv6 next hop (the tunnel has no IPv4 addresses), and that needs 5.2+.
- Internet access on each node through an uplink (wlan0 in this setup). Tor needs this to reach its relays.
- `babeld` installed, with `wlan1` and `wlan2` already working as mesh radios (out of scope here).
- IPv4 forwarding enabled on every node:

```bash
sysctl net.ipv4.ip_forward                # must say = 1
echo 'net.ipv4.ip_forward=1' | sudo tee /etc/sysctl.d/99-forward.conf
sudo sysctl --system
```

- If a node runs a firewall or Docker, confirm forwarding is allowed: `sudo iptables -S FORWARD` should start with `-P FORWARD ACCEPT`. (Docker's own rules only affect traffic to and from `docker0`; on the PoC node they did not interfere.)

---

## 4. Build a node (every node, core and field)

### 4.1 Uplink (wlan0) used for Tor

This is the PoC's manual method. It does not survive a reboot, so use your normal network manager for permanent nodes. Replace the SSID and password. Be aware that the password ends up in your shell history.

```bash
wpa_passphrase "wifi" "password" | sudo tee /etc/wpa_supplicant/wlan0.conf
sudo wpa_supplicant -B -i wlan0 -c /etc/wpa_supplicant/wlan0.conf
sudo dhcpcd wlan0
```

Confirm internet access (`ping -c 2 1.1.1.1`) before continuing.

### 4.2 Install Tor and Yggdrasil

```bash
sudo apt update
sudo apt install tor yggdrasil
```

Package names are lowercase. If apt cannot find `yggdrasil`, add the Yggdrasil project's apt repository first (see the Yggdrasil documentation for your distribution).

### 4.3 Generate and secure the Yggdrasil config

```bash
sudo sh -c 'umask 027; /usr/sbin/yggdrasil -genconf > /etc/yggdrasil/yggdrasil.conf'
sudo chown root:yggdrasil /etc/yggdrasil/yggdrasil.conf
sudo chmod 640 /etc/yggdrasil/yggdrasil.conf
```

This creates the node's **private key** (and so its permanent Yggdrasil address). Never paste this file into chats, tickets or repos. Validate it; the exit status must be 0:

```bash
sudo /usr/sbin/yggdrasil -useconffile /etc/yggdrasil/yggdrasil.conf -normaliseconf >/dev/null
echo "config check exit status: $?"
```

### 4.4 Edit the Yggdrasil settings

Open the file with `sudo nano /etc/yggdrasil/yggdrasil.conf` and **change the existing entries** rather than adding duplicate keys.

**Both roles:** turn off multicast discovery so the node never finds or joins other Yggdrasil networks on the local network:

```
MulticastInterfaces: []
```

**Core node:** listen on localhost only (Tor's onion service will forward to this port) and dial nobody:

```
Listen: ["tls://127.0.0.1:56603"]
Peers: []
```

**Field node:** dial the core through the local Tor SOCKS proxy (you get the core's onion address in section 5). Replace `CORE_ONION_ADDRESS` with the full `xxxx.onion` hostname:

```
Peers: ["sockstls://127.0.0.1:9050/CORE_ONION_ADDRESS:56603"]
```

Field nodes do not need `Listen` or an onion service. (In the PoC both nodes dialed each other, which produced two redundant links. That works, but is not the design to scale.)

---

## 5. Tor onion service (core only)

On the core, add this to the bottom of `/etc/tor/torrc` (`sudo nano /etc/tor/torrc`):

```
HiddenServiceDir /var/lib/tor/yggdrasil_service/
HiddenServicePort 56603 127.0.0.1:56603
```

This publishes an onion service whose port 56603 forwards to the core's local Yggdrasil listener. Validate both configs, then start everything:

```bash
sudo tor --verify-config -f /etc/tor/torrc
sudo systemctl enable --now yggdrasil
sudo systemctl restart tor@default
```

(Service names are case-sensitive: `yggdrasil`, not `Yggdrasil`.)

Read the onion address Tor generated. It can take a minute to appear:

```bash
sudo cat /var/lib/tor/yggdrasil_service/hostname
```

- **Back up `/var/lib/tor/yggdrasil_service/`** (it holds the onion's private key). If it is lost, the core gets a new address and every field node's `Peers` line must be updated.
- Put the core's onion address in every field node's `Peers` line (section 4.4), then on each field node run `sudo systemctl enable --now yggdrasil` and `sudo systemctl restart yggdrasil`.

### 5.1 Check that the peering is up

Run on each node:

```bash
systemctl is-active yggdrasil tor@default       # active, active
sudo yggdrasilctl getPeers                      # State = Up
sudo yggdrasilctl getSelf                       # shows this node's Yggdrasil address
```

The peers table should show the other end as `Up`. Round-trip times of 500-900 ms and some packet loss are normal over Tor.

If the peer never comes up, test that the onion service is reachable from the field node:

```bash
curl --socks5-hostname 127.0.0.1:9050 \
  --connect-timeout 60 --max-time 75 -v \
  http://CORE_ONION_ADDRESS:56603/
```

This is only a reachability test. The port speaks TLS, not HTTP, so a successful connection typically ends in an empty-reply or TLS-style error. What matters is that the connection to the onion address is established. Timeouts or "host unreachable" errors point at Tor or the onion service, not at Yggdrasil.

### 5.2 Check that Yggdrasil traffic really goes through `tun0`

On each node, using the other node's Yggdrasil address (from `getSelf` on that node):

```bash
ip -6 route get <PEER_YGG_ADDRESS>              # must say: dev tun0
ping -6 -c 4 -W 10 <PEER_YGG_ADDRESS>
```

Do not continue until pings get replies. The first few may be lost.

---

## 6. GRE tunnel (one per field/core pair)

Gather, for each pair: the field node's Yggdrasil address (`$FIELD_YGG`) and the core's (`$CORE_YGG`).

**On the field node:**

```bash
sudo ip link add ygg-gre type ip6gre local $FIELD_YGG remote $CORE_YGG
sudo ip link set ygg-gre multicast on mtu 1280 up
```

**On the core** (repeat per field node, with a unique name each time):

```bash
sudo ip link add ygg-gre-f01 type ip6gre local $CORE_YGG remote $FIELD_YGG
sudo ip link set ygg-gre-f01 multicast on mtu 1280 up
```

What the options do:

- `local` / `remote` are the two ends' Yggdrasil addresses, so the GRE packets travel through `tun0` and Tor.
- `multicast on` is required. Point-to-point tunnels are created without the MULTICAST flag, and Babel uses IPv6 multicast to find neighbors.
- `mtu 1280` is the smallest MTU IPv6 permits and leaves room for the extra headers of tunnel-in-tunnel.

Verify on each end:

```bash
ip link show ygg-gre                 # flags include POINTOPOINT,MULTICAST,UP,LOWER_UP and mtu 1280
ip -6 addr show ygg-gre              # has an fe80:: link-local address
```

The link-local address is built automatically from the last 32 bits of the node's own Yggdrasil address. Link-local addresses only need to be unique per link, so the core can have the same `fe80::` address on all of its tunnels.

Ping across the tunnel itself (this tests GRE with Babel still out of the picture), using the **other end's** `fe80::` address:

```bash
ping -6 -c 6 -W 10 -I ygg-gre fe80::XXXX:XXXX
```ip link show ygg-gre                 # flags include POINTOPOINT,MULTICAST,UP,LOWER_UP and mtu 1280
ip -6 addr show ygg-gre              # has an fe80:: link-local address

You can ignore the "may require ifname or scope-id" warning. Replies mean the whole chain works. Optionally watch the packets arrive on the far end with `sudo tcpdump -ni ygg-gre icmp6`.

The tunnel is deleted with `sudo ip link del ygg-gre` and does **not** survive a reboot; see section 9.

---

## 7. Babel configuration

Write `/etc/babeld.conf` on **every node**, changing only the subnet in the `redistribute proto 2` line to that node's own client subnet. Back up the old file first (`sudo cp /etc/babeld.conf /etc/babeld.conf.bak`).

Field node (example client subnet 10.10.100.0/24):

```bash
sudo tee /etc/babeld.conf >/dev/null <<'EOF'
interface wlan1 type wireless
interface wlan2 type wireless
interface ygg-gre type tunnel hello-interval 20 update-interval 60

# only learn client subnets from neighbors
in ip 10.10.0.0/16 allow
in deny

# announce only this node's client subnet (the connected eth0 route)
redistribute proto 2 ip 10.10.100.0/24 allow
redistribute local deny
redistribute deny
EOF
```

Core: the same, but with one `interface ... type tunnel ...` line per tunnel, and the core's own client subnet:

```
interface wlan1 type wireless
interface wlan2 type wireless
interface ygg-gre-f01 type tunnel hello-interval 20 update-interval 60
interface ygg-gre-f02 type tunnel hello-interval 20 update-interval 60

in ip 10.10.0.0/16 allow
in deny

redistribute proto 2 ip 10.10.1.0/24 allow
redistribute local deny
redistribute deny
```

Then restart and read the log:

```bash
sudo systemctl restart babeld
sleep 45
journalctl -u babeld --since "2 minutes ago" --no-pager
```

### 7.1 What each line means

| Line | Meaning |
|---|---|
| `interface wlan1 type wireless` | Run Babel on this radio, using wireless link-quality metrics. |
| `interface ygg-gre type tunnel hello-interval 20 update-interval 60` | Run Babel over the tunnel, treated as a slow overlay link. The long timers (20 s hellos, 60 s updates) stop Tor's latency and jitter from making Babel declare the neighbor dead every few minutes. |
| `in ip 10.10.0.0/16 allow` / `in deny` | **Import filter** (see below). |
| `redistribute proto 2 ip 10.10.100.0/24 allow` | Announce this node's client subnet. `proto 2` is the "kernel" route protocol, which is what the automatic connected route for eth0's subnet uses. (`redistribute local` would match only the node's own `/32` host addresses and would not work for this.) |
| `redistribute local deny`, `redistribute deny` | Announce nothing else: not the uplink network, not Yggdrasil addresses, not Docker networks, not default routes. |

Babel does **not** run on `eth0`. The client LAN does not need routing-protocol chatter; the node just announces the subnet.

### 7.2 What does `in ip 10.10.0.0/16 allow` actually do?

It is a **filter on which routes Babel is willing to accept**, not a network that anything is attached to, and not a filter on who the neighbor is.

- When a neighbor announces "I can reach prefix X", Babel checks X against the filter. If X falls inside `10.10.0.0/16` (for example `10.10.207.0/24`), the route is accepted and installed. Anything else (`fe80::` addresses, `200::/7`, a default route, `192.168.x.x`, ...) hits `in deny` and is ignored.
- Which interface or which neighbor sent it does not matter; only the **announced prefix** is compared.
- It filters **routes**, not traffic. Packets are never matched against it.

Why it matters here: without it, a neighbor could accidentally or deliberately announce a route to a Yggdrasil address. That route would be more specific than `200::/7 dev tun0`, and your GRE tunnel's own packets would start flowing over the radio instead of through Tor, breaking anonymity (or looping the tunnel through itself). The filter makes that impossible.

**Subnet masks and `/16` vs `/24`:** these do not conflict. Each node's client LAN really is a `/24` (hosts use mask `255.255.255.0`). The `/16` is only an umbrella range used for matching, and every `/24` you assign sits inside it. Different networks with different masks talk to each other all the time; that is what routers do. A mask only matters on a single link, where a host uses it to decide "is this destination on my LAN, or do I send it to the gateway?" Do not configure any host with the `/16` mask. Hosts keep their `/24`.

Adjustments:

- If you use client subnets outside `10.10.0.0/16`, widen the filter or add more `in ip ... allow` lines **before** `in deny`.
- The filter does not authenticate announcements. Any neighbor can still announce a prefix inside the range (for example, someone else's subnet). That is acceptable for a proof of concept, but needs addressing before a real deployment.

---

## 8. Verification checklist (per node, after Babel is up)

```bash
ip route show proto babel
```

Expect each *other* node's client subnet through the tunnel (or a radio, if one is in range and better), for example `10.10.207.0/24 via inet6 fe80::... dev ygg-gre`.

**Anonymity check.** Run this after Babel has converged and again later; it must still say `dev tun0`:

```bash
ip -6 route get <PEER_YGG_ADDRESS>
```

**End-to-end test.** Ping from one client subnet to another, setting the source address so the reply has a route back:

```bash
ping -c 4 -W 10 -I 10.10.100.1 10.10.207.1       # run on the node owning 10.10.100.0/24
ping -c 4 -W 10 -I 10.10.207.1 10.10.100.1       # run on the other node
```

Then test with a real client device plugged into each node's eth0, and a field-to-field test through the core once there are three or more nodes.

To test the tunnel path specifically, make the radios unavailable (or test where there is no wireless link, as with the PoC's node1, whose wlan1 and wlan2 had no carrier) so Babel has only the tunnel.

---

## 9. Making it survive a reboot (untested)

`ip link add` tunnels vanish on reboot, and a GRE tunnel needs `tun0`'s address to exist first. Also persist forwarding (section 3) and the uplink. A possible approach:

`/etc/ygg-gre.conf` (one line per tunnel: interface name, then remote Yggdrasil address):

```
ygg-gre-f01 201:aaaa:...
ygg-gre-f02 202:bbbb:...
```

`/usr/local/sbin/ygg-gre-up.sh` (make it executable with `sudo chmod +x`):

```bash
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
```

`/etc/systemd/system/ygg-gre.service`:

```
[Unit]
Description=GRE tunnels over Yggdrasil
After=yggdrasil.service
Wants=yggdrasil.service
Before=babeld.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/sbin/ygg-gre-up.sh

[Install]
WantedBy=multi-user.target
```

Enable with `sudo systemctl daemon-reload && sudo systemctl enable --now ygg-gre`. Field nodes have just one line in `/etc/ygg-gre.conf`. If you add a field node later, add a line on the core, run `sudo systemctl restart ygg-gre`, and add the interface to the core's `babeld.conf` (then restart babeld). Check on a spare node and a test reboot before relying on this.

---

## 10. Troubleshooting

| Symptom | Check |
|---|---|
| `yggdrasilctl getPeers` shows no peer or `Down` | Tor running (`systemctl is-active tor@default`), node has internet access, correct onion address in `Peers`, onion hostname file exists on the core, `Listen` port on the core matches `HiddenServicePort`. Run the `curl --socks5-hostname` test in section 5.1. |
| Peer is `Up` but pings to its Yggdrasil address fail | Give it a minute after (re)starts. Check `ip -6 route get <peer>` says `dev tun0`. Some loss over Tor is normal. |
| `ip link add ... ip6gre` fails | `sudo modprobe ip6_gre`, then retry. Check that `local` is exactly this node's `tun0` address. |
| GRE ping works one way only | Wrong `local` / `remote` on one end (addresses swapped or typos). |
| Babel finds no neighbor on the tunnel | `ip link show ygg-gre` must include `MULTICAST`. Check `journalctl -u babeld`. Confirm the tunnel name in `babeld.conf` matches `ip link`. Wait at least 60 s (slow timers). |
| Babel route appears but client pings fail | `sysctl net.ipv4.ip_forward` on every node in the path, firewall FORWARD policy, and use `ping -I <your client-side IP>` so the source address has a route back. |
| `ip -6 route get <peer ygg address>` no longer says `dev tun0` | A route to a Yggdrasil address leaked in over a radio. Check the `in` filter exists and was reloaded (`systemctl restart babeld`), and look at `ip -6 route show proto babel`. |
| Tunnel disappeared after reboot | Expected; see section 9. |
| Everything breaks when a node gets a default route over the mesh | Tor's own connections to its relays can end up inside the tunnel they carry. Never let Babel import or announce a default route (the `in deny` / `redistribute deny` lines prevent this). |

---

## 11. Scaling notes and limitations

- **One tunnel per field node on the core.** This is fine for dozens of nodes if you script it (section 9). Keep an inventory table.
- **Performance:** expect roughly 0.5-2 s latency and uneven throughput. TCP inside TCP (client traffic inside Yggdrasil inside Tor) behaves badly under loss. Treat the tunnel as a fallback or backbone for light traffic, not as the preferred path; consider giving the tunnel a worse cost than your radios so Babel prefers wireless links when they are up (tune after the basic version works).
- **Single point of failure:** the core. If it goes down, nodes only reach each other over radios.
- **Route authenticity:** nothing stops a rogue neighbor from announcing someone else's subnet. Add checks before opening the network to others.
- **Onion service access:** anyone who knows the core's onion address can attempt to peer with it. Tor v3 client authorization (`ClientOnionAuthDir` on field nodes, authorized-clients files in the onion service directory) and Yggdrasil's `AllowedPublicKeys` list on the core are the two ways to restrict who can connect. Neither is configured in this guide.

---

## 12. Security and anonymity notes

- **What is hidden:** the tunnel hides the network location of each node from the others and from observers of the uplink (they see Tor traffic). Yggdrasil also encrypts traffic between nodes. The GRE layer itself adds no encryption.
- **What is not hidden:** traffic between nodes over wlan1 and wlan2 is not anonymous or encrypted by this setup. Yggdrasil addresses are permanent identifiers tied to each node's key, and a Yggdrasil address is only as anonymous as the people who know it.
- **Keep secret:** `/etc/yggdrasil/yggdrasil.conf` (private key) and `/var/lib/tor/yggdrasil_service/` (onion key).
- **Keep Yggdrasil private:** multicast stays off and the only peer is the core over Tor, so the node never joins the public Yggdrasil network.
