#!/usr/bin/env bash
# PrintLab Proxmox VE One-Click LXC Installer
# Ausfuehren auf der Proxmox-VE-Node-Shell (Root):
#   bash -c "$(curl -fsSL https://raw.githubusercontent.com/<owner>/<repo>/main/deploy/proxmox/install-printlab-lxc.sh)"
set -euo pipefail

CTID="${CTID:-$(pvesh get /cluster/nextid)}"
CT_HOSTNAME="${CT_HOSTNAME:-printlab}"
DISK_SIZE="${DISK_SIZE:-16G}"
CORES="${CORES:-4}"
MEMORY_MB="${MEMORY_MB:-4096}"
BRIDGE="${BRIDGE:-vmbr0}"
STORAGE="${STORAGE:-local-lvm}"
TEMPLATE_STORAGE="${TEMPLATE_STORAGE:-local}"
IMAGE_TAG="${IMAGE_TAG:-latest}"

echo "=== PrintLab Proxmox LXC Installer (CTID=${CTID}, Host=${CT_HOSTNAME}) ==="

pveam update
DEBIAN_TEMPLATE="$(pveam available --section system | awk '/debian-12-standard/ {print $2}' | sort -V | tail -n 1)"
if [[ -z "${DEBIAN_TEMPLATE}" ]]; then
  echo "Kein Debian-12-LXC-Template gefunden." >&2
  exit 1
fi

pveam download "${TEMPLATE_STORAGE}" "${DEBIAN_TEMPLATE}"

pct create "${CTID}" "${TEMPLATE_STORAGE}:vztmpl/${DEBIAN_TEMPLATE}" \
  --hostname "${CT_HOSTNAME}" \
  --cores "${CORES}" \
  --memory "${MEMORY_MB}" \
  --swap 512 \
  --rootfs "${STORAGE}:${DISK_SIZE}" \
  --net0 "name=eth0,bridge=${BRIDGE},ip=dhcp" \
  --features "nesting=1,keyctl=1" \
  --unprivileged 1 \
  --onboot 1 \
  --start 1

echo "Warte auf LXC-Netzwerk..."
sleep 6

pct exec "${CTID}" -- bash -euo pipefail -c "
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y ca-certificates curl gnupg docker.io docker-compose-v2
  systemctl enable --now docker
  mkdir -p /opt/printlab/data /opt/printlab/logs
  cat <<'EOF' > /opt/printlab/docker-compose.yml
services:
  printlab:
    image: ghcr.io/printlab/printlab:${IMAGE_TAG}
    container_name: printlab
    restart: unless-stopped
    network_mode: host
    volumes:
      - /opt/printlab/data:/app/data
      - /opt/printlab/logs:/app/logs
    environment:
      - TZ=\${TZ:-Europe/Berlin}
      - PORT=8000
      - PRINTLAB_REQUIRE_AUTH=1
EOF
  docker compose -f /opt/printlab/docker-compose.yml up -d
"

IP_ADDR="$(pct exec "${CTID}" -- hostname -I | awk '{print $1}')"
echo "PrintLab LXC (${CTID}) bereit unter: http://${IP_ADDR}:8000"
