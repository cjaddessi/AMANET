# Raspberry Pi Wi-Fi HaLow Mesh Networking

Configure two or more Raspberry Pi 3 B+ nodes to form a Wi-Fi HaLow mesh using the Heltec HT-HC01P (Morse Micro MM6108), Morse Micro's modified `hostap` tools, and the Morse Micro CLI.

This guide covers building the user-space wireless tools, configuring the S1G mesh, and testing connectivity between nodes.

> **Prerequisites:** Complete the hardware, kernel, driver, firmware, and device-tree setup in the [Raspberry Pi 3 B+ Wi-Fi HaLow Mesh Node README](README.md) first. This guide assumes the HaLow radio is available as `wlan2` and the Morse Micro driver is working.

## Table of Contents

- [Hardware and Network Layout](#hardware-and-network-layout)
- [1. Build Morse Micro hostap](#1-build-morse-micro-hostap)
- [2. Build the Morse Micro CLI](#2-build-the-morse-micro-cli)
- [3. Configure the HaLow Mesh](#3-configure-the-halow-mesh)
- [4. Start the Mesh on Each Node](#4-start-the-mesh-on-each-node)
- [5. Assign IP Addresses and Test Connectivity](#5-assign-ip-addresses-and-test-connectivity)
- [6. Troubleshooting](#6-troubleshooting)
- [Known Limitations and Next Steps](#known-limitations-and-next-steps)

## Hardware and Network Layout

| Component | Configuration |
|---|---|
| Host | Raspberry Pi 3 B+ |
| HaLow radio | Heltec HT-HC01P / MM6108 |
| HaLow interface | `wlan2` |
| Standard Wi-Fi interface | `wlan1` |
| Morse Micro hostap | Branch `1.17.9` |
| Morse Micro CLI | Branch `1.17.9` |
| Mesh security | SAE |
| Country | US |
| Example S1G operating class | `69` |
| Example S1G channel | `46` |

The example configuration uses a shared SSID and password for all mesh nodes. The channel, operating class, bandwidth, and primary-channel index must match the intended radio configuration and regulatory requirements.

### Example topology

<box border radius="lg" padding={3} gap={2} align="center">
  <box background="surface-secondary" radius="md" padding={3} width="100%" align="center" gap={1}>
    **Pi 1 — Mesh Node**

    <text color="secondary" size="sm">wlan2 · HaLow radio</text>

    <text color="secondary" size="sm">192.168.250.1/24 (example)</text>
  </box>
  <icon name="arrow-down-up" size="xl"/>
  <box background="surface" border radius="md" padding={3} width="100%" align="center" gap={1}>
    **Wi-Fi HaLow Mesh**

    <text color="secondary" size="sm">802.11ah · SAE security</text>
  </box>
  <icon name="arrow-down-up" size="xl"/>
  <box background="surface-secondary" radius="md" padding={3} width="100%" align="center" gap={1}>
    **Pi 2 — Mesh Node**

    <text color="secondary" size="sm">wlan2 · HaLow radio</text>

    <text color="secondary" size="sm">192.168.250.2/24 (example)</text>
  </box>
</box>

The IP addresses above are example addresses for the HaLow mesh interface. They are not assigned automatically by the mesh configuration.

## 1. Build Morse Micro hostap

Morse Micro provides a modified `hostap` repository containing the S1G-specific wireless functionality used by this setup.

Clone the recorded release:

```bash
cd ~

git clone --depth 1 \
    --recurse-submodules \
    --shallow-submodules \
    --branch 1.17.9 \
    https://github.com/MorseMicro/hostap.git

cd ~/hostap
```

### Prepare the configuration files

Create the default configurations for `wpa_supplicant` and `hostapd`:

```bash
cp wpa_supplicant/defconfig wpa_supplicant/.config
cp hostapd/defconfig hostapd/.config
```

### Enable mesh support

Edit the `wpa_supplicant` configuration:

```bash
nano wpa_supplicant/.config
```

Find the mesh configuration option and ensure mesh support is enabled:

```ini
CONFIG_MESH=y
```

If the option is present but commented out, remove the comment. If it is missing, add it.

Check the rest of the configuration for the security features required by the intended mesh:

```ini
CONFIG_SAE=y
```

Enable these options if they are not already enabled and supported by the selected source release.

> **Important:** These options are configuration requirements to verify, not a claim that every option is present or sufficient in every Morse Micro release. The final build must support the mesh mode and security configuration used by your radio.

Save and exit.

### Build and install `wpa_supplicant`

Install pre-requisites
```bash
sudo apt install -y libnl-3-dev libnl-genl-3-dev libnl-route-3-dev libusb-dev libusb-1.0-0-dev
sudo apt install -y libssl-dev
sudo apt install libnl-3-dev libnl-genl-3-dev libusb-1.0-0-dev pkg-config
```

Build the modified wireless supplicant:
```bash
cd ~/hostap

CFLAGS="-Wno-error=sign-compare -Wno-error=deprecated-declarations" \
    make -C wpa_supplicant/
```

Install it:

```bash
sudo env CFLAGS="-Wno-error=sign-compare -Wno-error=deprecated-declarations" \
    make install -C wpa_supplicant/
```

### Build and install `hostapd`

Build `hostapd`:

```bash
CFLAGS="-Wno-error=sign-compare" \
    make -C hostapd/
```

Install it:

```bash
sudo env CFLAGS="-Wno-error=sign-compare" \
    make install -C hostapd/
```

`hostapd` is included because it is part of the recorded toolchain. A mesh node operating as a `wpa_supplicant` mesh point does not necessarily need to run `hostapd` at the same time.

## 2. Build the Morse Micro CLI

The Morse Micro CLI provides additional commands for interacting with the radio driver.

Clone the matching release:

```bash
cd ~

git clone --depth 1 \
    --recurse-submodules \
    --shallow-submodules \
    --branch 1.17.9 \
    https://github.com/MorseMicro/morse_cli.git

cd ~/morse_cli
```

Build with the `nl80211` transport enabled:

```bash
make CONFIG_MORSE_TRANS_NL80211=1
```

Install the CLI:

```bash
sudo make install_cli
```

Verify that the installed command is available:

```bash
command -v morse_cli
```

If the command is not found, inspect the installation output and the repository's installation instructions to determine where the binary was installed.

### Perform a full power reset

After installing the modified wireless tools and CLI, shut down or reboot the Raspberry Pi. For the initial setup, the original working procedure used a physical power reset: disconnect power completely, wait briefly, then reconnect it.

Repeat the build and installation steps on every node that will use the same configuration.

## 3. Configure the HaLow Mesh

The mesh configuration belongs to the **HaLow interface, `wlan2`**, rather than the standard 2.4 GHz Wi-Fi interface.

The example below uses the configuration path from the original working notes:

```text
/home/nodeuser/morse_mesh_config/wpa_supplicant_s1g.conf
```

Create the directory if it does not already exist:

```bash
mkdir -p /home/nodeuser/morse_mesh_config
```

Make sure the path matches the actual Linux username on your Pi.

### Create the mesh configuration

Open the configuration file:

```bash
nano /home/nodeuser/morse_mesh_config/wpa_supplicant_s1g.conf
```

Add the following network configuration, replacing the example SSID and password with your own values:

```ini
network={
    ssid="YOUR_SSID"
    sae_password="YOUR_PASSWORD"
    key_mgmt=SAE
    mode=5

    channel=46
    op_class=69
    country="US"

    s1g_prim_chwidth=0
    s1g_prim_1mhz_chan_index=0

    dtim_period=1
    mesh_rssi_threshold=-85

    dot11MeshHWMPRootMode=0
    dot11MeshGateAnnouncements=1

    mbca_config=1
    mbca_min_beacon_gap_ms=25
    mbca_tbtt_adj_interval_sec=60

    dot11MeshBeaconTimingReportInterval=10
    mbss_start_scan_duration_ms=2048

    mesh_beaconless_mode=0
    mesh_dynamic_peering=0

    pairwise=CCMP
    ieee80211w=2
    beacon_int=1000
}
```

### Configuration reference

| Parameter | Purpose |
|---|---|
| `ssid` | Shared mesh network name |
| `sae_password` | Shared password for SAE authentication |
| `key_mgmt=SAE` | Uses SAE authentication |
| `mode=5` | Requests mesh-point operation in the `wpa_supplicant` network configuration |
| `channel` | Configured S1G channel |
| `op_class` | Operating class for the S1G channel plan |
| `country` | Regulatory country code |
| `s1g_prim_chwidth` | S1G primary-channel bandwidth setting |
| `s1g_prim_1mhz_chan_index` | Primary 1 MHz channel index |
| `mesh_rssi_threshold` | RSSI threshold used for mesh peer selection |
| `pairwise=CCMP` | Pairwise encryption cipher |
| `ieee80211w=2` | Requires protected management frames |
| `beacon_int` | Configured beacon interval |

The remaining parameters control mesh behavior, beacon timing, and channel-access functionality specific to the modified wireless implementation.

**Do not change the radio channel parameters independently on individual nodes.** Verify that the selected channel and operating class are supported by the hardware, driver, and applicable regulations.

### Protect the configuration

The file contains a shared wireless password. Restrict access:

```bash
chmod 600 /home/nodeuser/morse_mesh_config/wpa_supplicant_s1g.conf
```

If you use a different username, substitute the correct home directory throughout this guide.

> **Repeatability warning:** The original notes used `cat >>` to append the network block. Re-running that command repeatedly can create duplicate network blocks. Editing the file directly avoids accidentally appending duplicates.

## 4. Start the Mesh on Each Node Using Systemd

Once the configuration is ready, run the modified S1G supplicant on each Pi.

First verify that the HaLow interface exists:

```bash
sudo nano /etc/systemd/system/wpa_supplicant-s1g.service
```

Start the supplicant in debug mode:

```bash
[Unit]
Description=Morse Micro 802.11ah S1G Mesh
After=network-pre.target
Wants=network-pre.target
Before=babeld.service

[Service]
Type=simple

ExecStartPre=/bin/sleep 15
ExecStart=/usr/local/sbin/wpa_supplicant_s1g -D nl80211 -i wlan2 -c /home/nodeuser/morse_mesh_config/wpa_supplicant_s1g.conf
ExecStartPre=/sbin/sysctl -w net.ipv6.conf.wlan2.addr_gen_mode=0

Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
```

Reload systemctl
```bash
sudo systemctl daemon-reload
sudo systemctl enable wpa_supplicant-s1g.service
sudo systemctl start wpa_supplicant-s1g.service
sudo raspi-config # common issue with no country code selected got to: Localisation Options -> WLAN Country -> pick countr -> finish
```

## 5. Test Connectivity
Login into another pi configured to be on the same mesh test ping each other.

### Pi 1 — first mesh node

```bash
ping -6 -I wlan2 <IPV6 of other device>
```

You may now proceed to installing the next part of this project babel routing and 