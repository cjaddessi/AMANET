# Raspberry Pi 3 B+ Wi-Fi HaLow Mesh Node

Build and configure a Raspberry Pi 3 B+ as a Wi-Fi HaLow node using the **Heltec HT-HC01P (MM6108)** SPI radio and Morse Micro's Linux driver.

This guide documents the kernel, driver, firmware, and device-tree configuration required to bring up the radio on Raspberry Pi OS 64-bit.

> **Important:** This is a hardware bring-up guide, not a complete mesh-network configuration. A working radio interface does not automatically mean the node is joined to a mesh or can route traffic.

## Table of Contents

- [Hardware and Software](#hardware-and-software)
- [1. Prepare Raspberry Pi OS](#1-prepare-raspberry-pi-os)
- [2. Build the Morse Micro Kernel](#2-build-the-morse-micro-kernel)
- [3. Install the Kernel](#3-install-the-kernel)
- [4. Install Morse Micro Firmware](#4-install-morse-micro-firmware)
- [5. Build and Install the Driver](#5-build-and-install-the-driver)
- [6. Configure SPI and the Device Tree](#6-configure-spi-and-the-device-tree)
- [7. Configure the Board Configuration File](#7-configure-the-board-configuration-file)
- [8. Reboot and Verify](#8-reboot-and-verify)
- [9. Troubleshooting](#9-troubleshooting)
- [Known Compatibility Considerations](#known-compatibility-considerations)

## Hardware and Software

| Component           | Configuration           |
| ------------------- | ----------------------- |
| Host                | Raspberry Pi 3 B+       |
| Operating system    | Raspberry Pi OS 64-bit  |
| Radio               | Heltec HT-HC01P         |
| Radio chipset       | Morse Micro MM6108      |
| Radio interface     | SPI                     |
| Kernel source       | `MorseMicro/rpi-linux`  |
| Kernel branch       | `mm/rpi-6.12.21/1.17.x` |
| Driver release      | `1.17.9`                |
| Firmware branch     | `1.17`                  |
| Device-tree overlay | `morse-mm610x-spi.dtbo` |

```
PINOUT
#+----------------+--------------------+----------------------------+------------------------------+
#| MM6108         | Role               | RPi Signal / GPIO          | Notes                        |
#+----------------+--------------------+----------------------------+------------------------------+
#| 3V3            | Power              | 3.3 (Pin 1 or 17)          | Module VDD 3.3 V             |
#| GND            | Ground             | Any GND (6/9/14/20/25/30…) | Common ground                |
#| INT            | Host IRQ           | GPIO 25  (Pin 22)          | Module -> host interrupt     |
#| RESET          | Reset              | GPIO 5   (Pin 29)          | Active LOW  --> resets module|
#| BUSY           |  Wake sequence     | GPIO 7   (Pin 26)          | \                            |
#| WAKE           | WL_REG_ON / EN     | GPIO 3   (Pin 5)           | Active HIGH --> wakes module |
#| CLK            | SPI0 SCLK          | GPIO 11  (Pin 23)          | SPI clock                    |
#| MISO           | SPI0 MISO          | GPIO 9   (Pin 21)          | SPI data line                |
#| MOSI           | SPI0 MOSI          | GPIO 10  (Pin 19)          | SPI command line             |
#| CS             | SPI0 CEO0          | GPIO 8   (Pin 24)          |                              |
#+----------------+--------------------+----------------------------+------------------------------+
```

The versions above reflect the working configuration recorded in my notes. Preserve these versions when reproducing the build. Do not assume that substituting the newest kernel, driver, or firmware will work.

## 1. Prepare Raspberry Pi OS

Use Raspberry Pi Imager to install a **64-bit Raspberry Pi OS image** compatible with the Pi 3 series.

Boot the Pi, connect it to the internet, and update the package lists:

```bash
sudo apt update
sudo apt upgrade -y
```

Install the build dependencies:

```bash
sudo apt install -y \
    git bc bison flex libssl-dev make \
    libc6-dev libncurses5-dev device-tree-compiler
```

Reboot if the operating system or kernel was updated:

```bash
sudo reboot
```

Reconnect over SSH or open a terminal.

## 2. Build the Morse Micro Kernel

Morse Micro maintains a Raspberry Pi kernel tree containing patches required by its driver. Use the specific branch below rather than cloning an unspecified default branch.

Clone the kernel source:

```bash
cd ~

git clone --depth 1 \
    --recurse-submodules \
    --shallow-submodules \
    --branch mm/rpi-6.12.21/1.17.x \
    https://github.com/MorseMicro/rpi-linux.git

cd ~/rpi-linux
```

### Configure the kernel

For a 64-bit Raspberry Pi 3 B+, use:

```bash
make bcm2711_defconfig
```

This configuration is appropriate for the 64-bit kernel used by the Pi 3 B+. The `bcm2711_defconfig` name is not exclusive to the Pi 4; Raspberry Pi uses it for the 64-bit `kernel8` configuration across several models.

### Compile the kernel

```bash
make -j1 Image.gz modules dtbs
```

**Build-time warning:** Kernel compilation on a Pi 3 B+ can take many hours. The `-j1` option limits compilation to one job to reduce memory pressure, but it also makes the build slower.

If you have sufficient memory and the build remains stable, you can consider increasing the job count. Do not assume `-j$(nproc)` is the best option for a memory-constrained Pi.

Before proceeding, verify that the build produced the expected artifacts:

```bash
ls -lh arch/arm64/boot/Image.gz
ls -lh arch/arm64/boot/dts/broadcom/*.dtb
ls -lh Module.symvers
```

The `Module.symvers` file is important when building external kernel modules against this kernel.

## 3. Install the Kernel

Install the kernel modules:

```bash
cd ~/rpi-linux
sudo make modules_install
```

Copy the kernel image and device trees into the Raspberry Pi OS boot partition:

```bash
sudo cp arch/arm64/boot/Image.gz \
    /boot/firmware/kernel8.img

sudo cp arch/arm64/boot/dts/broadcom/*.dtb \
    /boot/firmware/

sudo cp arch/arm64/boot/dts/overlays/*.dtb* \
    /boot/firmware/overlays/

sudo cp arch/arm64/boot/dts/overlays/README \
    /boot/firmware/overlays/
```

> **Caution:** These commands replace the active `kernel8.img` and copy the built device trees over existing files. Back up your boot partition first if you need to preserve the original installation.

Check the configured kernel release:

```bash
make kernelrelease
```

Keep this value for comparison with `uname -r` after rebooting.

Reboot:

```bash
sudo reboot
```

After reconnecting, verify the running kernel:

```bash
uname -a
uname -r
```

**Do not proceed with the driver build unless the Pi is running the kernel you just built.** The external driver must be built against the matching kernel source and configuration.

## 4. Install Morse Micro Firmware

Clone the firmware repository using the recorded release branch:

```bash
cd ~

git clone --depth 1 \
    --recurse-submodules \
    --shallow-submodules \
    --branch 1.17 \
    https://github.com/MorseMicro/morse-firmware.git

cd ~/morse-firmware
```

Install the firmware and board configuration files provided by this release:

```bash
sudo make install
```

Confirm that the firmware directory exists:

```bash
ls -lah /lib/firmware/morse/
```

The MM6108 firmware and the correct board configuration file (BCF) are separate requirements. Installing the firmware repository does not, by itself, prove that the driver will select the BCF required by the HT-HC01P.

See [Configure the Board Configuration File](#7-configure-the-board-configuration-file) before loading the driver.

## 5. Build and Install the Driver

Clone the recorded Morse Micro driver release:

```bash
cd ~

git clone --depth 1 \
    --recurse-submodules \
    --shallow-submodules \
    --branch 1.17.9 \
    https://github.com/MorseMicro/morse_driver.git

cd ~/morse_driver
```

Build the driver against the kernel source used in the previous steps:

```bash
make \
    KERNEL_SRC=/home/nodeuser/rpi-linux \
    CONFIG_WLAN_VENDOR_MORSE=m \
    CONFIG_MORSE_SPI=y \
    CONFIG_MORSE_USER_ACCESS=y \
    CONFIG_MORSE_VENDOR_COMMAND=y \
    CONFIG_MORSE_COUNTRY=US
```

**Path note:** The command above assumes the Linux username is `nodeuser`. If your username differs, replace `/home/nodeuser/rpi-linux` with the actual path to your kernel source directory. You can check it with:

```bash
echo "$HOME"
```

### Install both kernel modules

The driver produces two important modules:

- `morse.ko` — core radio driver.
- `dot11ah.ko` — 802.11ah compatibility/shim module.

Install both modules using the driver's installation target:

```bash
sudo make KERNEL_SRC=/home/nodeuser/rpi-linux modules_install
sudo depmod -a
```

If your specific driver checkout does not support `modules_install`, use the manual installation procedure in the troubleshooting section below.

Check that both modules are installed for the currently running kernel:

```bash
find /lib/modules/$(uname -r) \
    \( -name 'morse.ko*' -o -name 'dot11ah.ko*' \)
```

Do not mix modules copied from different driver releases. Both modules must come from the same compatible build.

## 6. Configure SPI and the Device Tree

The HT-HC01P connects through SPI. Linux must enable SPI and load the correct device-tree overlay so the kernel knows how to communicate with the radio.

### Enable SPI

Open the boot configuration:

```bash
sudo nano /boot/firmware/config.txt
```

Ensure the following setting is present and uncommented:

```ini
dtparam=spi=on
```

### Build the custom overlay

Clone the AMANET repository, which contains the custom overlay source used for this hardware:

```bash
cd ~

git clone https://github.com/cjaddessi/AMANET.git

cd ~/AMANET/DogTracker/Hardware/RaspberryPi3B/WiFiHalow/HT-HC01P/DeviceTreeOverlayBuild
```

Compile the device-tree overlay:

```bash
dtc -@ \
    -I dts \
    -O dtb \
    -o morse-mm610x-spi.dtbo \
    morse-spi.dts
```

Install the overlay:

```bash
sudo cp morse-mm610x-spi.dtbo \
    /boot/firmware/overlays/
```

### Enable the overlay

Open the boot configuration again:

```bash
sudo nano /boot/firmware/config.txt
```

Add the following line:

```ini
dtoverlay=morse-mm610x-spi
```

Make sure the overlay name matches the installed filename, excluding the `.dtbo` extension.

Check the configuration:

```bash
grep -E '^[[:space:]]*(dtparam=spi=on|dtoverlay=morse-mm610x-spi)' \
    /boot/firmware/config.txt

ls -l /boot/firmware/overlays/morse-mm610x-spi.dtbo
```

**Important:** The overlay source and SPI pin assignments must match the actual HT-HC01P hardware revision and wiring. A file existing in `/boot/firmware/overlays/` does not guarantee that the overlay loads successfully.

## 7. Configure the Board Configuration File

The original working notes used Heltec's `bcf_HC0P.bin` file and configured the driver to select it at startup.

The recorded download command was:

```bash
wget https://resource.heltec.cn/download/HT-HC01P/BCF/driver_1_15_3/bcf_HC0P.bin
```

Install the file:

```bash
sudo install -D -m 644 bcf_HC0P.bin \
    /lib/firmware/morse/bcf_HC0P.bin
```

Configure the driver to request that BCF:

```bash
sudo nano /etc/modprobe.d/morse.conf
```

Add:

```ini
options morse bcf=bcf_HC0P.bin
```

Save the file.

> **Version warning:** The URL above points to a BCF from release 1.15.3, while the driver and firmware selected in this guide are from the 1.17 series. The original notes do not establish that this older BCF is compatible with the newer driver and firmware. Treat this as a historical configuration that requires validation, not a confirmed version-matched installation.

Before loading the driver, confirm which BCF the module requests and whether the file is present:

```bash
modinfo morse | grep -i firmware

grep -R 'bcf=' /etc/modprobe.d/
ls -l /lib/firmware/morse/bcf_HC0P.bin
```

If the driver requests a different filename, or if the newer firmware release contains a verified HT-HC01P-compatible BCF, resolve that mismatch before continuing.

## 8. Reboot and Verify

Perform a full reboot after installing the kernel, driver, firmware, and device-tree overlay:

```bash
Unplug Power from pi then re-power for correct boot sequence of spi interface
```

For the initial hardware bring-up, physically disconnecting power and reconnecting it is also an option if the radio does not initialize after a normal reboot.

### Verify new Interface

```bash
ip a
```

### Check the driver modules

```bash
lsmod | grep -E 'morse|dot11ah'
```

If they did not load automatically, inspect the logs before attempting to load them manually:

```bash
sudo modprobe morse
```

Then inspect the kernel log:

```bash
sudo dmesg | tail -n 100
```

Look for driver registration, firmware loading, BCF loading, and SPI initialization messages.

A successful driver initialization should register the radio as a network interface. The exact interface name depends on the rest of the system's wireless configuration.

### Success criteria

Before proceeding to mesh configuration, confirm all of the following:

- [ ] The Pi is running the intended 64-bit Morse Micro kernel.
- [ ] Both `morse` and `dot11ah` modules are from the same compatible driver build.
- [ ] The SPI overlay is enabled and applied successfully.
- [ ] The MM6108 firmware and the correct HT-HC01P BCF load without errors.
- [ ] The radio registers a network interface.
- [ ] The kernel log contains no unresolved initialization or firmware errors.

At this stage, the hardware should be ready for wireless configuration. Joining an 802.11s mesh, configuring the S1G supplicant, assigning IPv6 addresses, and enabling routing are separate tasks.

## 9. Troubleshooting

### Driver modules are missing

Search the source tree for compiled modules:

```bash
cd ~/morse_driver
find . -name '*.ko'
```

Inspect the installed modules:

```bash
find /lib/modules/$(uname -r) \
    \( -name 'morse.ko*' -o -name 'dot11ah.ko*' \)
```

If the modules are missing, rebuild them against the running kernel's matching source and configuration, then install them.

### Module installation does not work

As a fallback, manually copy the compiled modules:

```bash
cd ~/morse_driver

sudo mkdir -p /lib/modules/$(uname -r)/extra

sudo cp morse.ko \
    /lib/modules/$(uname -r)/extra/

sudo cp dot11ah/dot11ah.ko \
    /lib/modules/$(uname -r)/extra/

sudo depmod -a
```

Then try:

```bash
sudo modprobe morse
```

Use this fallback only if the module files were built against the currently running kernel. The standard `modules_install` target is preferable because it installs modules into the expected module hierarchy.

### Check module compatibility

```bash
uname -r
modinfo morse
modinfo dot11ah
```

Inspect the kernel build artifacts:

```bash
ls -l ~/rpi-linux/Module.symvers
ls -l ~/rpi-linux/.config
```

The running kernel, kernel build directory, and external modules must agree. A module can exist on disk and still fail to load because of a kernel release mismatch, incompatible symbol versions, or missing dependencies.

### Compare driver versions in the kernel log

```bash
sudo dmesg | grep -iE 'morse|dot11ah|firmware|bcf|spi'
```

The original troubleshooting notes recorded two different driver registration strings:

```text
0-rel_mm8108_2_0_0_2026_Apr_21
0-rel_1_17_9_2026_Apr_20
```

These indicate different driver builds. They are not interchangeable merely because both register a Morse Micro device.

If two systems behave differently, compare the complete driver logs and both module files. Do not replace only `dot11ah.ko` with a copy from another system: the core and shim modules should be rebuilt and installed together.

### Check firmware and BCF files

```bash
find /lib/firmware -type f \
    \( -iname '*morse*' -o -iname '*mm6108*' -o -iname '*mm8108*' -o -iname 'bcf*' \)
```

Inspect the module's firmware requirements:

```bash
modinfo morse | grep -i firmware
```

If the log reports that firmware or a BCF cannot be found, compare the requested filename against the files actually installed in `/lib/firmware/morse/`.

### Check device-tree overlay configuration

```bash
grep -nE 'spi=on|dtoverlay=.*morse' \
    /boot/firmware/config.txt

ls -l /boot/firmware/overlays/morse-mm610x-spi.dtbo

sudo dtoverlay -l
```

If the overlay is not applied, verify the filename, syntax, overlay source, and boot logs. Editing `config.txt` without rebooting does not apply the changes to the active device tree.

### Inspect the latest kernel messages

```bash
sudo dmesg | tail -n 100
```

For a more focused view:

```bash
sudo dmesg | grep -iE \
    'morse|dot11ah|spi|firmware|bcf|unknown symbol|version magic'
```

Useful error categories include:

- `Unknown symbol`: often indicates an incompatible module build or missing dependency.
- `Invalid module format` or `version magic`: investigate kernel/module version compatibility.
- Firmware or BCF load errors: verify filenames, paths, and release compatibility.
- No device or SPI initialization messages: investigate the device-tree overlay, SPI configuration, wiring, and hardware power.

## Known Compatibility Considerations

1. **Pin versions and branches.** Kernel, driver, firmware, and BCF changes should be deliberate.
2. **Build modules against the running kernel.** Never assume the stock Raspberry Pi kernel and a custom Morse Micro kernel are interchangeable.
3. **Install both driver modules together.** A mismatched `morse.ko` and `dot11ah.ko` can cause failures even if the files are present.
4. **Validate the Heltec BCF.** The original BCF download is from release 1.15.3 and has not been confirmed compatible with the 1.17.9 driver.
5. **Do not confuse radio initialization with mesh connectivity.** Driver registration and interface creation are prerequisites, not proof of a functioning mesh.
6. **Keep a known-good boot path.** Back up the original kernel and boot configuration before replacing the active kernel.

## References

- [Morse Micro Raspberry Pi Linux kernel](https://github.com/MorseMicro/rpi-linux)
- [Morse Micro Linux driver](https://github.com/MorseMicro/morse_driver)
- [Morse Micro firmware](https://github.com/MorseMicro/morse-firmware)
- [AMANET hardware and device-tree overlay sources](https://github.com/cjaddessi/AMANET)
- [Raspberry Pi kernel build documentation](https://www.raspberrypi.com/documentation/computers/linux_kernel.html)

---

**Maintenance note:** This guide reflects a recorded Raspberry Pi 3 B+ / HT-HC01P build configuration. Revalidate the exact branch contents, driver version, BCF compatibility, and boot configuration before using it as a clean-room installation procedure on additional nodes.
