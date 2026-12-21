#!/usr/bin/env python3
"""Pack Run #8 (8-bar framebuffer checkpoint ladder + built-in DRM_SIMPLEDRM=y + 48-bit VA)
with /pnx-dtbo-sink/ + /__symbols__ (100% stock dtbo_b intact!).
"""
import gzip, hashlib, os, struct, sys

R8_DIR = sys.argv[1] if len(sys.argv) > 1 else r"D:\fnos-arm\mainline-6.18.5-r8"
DTBO_PATH = r"C:\Users\43888\.gemini\antigravity\scratch\nokia81-trim-6.18.18-oot\backup_20261220_live\dtbo_b_live.img"
BUSYBOX = r"D:\fnos-arm\busybox"
OUT_DTB = r"D:\fnos-arm\sdm710-nokia-pnx-r8-sink.dtb"
OUT_IMG = r"D:\fnos-arm\fnos-mainline-6.18.5-r8-sink-fb.img"

# --- FDT helpers ---
def parse_fdt(dtb):
    magic, ts, ofs, ofstr, ofrsv, fv, flc, bcpu, szstr, szst = struct.unpack_from(">10I", dtb, 0)
    assert magic == 0xD00DFEED
    rsv = dtb[ofrsv:ofs]
    strtab = dtb[ofstr:ofstr+szstr]
    pos = ofs
    def read_node():
        nonlocal pos
        tok = struct.unpack_from(">I", dtb, pos)[0]; pos += 4
        assert tok == 1
        end = dtb.index(b"\x00", pos)
        name = dtb[pos:end].decode("ascii")
        pos = (end + 4) & ~3
        props, children = [], []
        while True:
            t = struct.unpack_from(">I", dtb, pos)[0]
            if t == 3:
                pos += 4
                plen, noff = struct.unpack_from(">II", dtb, pos); pos += 8
                pval = dtb[pos:pos+plen]; pos = (pos + plen + 3) & ~3
                nend = strtab.index(b"\x00", noff)
                props.append([strtab[noff:nend].decode("ascii"), pval])
            elif t == 1:
                children.append(read_node())
            elif t == 2:
                pos += 4; break
            elif t == 4:
                pos += 4
            else:
                raise ValueError(t)
        return [name, props, children]
    return rsv, fv, flc, bcpu, read_node()

def serialize_fdt(rsv, fv, flc, bcpu, root):
    strings = bytearray(); str_map = {}
    def add_str(s):
        b = s.encode("ascii") + b"\x00"
        if b not in str_map:
            str_map[b] = len(strings); strings.extend(b)
        return str_map[b]
    body = bytearray()
    def write_node(node):
        name, props, children = node
        nb = name.encode("ascii") + b"\x00"
        while len(nb) % 4: nb += b"\x00"
        body.extend(struct.pack(">I", 1) + nb)
        for pn, pv in props:
            body.extend(struct.pack(">III", 3, len(pv), add_str(pn)) + pv)
            while len(body) % 4: body.append(0)
        for ch in children: write_node(ch)
        body.extend(struct.pack(">I", 2))
    write_node(root)
    body.extend(struct.pack(">I", 9))
    while len(strings) % 4: strings.append(0)
    while len(rsv) % 8: rsv += b"\x00"
    off_rsv = 40; off_struct = off_rsv + len(rsv); off_str = off_struct + len(body)
    ts = off_str + len(strings)
    hdr = struct.pack(">10I", 0xD00DFEED, ts, off_struct, off_str, off_rsv, fv, flc, bcpu, len(strings), len(body))
    return hdr + rsv + bytes(body) + bytes(strings)

def max_phandle(node):
    m = 0
    for pn, pv in node[1]:
        if pn in ("phandle", "linux,phandle") and len(pv) == 4:
            m = max(m, struct.unpack(">I", pv)[0])
    for ch in node[2]:
        m = max(m, max_phandle(ch))
    return m

def get_fixup_symbols(dtbo_path, entry_idx):
    d = open(dtbo_path, "rb").read()
    _, _, _, es, _, eo, _, _ = struct.unpack_from(">8I", d, 0)
    dsz, doff = struct.unpack_from(">II", d, eo + entry_idx * es)
    _, _, _, _, root = parse_fdt(d[doff:doff+dsz])
    syms = set()
    for ch in root[2]:
        if ch[0] == "__fixups__":
            for pn, _ in ch[1]:
                syms.add(pn)
    return sorted(syms)

