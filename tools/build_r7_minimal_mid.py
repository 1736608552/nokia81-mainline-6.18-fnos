#!/usr/bin/env python3
"""Dead-center BRIGHT GREEN slab (0x9c200000..0x9c300000, 240px tall on white logo!)
preserving x0..x3 -> jumps straight to stext (0x1e980f8), with minimal DTB (61 soc@0 nodes disabled)
and panic=10 so if it reaches ramoops we catch pstore too!
"""
import gzip, hashlib, struct, zlib
import sys
sys.path.insert(0, r"C:\Users\43888\.gemini\antigravity\brain\366af9cc-7f27-4caa-a353-f5b3b48e07b7\scratch")

DTB_IN = r"D:\fnos-arm\sdm710-nokia-pnx-sink.dtb"
GZ_IN  = r"D:\fnos-arm\mainline-6.18.5-r7\Image.gz"
TMPL   = r"D:\fnos-arm\fnos-mainline-6.18.5-r7-fb.img"
OUT    = r"D:\fnos-arm\fnos-r7-sink-bar-minimal-mid.img"

# Minimal parse/serialize
def parse_fdt(dtb):
    _, ts, ofs, ofstr, ofrsv, fv, flc, bcpu, szstr, szst = struct.unpack_from(">10I", dtb, 0)
    rsv = dtb[ofrsv:ofs]; strtab = dtb[ofstr:ofstr+szstr]; pos = ofs
    def read_node():
        nonlocal pos
        assert struct.unpack_from(">I", dtb, pos)[0] == 1; pos += 4
        e = dtb.index(b"\x00", pos); name = dtb[pos:e].decode("ascii"); pos = (e+4)&~3
        props, children = [], []
        while True:
            t = struct.unpack_from(">I", dtb, pos)[0]
            if t == 3:
                pos += 4; pl, no = struct.unpack_from(">II", dtb, pos); pos += 8
                pv = dtb[pos:pos+pl]; pos = (pos+pl+3)&~3
                ne = strtab.index(b"\x00", no); props.append([strtab[no:ne].decode("ascii"), pv])
            elif t == 1: children.append(read_node())
            elif t == 2: pos += 4; break
            elif t == 4: pos += 4
            else: raise ValueError(t)
        return [name, props, children]
    return rsv, fv, flc, bcpu, read_node()

def serialize_fdt(rsv, fv, flc, bcpu, root):
    strings = bytearray(); str_map = {}
    def add_str(s):
        b = s.encode("ascii") + b"\x00"
        if b not in str_map: str_map[b] = len(strings); strings.extend(b)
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
    write_node(root); body.extend(struct.pack(">I", 9))
    while len(strings) % 4: strings.append(0)
    while len(rsv) % 8: rsv += b"\x00"
    off_rsv = 40; off_struct = off_rsv + len(rsv); off_str = off_struct + len(body); ts = off_str + len(strings)
    return struct.pack(">10I", 0xD00DFEED, ts, off_struct, off_str, off_rsv, fv, flc, bcpu, len(strings), len(body)) + rsv + bytes(body) + bytes(strings)

def set_prop(node, k, v):
    for p in node[1]:
        if p[0] == k: p[1] = v; return
    node[1].append([k, v])

def enc_b(from_off, to_off):
    diff = to_off - from_off
    assert diff % 4 == 0
    return 0x14000000 | ((diff >> 2) & 0x03FFFFFF)

rsv, fv, flc, bcpu, root = parse_fdt(open(DTB_IN, "rb").read())
keep_soc = {"interrupt-controller@17a00000", "interrupt-controller@b220000"}
for ch in root[2]:
    if ch[0] == "soc@0":
        for sc in ch[2]:
            if sc[0] not in keep_soc:
                set_prop(sc, "status", b"disabled\x00")
    elif ch[0] in ("thermal-zones", "sound", "gpio-keys", "battery", "smp2p-cdsp", "smp2p-lpass", "smp2p-mpss"):
        set_prop(ch, "status", b"disabled\x00")
new_dtb = serialize_fdt(rsv, fv, flc, bcpu, root)

