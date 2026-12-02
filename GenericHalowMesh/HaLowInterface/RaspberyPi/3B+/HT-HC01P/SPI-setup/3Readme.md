# Raspberry Pi Wi-Fi HaLow Mesh Node — Advanced Network Configuration

This guide configures the network services on a Raspberry Pi HaLow mesh node after the Morse Micro radio driver is installed and the wireless interface is operational.

It covers:

- Babel for dynamic routing between mesh nodes.
- NetworkManager for the Ethernet LAN interface.
- IPv6 forwarding and automatic address generation.
- `dnsmasq` for DHCP on the Ethernet LAN.
- Service startup and basic verification.

> **Important:** This guide assumes `wlan2` is the HaLow mesh interface and `eth0` is the Ethernet LAN interface. Verify the interface names on your system before applying the configuration.

## 1. Network Layout

Example addressing for one node:

| Component | Interface | Address |
|---|---|---|
| HaLow mesh | `wlan2` | IPv6 mesh addressing |
| Ethernet LAN | `eth0` | `10.10.100.1/24` |
| Connected end-user device | Ethernet | `10.10.100.2` via DHCP |
| Default internet route | `wlan1` | Existing upstream connection |

The example uses `10.10.100.0/24` for the Ethernet LAN. Assign a unique subnet to each node when connecting multiple LANs through the mesh.

**Addressing note:** The original notes mention deriving a LAN subnet from an IPv6 EUI-64 address. That mapping has not yet been implemented here. Do not assume the example subnet is automatically generated from the node's IPv6 address.

## 2. Install Required Packages

Update package lists and install the network utilities:

```bash
sudo apt update
sudo apt install -y babeld dnsmasq iw
```

- `babeld` provides dynamic routing across the mesh.
- `dnsmasq` provides DHCP services to Ethernet-connected devices.
- `iw` provides wireless interface inspection and configuration tools.

## 3. Configure Babel Routing

Babel allows nodes to exchange routes dynamically instead of requiring every mesh route to be configured manually.

### Identify the interfaces

Check the actual interface names:

```bash
iw dev
ip -br link
ip -br addr
```

For this example:

```bash
MESH_IF="wlan2"
LAN_IF="eth0"
```

### Configure Babel

Back up the existing configuration before replacing it:

```bash
sudo cp -a /etc/babeld.conf /etc/babeld.conf.bak
```

Create the configuration:

```bash
sudo nano /etc/babeld.conf
```

Example configuration:

```text
#### OLD ####
#interface wlan2 type wireless
#interface eth0

#redistribute ip 10.10.100.0/24
#### END OLD ####
interface wlan1 type wireless
interface wlan2 type wireless
interface ygg-gre-1 type tunnel hello-interval 20 update-interval 60

# only learn client subnets from neighbors
in ip 10.10.0.0/16 allow
in deny

# announce only this node's client subnet (the connected eth0 route)
redistribute proto 2 ip 10.10.100.0/24 allow
redistribute local deny
redistribute deny
```

This configures Babel on the HaLow and Ethernet interfaces and requests redistribution of the example Ethernet subnet.

> **Routing note:** Babel configuration syntax and route redistribution behavior can vary with the installed version. Confirm that your version accepts the configuration and advertises the intended LAN prefix. Do not assume that merely enabling Babel automatically makes every connected subnet reachable.

Enable Babel at boot:

```bash
sudo systemctl enable babeld
```

Do not restart Babel until the interface and addressing configuration is ready.

## 4. Configure the Ethernet LAN

This setup uses NetworkManager rather than `/etc/network/interfaces`.

### Find the Ethernet connection profile

List the available NetworkManager profiles:

```bash
nmcli connection show
```

Identify the profile associated with `eth0`. The example below uses `netplan-eth0`; replace that name if your profile differs.

### Assign a static IPv4 address

Configure the gateway as `10.10.100.1/24`:

```bash
sudo nmcli connection modify "netplan-eth0" \
    ipv4.addresses "10.10.100.1/24"

sudo nmcli connection modify "netplan-eth0" \
    ipv4.method manual
```

Prevent this Ethernet connection from becoming the system's default IPv4 route:

```bash
sudo nmcli connection modify "netplan-eth0" \
    ipv4.never-default yes
```

This is intended to preserve the existing upstream route through `wlan1`.

Apply the changes:

```bash
sudo nmcli connection down "netplan-eth0"
sudo nmcli connection up "netplan-eth0"
```

**Warning:** If you are connected to the Pi through this Ethernet interface, taking the connection down may disconnect your session. Use a local console or another management connection when necessary.

Verify the result:

```bash
ip -4 addr show eth0
ip -4 route
nmcli connection show --active
```

The expected LAN address is `10.10.100.1/24`.

## 5. Enable IPv6 Forwarding and Address Generation

IPv6 forwarding allows the Pi to route IPv6 packets between network interfaces. Address-generation settings control how Linux generates IPv6 interface addresses.

Edit the system configuration:

```bash
sudo nano /etc/sysctl.conf
```

Ensure the following settings exist and are not commented out:

```text
net.ipv6.conf.all.forwarding=1
net.ipv6.conf.default.addr_gen_mode=0
net.ipv6.conf.wlan2.addr_gen_mode=0
```

