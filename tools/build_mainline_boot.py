#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pack Run #5 mainline Linux 6.18.5 Image.gz-dtb into a safe verification boot.img.

Usage:
  python build_mainline_boot.py <path-to-Image.gz-dtb> [out-boot.img]
"""
import gzip
import hashlib
import os
import struct
import sys

BUSYBOX = r"D:\fnos-arm\busybox"
DEFAULT_OUT = r"D:\fnos-arm\fnos-mainline-6.18.5-probe.img"

INIT_SCRIPT = r'''#!/bin/sh
export PATH=/bin:/sbin:/usr/bin:/usr/sbin
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev
mkdir -p /dev/pts /dev/shm /run /tmp /newroot /sys/fs/pstore /sys/kernel/config
mount -t devpts devpts /dev/pts 2>/dev/null || true
mount -t pstore pstore /sys/fs/pstore 2>/dev/null || true
mount -t configfs none /sys/kernel/config 2>/dev/null || true

log() {
  echo "[pnx-6.18] $*" > /dev/kmsg 2>/dev/null || true
  echo "[pnx-6.18] $*" > /dev/tty0 2>/dev/null || true
  echo "[pnx-6.18] $*" > /dev/ttyGS0 2>/dev/null || true
}

# Bring up USB Gadget (RNDIS 172.16.42.1 + ACM /dev/ttyGS0) immediately (built-in drivers!)
if [ -d /sys/kernel/config/usb_gadget ]; then
  G=/sys/kernel/config/usb_gadget/g1
  mkdir -p "$G/strings/0x409" "$G/configs/c.1/strings/0x409" "$G/functions/rndis.usb0" "$G/functions/acm.GS0" 2>/dev/null || true
  echo 0x1d6b > "$G/idVendor" 2>/dev/null || true
  echo 0x0104 > "$G/idProduct" 2>/dev/null || true
  echo 0x0200 > "$G/bcdUSB" 2>/dev/null || true
  echo "PNXGAM48A1106661" > "$G/strings/0x409/serialnumber" 2>/dev/null || true
  echo "Nokia-PNX" > "$G/strings/0x409/manufacturer" 2>/dev/null || true
  echo "PNX-Mainline-6.18.5-Probe" > "$G/strings/0x409/product" 2>/dev/null || true
  echo "RNDIS+ACM" > "$G/configs/c.1/strings/0x409/configuration" 2>/dev/null || true
  ln -s "$G/functions/rndis.usb0" "$G/configs/c.1/" 2>/dev/null || true
  ln -s "$G/functions/acm.GS0" "$G/configs/c.1/" 2>/dev/null || true
  sleep 1
  UDC=$(ls /sys/class/udc 2>/dev/null | head -n 1 || true)
  if [ -n "$UDC" ]; then
    echo "$UDC" > "$G/UDC" 2>/dev/null || true
    log "USB gadget bound to UDC=$UDC"
  else
    log "WARN: no UDC found in /sys/class/udc"
  fi
fi

if [ -d /sys/class/net/usb0 ]; then
  ip link set usb0 up 2>/dev/null || true
  ip addr add 172.16.42.1/24 dev usb0 2>/dev/null || true
  log "USB RNDIS up: 172.16.42.1/24"
fi

log "=== Nokia 8.1 (PNX) Mainline Linux 6.18.5 PROBE ALIVE ==="
log "uname: $(uname -a)"
log "mem: $(head -n 2 /proc/meminfo 2>/dev/null | tr '\n' ' ')"
log "cmdline: $(cat /proc/cmdline 2>/dev/null)"
log "udc: $(ls /sys/class/udc 2>/dev/null | tr '\n' ' ')"
log "fb: $(ls /dev/fb* /dev/dri/* 2>/dev/null | tr '\n' ' ')"
log "mmc/sd: $(ls /dev/mmcblk* 2>/dev/null | tr '\n' ' ')"
blkid 2>&1 | head -n 15 | while read -r l; do log "  blkid: $l"; done

cat > /bin/boot-fnos.sh <<'EOF'
#!/bin/sh
DEV="${1:-}"
if [ -z "$DEV" ]; then
  for lbl in fnos-root rootfs; do
    DEV=$(blkid -L "$lbl" 2>/dev/null || true)
    [ -n "$DEV" ] && break
  done
fi
[ -z "$DEV" ] && DEV="/dev/mmcblk0p89"
echo "Mounting $DEV -> /newroot"
mount -o rw,noatime "$DEV" /newroot || exit 1
mount --move /proc /newroot/proc
mount --move /sys /newroot/sys
mount --move /dev /newroot/dev
exec switch_root /newroot /sbin/init
EOF
chmod 0755 /bin/boot-fnos.sh

log "=== PROBE SHELL READY (tty0 + /dev/ttyGS0 + usb0 172.16.42.1) ==="
log "Run /bin/boot-fnos.sh to switch_root into fnOS rootfs."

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
    for d in ("bin", "sbin", "etc", "proc", "sys", "dev", "run", "tmp", "newroot"):
        cb.dir(d)
    cb.dev_char("dev/console", 5, 1, 0o600)
    cb.dev_char("dev/null", 1, 3, 0o666)
    cb.dev_char("dev/kmsg", 1, 11, 0o600)
    cb.dev_char("dev/tty0", 4, 0, 0o600)

    bb = open(BUSYBOX, "rb").read()
    assert bb[:4] == b"\x7fELF" and bb[4] == 2 and bb[18:20] == b"\xb7\x00", "busybox must be ARM64 ELF64"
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
    cb.file("init", INIT_SCRIPT.encode("utf-8"), 0o755)
    return gzip.compress(cb.finish(), 9)


def main():
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python build_mainline_boot.py <Image.gz-dtb> [out-boot.img]")
    kpath = sys.argv[1]
    outpath = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_OUT

    kernel = open(kpath, "rb").read()
    ramdisk = build_initrd()

    PAGE = 4096
    KERNEL_ADDR = 0x00008000
    RAMDISK_ADDR = 0x04000000  # 64 MiB: safe margin above any uncompressed 6.18 Image
    TAGS_ADDR = 0x00000100
    HEADER_VER = 1
    OS_VERSION = 0x1E0001A9
    HEADER_SIZE_V1 = 1648

    cmdline = b"clk_ignore_unused arm64.nompam console=tty0 rootwait rw init=/init loglevel=8 ignore_loglevel panic=10"
    name = b"PNX-6.18.5-probe"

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
    assert len(hdr) == HEADER_SIZE_V1

    def pad(b):
        rem = len(b) % PAGE
        return b + (b"\x00" * (PAGE - rem) if rem else b"")

    img = pad(hdr) + pad(kernel) + pad(ramdisk)
    assert len(img) <= 67108864, "Exceeds 64 MiB boot partition!"
    open(outpath, "wb").write(img)

    print(f"OK {outpath}: {len(img)} B ({len(img)/1048576:.2f} MiB / 64 MiB)")
    print(f"  kernel={len(kernel)} B @ 0x{KERNEL_ADDR:x}")
    print(f"  ramdisk={len(ramdisk)} B @ 0x{RAMDISK_ADDR:x}")
    print(f"  cmdline={cmdline.decode()}")
    print(f"  sha256={hashlib.sha256(img).hexdigest()}")


if __name__ == "__main__":
    main()
