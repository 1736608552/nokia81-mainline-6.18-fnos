#!/usr/bin/env bash
# Setup Qualcomm WCN3990 Wi-Fi / modem / BT userspace daemons inside fnOS (Debian/ARM64).
# Run as root AFTER booting into Nokia 8.1 fnOS rootfs and copying /lib/firmware/.
set -euo pipefail

echo "[1/6] Checking firmware files..."
for f in \
  /lib/firmware/qcom/sdm710/pnx/modem.mbn \
  /lib/firmware/qcom/sdm710/pnx/mba.mbn \
  /lib/firmware/qcom/sdm710/pnx/wlanmdsp.mbn \
  /lib/firmware/qcom/sdm710/pnx/adsp.mbn \
  /lib/firmware/qcom/sdm710/pnx/cdsp.mbn \
  /lib/firmware/qcom/sdm710/pnx/venus.mbn \
  /lib/firmware/ath10k/WCN3990/hw1.0/board.bin; do
  if [ -s "$f" ]; then
    echo "  OK      $f"
  else
    echo "  MISSING $f"
  fi
done

echo "[2/6] Installing Qualcomm QRTR / RMTFS / Wi-Fi / BT packages..."
if command -v apt-get >/dev/null 2>&1; then
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y \
    qrtr-tools rmtfs pd-mapper tqftpserv \
    wpasupplicant iw iproute2 rfkill bluez || true
else
  echo "WARN: apt-get not found; install qrtr-tools rmtfs pd-mapper tqftpserv wpasupplicant manually."
fi

echo "[3/6] Enabling Qualcomm subsystem services..."
for svc in qrtr-ns rmtfs tqftpserv pd-mapper; do
  if systemctl list-unit-files "${svc}.service" >/dev/null 2>&1; then
    systemctl enable --now "${svc}.service" || echo "WARN: failed to start ${svc}"
  else
    echo "WARN: ${svc}.service not installed"
  fi
done

echo "[4/6] Locking kernel packages so fnOS updates never touch boot/drivers..."
if command -v apt-mark >/dev/null 2>&1; then
  for pkg in $(dpkg-query -W -f='${Package}\n' 'linux-image-*' 'linux-headers-*' 2>/dev/null || true); do
    apt-mark hold "$pkg" 2>/dev/null || true
    echo "  HOLD    $pkg"
  done
fi

echo "[5/6] Installing persistent USB RNDIS+ACM rescue service..."
cat > /usr/local/sbin/pnx-usb-gadget.sh <<'USBEOF'
#!/bin/sh
mount -t configfs none /sys/kernel/config 2>/dev/null || true
[ -d /sys/kernel/config/usb_gadget ] || exit 0
G=/sys/kernel/config/usb_gadget/g1
[ -f "$G/UDC" ] && [ -n "$(cat "$G/UDC" 2>/dev/null)" ] && exit 0
mkdir -p "$G/strings/0x409" "$G/configs/c.1/strings/0x409" "$G/functions/rndis.usb0" "$G/functions/acm.GS0" 2>/dev/null || true
echo 0x1d6b > "$G/idVendor" 2>/dev/null || true
echo 0x0104 > "$G/idProduct" 2>/dev/null || true
echo 0x0200 > "$G/bcdUSB" 2>/dev/null || true
echo "PNXGAM48A1106661" > "$G/strings/0x409/serialnumber" 2>/dev/null || true
echo "Nokia-PNX" > "$G/strings/0x409/manufacturer" 2>/dev/null || true
echo "fnOS-PNX" > "$G/strings/0x409/product" 2>/dev/null || true
echo "RNDIS+ACM" > "$G/configs/c.1/strings/0x409/configuration" 2>/dev/null || true
[ -e "$G/configs/c.1/rndis.usb0" ] || ln -s "$G/functions/rndis.usb0" "$G/configs/c.1/" 2>/dev/null || true
[ -e "$G/configs/c.1/acm.GS0" ] || ln -s "$G/functions/acm.GS0" "$G/configs/c.1/" 2>/dev/null || true
UDC=$(ls /sys/class/udc 2>/dev/null | head -n 1 || true)
[ -n "$UDC" ] && echo "$UDC" > "$G/UDC" 2>/dev/null || true
if [ -d /sys/class/net/usb0 ]; then
  ip link set usb0 up 2>/dev/null || true
  ip addr show usb0 | grep -q 172.16.42.1 || ip addr add 172.16.42.1/24 dev usb0 2>/dev/null || true
fi
USBEOF
chmod 0755 /usr/local/sbin/pnx-usb-gadget.sh
cat > /etc/systemd/system/pnx-usb-gadget.service <<'SVCEOF'
[Unit]
Description=Nokia 8.1 (PNX) USB RNDIS+ACM rescue gadget
After=local-fs.target

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/pnx-usb-gadget.sh
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
SVCEOF
if command -v systemctl >/dev/null 2>&1; then
  systemctl daemon-reload 2>/dev/null || true
  systemctl enable --now pnx-usb-gadget.service 2>/dev/null || true
fi

echo "[6/6] Loading Wi-Fi & remoteproc kernel modules..."
for m in qrtr qrtr_smd qcom_rmtfs_mem qcom_q6v5_mss ath10k_core ath10k_snoc; do
  modprobe "$m" 2>&1 || echo "WARN: modprobe $m failed"
done

echo "=== Interface status ==="
ip link show || true
iw dev || true