The interface-specific setting targets `wlan2`, assumed to be the HaLow radio in this setup. If your radio has a different name, change it accordingly.

Apply the settings:

```bash
sudo sysctl -p
```

Verify the active values:

```bash
sysctl net.ipv6.conf.all.forwarding
sysctl net.ipv6.conf.default.addr_gen_mode
sysctl net.ipv6.conf.wlan2.addr_gen_mode
```

Inspect the resulting addresses:

```bash
ip -6 addr show dev wlan2
ip -6 route
```

> **Important:** Enabling IPv6 forwarding does not itself configure IPv6 addresses, advertise IPv6 prefixes, or guarantee IPv6 routing. Babel and the interface address configuration must also be correct.

## 6. Configure dnsmasq for Ethernet DHCP

The Pi will provide a DHCP lease to the end-user device connected to its Ethernet LAN.

The gateway address and DHCP range must belong to the same subnet. In this example:

- Gateway: `10.10.100.1`
- DHCP range: `10.10.100.2` through `10.10.100.2`
- Subnet: `10.10.100.0/24`

The single-address range is intentional for initial testing. Expand it when additional LAN clients are required.

### Back up and configure dnsmasq

Back up the existing configuration:

```bash
sudo cp -a /etc/dnsmasq.conf /etc/dnsmasq.conf.bak
```

Edit the configuration:

```bash
sudo nano /etc/dnsmasq.conf
```

Use:

```text
interface=eth0
bind-interfaces

dhcp-range=10.10.101.2,10.10.101.2,255.255.255.0,1m
dhcp-option=3,10.10.101.1
```

This configuration:

- Limits DHCP service to `eth0`.
- Assigns the single address `10.10.100.2`.
- Uses a 12-hour lease.
- Advertises `10.10.100.1` as the default gateway.

The gateway option is correct for the LAN subnet, but end-user internet access will only work if the Pi has an appropriate upstream route and forwarding/firewall configuration.

Enable DHCP service at boot:

```bash
sudo systemctl enable dnsmasq
```

## 7. Restart and Verify Services

After configuring the interfaces, Babel, and DHCP, restart the services:

```bash
sudo systemctl restart babeld
sudo systemctl restart dnsmasq
```

Check their status:

```bash
systemctl --no-pager --full status babeld
systemctl --no-pager --full status dnsmasq
```

Check for configuration or startup errors:

```bash
sudo journalctl -u babeld -b --no-pager -n 80
sudo journalctl -u dnsmasq -b --no-pager -n 80
```

Verify the network:

```bash
ip -br addr
ip -4 route
ip -6 route
iw dev
```

### Initial success checklist

- [ ] `eth0` has the static address `10.10.100.1/24`.
- [ ] `wlan2` is present and is the intended HaLow mesh interface.
- [ ] IPv6 forwarding is enabled.
- [ ] `babeld` starts without configuration errors.
- [ ] `dnsmasq` starts without configuration errors.
- [ ] An Ethernet-connected device receives `10.10.100.2`.
- [ ] The client identifies `10.10.100.1` as its gateway.
- [ ] Babel advertises and learns the intended routes.

## 8. Troubleshooting

### Ethernet does not receive its configured address

Check the NetworkManager profile and device state:

```bash
nmcli connection show
nmcli device status
ip -4 addr show eth0
```

Confirm that the profile name used in the `nmcli connection modify` commands is the profile associated with `eth0`.

### DHCP is not working

Check the service and logs:

```bash
sudo systemctl status dnsmasq
sudo journalctl -u dnsmasq -b --no-pager -n 100
```

Confirm that the DHCP range and gateway use the same subnet and that no other DHCP server is competing on the Ethernet LAN.

### Babel is not learning routes

Check the service:

```bash
sudo systemctl status babeld
sudo journalctl -u babeld -b --no-pager -n 100
```

Confirm that both interfaces exist and that the mesh has working Layer 2 connectivity. A running Babel process does not prove that routes are being exchanged.

### IPv6 addresses are missing

Inspect the interface and current kernel settings:

```bash
ip -6 addr show dev wlan2

sysctl net.ipv6.conf.all.forwarding
sysctl net.ipv6.conf.wlan2.addr_gen_mode
```

Confirm that the intended interface is up and that the address-generation setting is applied. Automatic IPv6 address generation is separate from Babel route exchange.

## 9. Next Steps

This configuration establishes the basic services needed for a routed mesh node, but it is not yet a complete end-to-end networking setup.

Before connecting multiple nodes, validate:

1. **Unique LAN subnets:** Each node's Ethernet LAN must use a non-overlapping prefix.
2. **Mesh IPv6 addressing:** Each node needs a valid, appropriately scoped IPv6 address.
3. **Route exchange:** Babel must advertise the correct LAN prefixes and learn routes from neighboring nodes.
4. **Forwarding and firewall rules:** Confirm that traffic can pass between `eth0` and the HaLow mesh as intended.
5. **Internet routing, if needed:** Preserve the existing upstream default route and configure forwarding/NAT only if the design requires it.
6. **Persistent configuration:** Reboot and verify that interface addresses, forwarding, DHCP, and Babel all recover correctly.

---

**Maintenance note:** The LAN prefix and interface names in this guide are examples. Update the addressing plan and verify the installed versions of NetworkManager, Babel, and dnsmasq before deploying the configuration to additional nodes.