# --- Minimal initrd (simpledrm is BUILT-IN now!) ---
INIT_SCRIPT = r'''#!/bin/sh
export PATH=/bin:/sbin:/usr/bin:/usr/sbin
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev
mkdir -p /dev/pts /dev/shm /run /tmp /sys/fs/pstore /sys/kernel/config
mount -t devpts devpts /dev/pts 2>/dev/null || true
mount -t pstore pstore /sys/fs/pstore 2>/dev/null || true
mount -t configfs none /sys/kernel/config 2>/dev/null || true

if [ -d /sys/kernel/config/usb_gadget ]; then
  G=/sys/kernel/config/usb_gadget/g1
  mkdir -p "$G/strings/0x409" "$G/configs/c.1/strings/0x409" "$G/functions/rndis.usb0" "$G/functions/acm.GS0" 2>/dev/null || true
  echo 0x1d6b > "$G/idVendor" 2>/dev/null || true
  echo 0x0104 > "$G/idProduct" 2>/dev/null || true
  echo 0x0200 > "$G/bcdUSB" 2>/dev/null || true
  echo "PNXGAM48A1106661" > "$G/strings/0x409/serialnumber" 2>/dev/null || true
  echo "Nokia-PNX" > "$G/strings/0x409/manufacturer" 2>/dev/null || true
  echo "PNX-Mainline-6.18.5-R8" > "$G/strings/0x409/product" 2>/dev/null || true
  echo "RNDIS+ACM" > "$G/configs/c.1/strings/0x409/configuration" 2>/dev/null || true
  ln -s "$G/functions/rndis.usb0" "$G/configs/c.1/" 2>/dev/null || true
  ln -s "$G/functions/acm.GS0" "$G/configs/c.1/" 2>/dev/null || true
  sleep 1
  UDC=$(ls /sys/class/udc 2>/dev/null | head -n 1 || true)
  [ -n "$UDC" ] && echo "$UDC" > "$G/UDC" 2>/dev/null || true
fi
if [ -d /sys/class/net/usb0 ]; then
  ip link set usb0 up 2>/dev/null || true
  ip addr add 172.16.42.1/24 dev usb0 2>/dev/null || true
fi

for out in /dev/tty0 /dev/ttyGS0 /dev/kmsg; do
  {
    echo "[PNX-R8] ========================================="
    echo "[PNX-R8]   NOKIA 8.1 MAINLINE LINUX 6.18.5 ALIVE! "
    echo "[PNX-R8] ========================================="
    echo "[PNX-R8] uname: $(uname -a)"
    echo "[PNX-R8] mem: $(head -n 2 /proc/meminfo 2>/dev/null | tr '\n' ' ')"
    echo "[PNX-R8] fb/dri: $(ls /dev/fb* /dev/dri/* 2>/dev/null | tr '\n' ' ')"
    echo "[PNX-R8] udc: $(ls /sys/class/udc 2>/dev/null | tr '\n' ' ')"
    echo "[PNX-R8] mmc: $(ls /dev/mmcblk* 2>/dev/null | tr '\n' ' ')"
  } > "$out" 2>/dev/null || true
done

if [ -c /dev/ttyGS0 ]; then
  (while true; do /bin/sh </dev/ttyGS0 >/dev/ttyGS0 2>&1; sleep 1; done) &
fi
exec /bin/sh
'''.replace("\r\n", "\n")

class CpioBuilder:
    def __init__(self):
        self.buf = bytearray(); self.ino = 1
    def _add(self, name, mode, data=b"", nlink=1, maj=0, min_=0):
        nb = name.encode("ascii") + b"\x00"
        hdr = b"070701" + b"%08X"*13 % (self.ino, mode, 0, 0, nlink, 0, len(data), 0, 0, maj, min_, len(nb), 0)
        self.ino += 1
        self.buf += hdr + nb
        while len(self.buf) % 4: self.buf += b"\x00"
        self.buf += data
        while len(self.buf) % 4: self.buf += b"\x00"
    def dir(self, n, m=0o755): self._add(n, 0o040000 | m, nlink=2)
    def file(self, n, d, m=0o644): self._add(n, 0o100000 | m, d)
    def symlink(self, n, t): self._add(n, 0o120777, t.encode("ascii"))
    def dev_char(self, n, mj, mn, m=0o600): self._add(n, 0o020000 | m, maj=mj, min_=mn)
    def finish(self): self._add("TRAILER!!!", 0); return bytes(self.buf)

