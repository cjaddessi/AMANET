
import configparser
import socket
import struct


config = configparser.ConfigParser(
    inline_comment_prefixes=("#", ";")
)
config.read("/etc/AMANET/scripts/simple_atak_relay.ini")

# mesh_if = config["network"]["mesh_interface"]
lan_if = config["network"]["lan_interface"]
# lan_subnet_base = config["network"]["lan_subnet_base"]

destinations = [
    ip.strip()
    for ip in config["destinations"]["ips"].splitlines()
    if ip.strip()
]

endpoints = []
for entry in config["atak_endpoints"]["groups"].splitlines():
    entry = entry.strip()
    if entry:
        group, port = entry.rsplit(":", 1)
        endpoints.append((group, int(port)))


# Get LAN_IP from the configured LAN interface
import subprocess

LAN_IP = subprocess.check_output(
    ["ip", "-4", "-o", "addr", "show", "dev", lan_if],
    text=True
).split()[3].split("/")[0]


sockets = []
send = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

for group, port in endpoints:

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(('', port))

    mreq = struct.pack(
        "4s4s",
        socket.inet_aton(group),
        socket.inet_aton(LAN_IP)
    )

    sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)

    sockets.append((sock, port))

    print(f"Listening {group}:{port}")

print("Forwarding ATAK traffic to", destinations)

while True:

    for sock, port in sockets:

        sock.settimeout(0.1)

        try:
            data, addr = sock.recvfrom(4096)

            for DEST in destinations:
                print(f"Packet {addr} → {DEST}:{port}")
                send.sendto(data, (DEST, port))

        except socket.timeout:
            pass
