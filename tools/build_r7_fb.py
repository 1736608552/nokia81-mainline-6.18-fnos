#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build fnos-mainline-6.18.5-r7-fb.img:
  - Run #7 non-EFI 6.18.5 Image.gz-dtb (qcom,pmic-id + fih,hw-id=<1 3 3> + Android 4.9 ramoops)
  - Exact 4.9 boot_img_hdr_v1 metadata (name='', os_ver=0x1e0001ac, ramdisk @ 0x4000000)
  - Built-in initrd with all 8 simpledrm deps + phy-qcom-qmp-usb.ko
  - Loads simpledrm BEFORE printing to tty0, then sets up USB RNDIS+ACM gadget!
"""
import gzip
import hashlib
import os
import struct

BUSYBOX = r"D:\fnos-arm\busybox"
MODS_DIR = r"D:\fnos-arm\r7_mods"
KERNEL = r"D:\fnos-arm\mainline-6.18.5-r7\Image.gz-dtb"
OUT_BOOT = r"D:\fnos-arm\fnos-mainline-6.18.5-r7-fb.img"

MOD_ORDER = [
    "drm_panel_orientation_quirks.ko",
    "backlight.ko",
    "drm.ko",
    "drm_kms_helper.ko",
    "drm_client_lib.ko",
    "drm_shmem_helper.ko",
    "drm_sysfb_helper.ko",
    "simpledrm.ko",
    "phy-qcom-qmp-usb.ko",
]

INIT_SCRIPT = r'''#!/bin/sh
export PATH=/bin:/sbin:/usr/bin:/usr/sbin
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev
mkdir -p /dev/pts /dev/shm /run /tmp /newroot /sys/fs/pstore /sys/kernel/config
mount -t devpts devpts /dev/pts 2>/dev/null || true
mount -t pstore pstore /sys/fs/pstore 2>/dev/null || true
mount -t configfs none /sys/kernel/config 2>/dev/null || true

# Load simpledrm (+ exact deps) and phy-qcom-qmp-usb FIRST so screen lights up!
for m in \
  drm_panel_orientation_quirks.ko \
  backlight.ko \
  drm.ko \
  drm_kms_helper.ko \
  drm_client_lib.ko \
  drm_shmem_helper.ko \
  drm_sysfb_helper.ko \
  simpledrm.ko \
  phy-qcom-qmp-usb.ko; do
  if [ -f "/mods/$m" ]; then
    insmod "/mods/$m" 2>/dev/kmsg || echo "WARN insmod $m rc=$?" > /dev/kmsg
  fi
done

log() {
  echo "[PNX-6.18.5] $*" > /dev/kmsg 2>/dev/null || true
  echo "[PNX-6.18.5] $*" > /dev/tty0 2>/dev/null || true
  echo "[PNX-6.18.5] $*" > /dev/ttyGS0 2>/dev/null || true
}

# Also fill fb0 briefly if present? Just clear & write giant visible text
if [ -d /sys/kernel/config/usb_gadget ]; then
  G=/sys/kernel/config/usb_gadget/g1
  mkdir -p "$G/strings/0x409" "$G/configs/c.1/strings/0x409" "$G/functions/rndis.usb0" "$G/functions/acm.GS0" 2>/dev/null || true
  echo 0x1d6b > "$G/idVendor" 2>/dev/null || true
  echo 0x0104 > "$G/idProduct" 2>/dev/null || true
  echo 0x0200 > "$G/bcdUSB" 2>/dev/null || true
  echo "PNXGAM48A1106661" > "$G/strings/0x409/serialnumber" 2>/dev/null || true
  echo "Nokia-PNX" > "$G/strings/0x409/manufacturer" 2>/dev/null || true
  echo "PNX-Mainline-6.18.5-FB" > "$G/strings/0x409/product" 2>/dev/null || true
  echo "RNDIS+ACM" > "$G/configs/c.1/strings/0x409/configuration" 2>/dev/null || true
  ln -s "$G/functions/rndis.usb0" "$G/configs/c.1/" 2>/dev/null || true
  ln -s "$G/functions/acm.GS0" "$G/configs/c.1/" 2>/dev/null || true
  sleep 1
  UDC=$(ls /sys/class/udc 2>/dev/null | head -n 1 || true)
  if [ -n "$UDC" ]; then
    echo "$UDC" > "$G/UDC" 2>/dev/null || true
  fi
fi

if [ -d /sys/class/net/usb0 ]; then
  ip link set usb0 up 2>/dev/null || true
  ip addr add 172.16.42.1/24 dev usb0 2>/dev/null || true
fi

log "========================================="
log "  NOKIA 8.1 MAINLINE LINUX 6.18.5 ALIVE  "
log "========================================="
log "uname: $(uname -a)"
log "mem: $(head -n 2 /proc/meminfo 2>/dev/null | tr '\n' ' ')"
log "fb/dri: $(ls /dev/fb* /dev/dri/* 2>/dev/null | tr '\n' ' ')"
log "udc: $(ls /sys/class/udc 2>/dev/null | tr '\n' ' ')"
log "mmc: $(ls /dev/mmcblk* 2>/dev/null | tr '\n' ' ')"
blkid 2>&1 | head -n 12 | while read -r l; do log "  blkid: $l"; done

if [ -c /dev/ttyGS0 ]; then
  (while true; do /bin/sh </dev/ttyGS0 >/dev/ttyGS0 2>&1; sleep 1; done) &
fi
exec /bin/sh
'''.replace("\r\n", "\n")


class CpioBuilder:
    def __init__(self):
        self.buf = bytearray()
        self.ino = 1

    def _add(self, name, mode, data=b"", nlink=1, rdevmaj=0, rdevmin=0):
        name_b = name.encode("ascii") + b"\x00"
        hdr = (
            b"070701"
            + b"%08X" % self.ino
            + b"%08X" % mode
            + b"%08X" % 0
            + b"%08X" % 0
            + b"%08X" % nlink
            + b"%08X" % 0
            + b"%08X" % len(data)
            + b"%08X" % 0
            + b"%08X" % 0
            + b"%08X" % rdevmaj
            + b"%08X" % rdevmin
            + b"%08X" % len(name_b)
            + b"%08X" % 0
        )
        self.ino += 1
        self.buf += hdr + name_b
        while len(self.buf) % 4:
            self.buf += b"\x00"
        self.buf += data
        while len(self.buf) % 4:
            self.buf += b"\x00"

    def dir(self, name, mode=0o755):
        self._add(name, 0o040000 | mode, b"", nlink=2)

    def file(self, name, data, mode=0o644):
        self._add(name, 0o100000 | mode, data, nlink=1)

    def symlink(self, name, target):
        self._add(name, 0o120777, target.encode("ascii"), nlink=1)

    def dev_char(self, name, maj, min_, mode=0o600):
        self._add(name, 0o020000 | mode, b"", nlink=1, rdevmaj=maj, rdevmin=min_)

    def finish(self):
        self._add("TRAILER!!!", 0, b"", nlink=1)
        return bytes(self.buf)


def build_initrd():
    cb = CpioBuilder()
    for d in ("bin", "sbin", "etc", "proc", "sys", "dev", "run", "tmp", "newroot", "mods"):
        cb.dir(d)
    cb.dev_char("dev/console", 5, 1, 0o600)
    cb.dev_char("dev/null", 1, 3, 0o666)
    cb.dev_char("dev/kmsg", 1, 11, 0o600)
    cb.dev_char("dev/tty0", 4, 0, 0o600)

    bb = open(BUSYBOX, "rb").read()
    cb.file("bin/busybox", bb, 0o755)
    for cmd in (
        "sh", "ash", "mount", "umount", "mkdir", "mknod", "chmod", "ln", "cat", "echo",
        "sleep", "ls", "cp", "rm", "mv", "switch_root", "blkid", "findfs", "dmesg",
        "insmod", "rmmod", "lsmod", "modprobe", "grep", "sed", "awk", "cut", "tr",
        "head", "tail", "uname", "sync", "reboot", "poweroff", "ip", "ifconfig", "id",
        "wc", "ps", "kill", "df", "du", "pwd", "vi",
    ):
        cb.symlink(f"bin/{cmd}", "busybox")
    cb.symlink("sbin/switch_root", "/bin/busybox")
    cb.symlink("sbin/init", "/init")
    for m in MOD_ORDER:
        p = os.path.join(MODS_DIR, m)
        assert os.path.exists(p), f"Missing {p}"
        cb.file(f"mods/{m}", open(p, "rb").read(), 0o644)
    cb.file("init", INIT_SCRIPT.encode("utf-8"), 0o755)
    return gzip.compress(cb.finish(), 9)


def main():
    kernel = open(KERNEL, "rb").read()
    ramdisk = build_initrd()

    PAGE = 4096
    KERNEL_ADDR = 0x00008000
    RAMDISK_ADDR = 0x04000000
    TAGS_ADDR = 0x00000100
    HEADER_VER = 1
    OS_VERSION = 0x1E0001AC  # exact match to working 4.9 boot_b_live.img
    HEADER_SIZE_V1 = 1648

    cmdline = b"clk_ignore_unused arm64.nompam console=tty0 rootwait rw init=/init loglevel=8 ignore_loglevel panic=10"
    name = b""  # exact match to working 4.9 boot_b_live.img

    h = hashlib.sha1()
    h.update(kernel); h.update(struct.pack("<I", len(kernel)))
    h.update(ramdisk); h.update(struct.pack("<I", len(ramdisk)))
    h.update(b""); h.update(struct.pack("<I", 0))
    id_bytes = h.digest().ljust(32, b"\x00")

    hdr_v0 = struct.pack(
        "<8s10I16s512s32s1024s",
        b"ANDROID!",
        len(kernel), KERNEL_ADDR,
        len(ramdisk), RAMDISK_ADDR,
        0, 0,
        TAGS_ADDR, PAGE,
        HEADER_VER, OS_VERSION,
        name, cmdline, id_bytes, b""
    )
    hdr = hdr_v0 + struct.pack("<IQI", 0, 0, HEADER_SIZE_V1)

    def pad(b):
        rem = len(b) % PAGE
        return b + (b"\x00" * (PAGE - rem) if rem else b"")

    img = pad(hdr) + pad(kernel) + pad(ramdisk)
    assert len(img) <= 67108864
    open(OUT_BOOT, "wb").write(img)
    print(f"OK {OUT_BOOT}: {len(img)} B ({len(img)/1048576:.2f} MiB / 64 MiB)")
    print(f"  kernel={len(kernel)} B @ 0x{KERNEL_ADDR:x}")
    print(f"  ramdisk={len(ramdisk)} B @ 0x{RAMDISK_ADDR:x} (with 9 .ko modules)")
    print(f"  os_ver=0x{OS_VERSION:x} name={name!r}")
    print(f"  sha256={hashlib.sha256(img).hexdigest()}")


if __name__ == "__main__":
    main()