def build_initrd():
    cb = CpioBuilder()
    for d in ("bin","sbin","etc","proc","sys","dev","run","tmp","newroot"):
        cb.dir(d)
    cb.dev_char("dev/console", 5, 1, 0o600)
    cb.dev_char("dev/null", 1, 3, 0o666)
    cb.dev_char("dev/kmsg", 1, 11, 0o600)
    cb.dev_char("dev/tty0", 4, 0, 0o600)
    cb.file("bin/busybox", open(BUSYBOX, "rb").read(), 0o755)
    for c in ("sh","ash","mount","umount","mkdir","ln","cat","echo","sleep","ls","dmesg","ip","uname","tr","head","tail","grep","blkid","reboot","poweroff"):
        cb.symlink(f"bin/{c}", "busybox")
    cb.symlink("sbin/init", "/init")
    cb.file("init", INIT_SCRIPT.encode("utf-8"), 0o755)
    return gzip.compress(cb.finish(), 9)

def main():
    dtb_path = os.path.join(R8_DIR, "sdm710-nokia-pnx.dtb")
    gz_path  = os.path.join(R8_DIR, "Image.gz")
    assert os.path.exists(dtb_path) and os.path.exists(gz_path), f"Missing Run #8 artifacts in {R8_DIR}"

    syms = get_fixup_symbols(DTBO_PATH, 13)
    rsv, fv, flc, bcpu, root = parse_fdt(open(dtb_path, "rb").read())
    # Ensure base /fih,hw-id = <0 0 0>
    for p in root[1]:
        if p[0] == "fih,hw-id":
            p[1] = struct.pack(">3I", 0, 0, 0)
    next_ph = max_phandle(root) + 1
    sink_children = [[f"s{i}", [["phandle", struct.pack(">I", next_ph + i)]], []] for i in range(len(syms))]
    sym_props = [[s, f"/pnx-dtbo-sink/s{i}".encode("ascii") + b"\x00"] for i, s in enumerate(syms)]
    root[2] = [c for c in root[2] if c[0] not in ("pnx-dtbo-sink", "__symbols__")]
    root[2].append(["pnx-dtbo-sink", [], sink_children])
    root[2].append(["__symbols__", sym_props, []])
    sink_dtb = serialize_fdt(rsv, fv, flc, bcpu, root)
    parse_fdt(sink_dtb)
    open(OUT_DTB, "wb").write(sink_dtb)

    kernel = open(gz_path, "rb").read() + sink_dtb
    ramdisk = build_initrd()

    PAGE = 4096; KA = 0x8000; RA = 0x4000000; TA = 0x100; HV = 1; OV = 0x1E0001AC; HSZ = 1648
    # panic=0 so if it panics, it stays frozen showing the exact colored bars & console text!
    cmdline = b"clk_ignore_unused arm64.nompam console=tty0 rootwait rw init=/init loglevel=8 ignore_loglevel panic=0"
    name = b""
    h = hashlib.sha1()
    h.update(kernel); h.update(struct.pack("<I", len(kernel)))
    h.update(ramdisk); h.update(struct.pack("<I", len(ramdisk)))
    h.update(b""); h.update(struct.pack("<I", 0))
    idb = h.digest().ljust(32, b"\x00")
    hdr_v0 = struct.pack("<8s10I16s512s32s1024s", b"ANDROID!", len(kernel), KA, len(ramdisk), RA, 0, 0, TA, PAGE, HV, OV, name, cmdline, idb, b"")
    hdr = hdr_v0 + struct.pack("<IQI", 0, 0, HSZ)
    def pad(b): r = len(b) % PAGE; return b + (b"\x00" * (PAGE - r) if r else b"")
    img = pad(hdr) + pad(kernel) + pad(ramdisk)
    open(OUT_IMG, "wb").write(img)
    print(f"OK {OUT_IMG}: {len(img)} B ({len(img)/1048576:.2f} MiB)")
    print(f"  kernel={len(kernel)} B, ramdisk={len(ramdisk)} B, sink_syms={len(syms)}")
    print(f"  sha256={hashlib.sha256(img).hexdigest()}")

if __name__ == "__main__":
    main()