img = bytearray(zlib.decompress(open(GZ_IN, "rb").read(), 16 + zlib.MAX_WBITS))
c0, c1 = struct.unpack_from("<II", img, 0)
imm26 = c1 & 0x03FFFFFF
if imm26 & (1 << 25): imm26 -= (1 << 26)
stext = 4 + imm26 * 4
while len(img) % 16: img.append(0)
stub_off = len(img)

# BRIGHT GREEN (0xFF00FF00) at 0x9c200000 .. 0x9c300000 (1 MiB = 240 rows across upper-middle of screen!)
stub = [
    0xD2800000 | (0xFF00 << 5) | 9,               # movz x9, #0xff00
    0xF2A00000 | (0xFF00 << 5) | 9,               # movk x9, #0xff00, lsl #16
    0xF2C00000 | (0xFF00 << 5) | 9,               # movk x9, #0xff00, lsl #32
    0xF2E00000 | (0xFF00 << 5) | 9,               # movk x9, #0xff00, lsl #48
    0xD2800000 | (0x0000 << 5) | 10,              # movz x10, #0x0000
    0xF2A00000 | (0x9C20 << 5) | 10,              # movk x10, #0x9c20, lsl #16
    0xD2800000 | (0x0000 << 5) | 11,              # movz x11, #0x0000
    0xF2A00000 | (0x9C30 << 5) | 11,              # movk x11, #0x9c30, lsl #16
    0xA9000000 | (0<<15) | (9<<10) | (10<<5) | 9, # stp x9, x9, [x10, #0]
    0xA9000000 | (2<<15) | (9<<10) | (10<<5) | 9, # stp x9, x9, [x10, #16]
    0xA9000000 | (4<<15) | (9<<10) | (10<<5) | 9, # stp x9, x9, [x10, #32]
    0xA9000000 | (6<<15) | (9<<10) | (10<<5) | 9, # stp x9, x9, [x10, #48]
    0xD50B7A2A,                                   # dc cvac, x10
    0x9101014A,                                   # add x10, x10, #64
    0xEB0B015F,                                   # cmp x10, x11
    0x54FFFF23,                                   # b.lo loop
    0xD5033F9F,                                   # dsb sy
    enc_b(stub_off + 17*4, stext),                # b stext
]
struct.pack_into("<I", img, 0, enc_b(0, stub_off))
isz = struct.unpack_from("<Q", img, 16)[0]
struct.pack_into("<Q", img, 16, max(isz, (stub_off + len(stub)*4 + 0xFFFF) & ~0xFFFF))
img.extend(struct.pack(f"<{len(stub)}I", *stub))
new_k = gzip.compress(bytes(img), 6, mtime=0) + new_dtb

d = open(TMPL, "rb").read()
magic, ks, ka, rs, ra, ss, sa, ta, ps, hv, ov, name, cmdline, idb, ec = struct.unpack_from("<8s10I16s512s32s1024s", d, 0)
rd_sz, rd_off, hsz = struct.unpack_from("<IQI", d, 1632)
r_start = ps + ((ks + ps - 1) // ps) * ps
ramdisk = d[r_start:r_start+rs]
cmdline = b"clk_ignore_unused arm64.nompam console=tty0 rootwait rw init=/init loglevel=8 ignore_loglevel panic=10"
h = hashlib.sha1()
h.update(new_k); h.update(struct.pack("<I", len(new_k)))
h.update(ramdisk); h.update(struct.pack("<I", len(ramdisk)))
h.update(b""); h.update(struct.pack("<I", 0))
hdr = struct.pack("<8s10I16s512s32s1024s", magic, len(new_k), ka, len(ramdisk), ra, ss, sa, ta, ps, hv, ov, name, cmdline, h.digest().ljust(32, b"\x00"), ec) + struct.pack("<IQI", rd_sz, rd_off, hsz)
def pad(b): r = len(b) % ps; return b + (b"\x00"*(ps-r) if r else b"")
open(OUT, "wb").write(pad(hdr) + pad(new_k) + pad(ramdisk))
print(f"OK {OUT} (BRIGHT GREEN bar 0x9c200000..0x9c300000 -> b stext 0x{stext:x})")
