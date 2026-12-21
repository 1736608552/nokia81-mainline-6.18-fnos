#!/usr/bin/env python3
"""Test hypothesis: Nokia 8.1 ABL populates RAM size into `/memory` (as in 4.9 DTB #6),
NOT `/memory@80000000`. Rename `/memory@80000000` -> `/memory` inside sdm710-nokia-pnx-sink.dtb
and rebuild fnos-mainline-6.18.5-r7-sink-mem-fb.img!
"""
import hashlib, struct, sys
sys.path.insert(0, r"C:\Users\43888\.gemini\antigravity\brain\366af9cc-7f27-4caa-a353-f5b3b48e07b7\scratch")

def parse_fdt(dtb):
    magic, ts, ofs, ofstr, ofrsv, fv, flc, bcpu, szstr, szst = struct.unpack_from(">10I", dtb, 0)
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

rsv, fv, flc, bcpu, root = parse_fdt(open(r"D:\fnos-arm\sdm710-nokia-pnx-sink.dtb", "rb").read())
renamed = False
for ch in root[2]:
    if ch[0] == "memory@80000000":
        ch[0] = "memory"
        # Match 4.9 DTB #6 exact format: reg = <0 0 0 0> (ABL fills RAM bank) — keep 0x80000000 or 0?
        # Keep 0x80000000, size=0 first (standard ARM64)! Also keep note to test explicit 6GB if needed.
        renamed = True
        print("Renamed /memory@80000000 -> /memory")
assert renamed
new_dtb = serialize_fdt(rsv, fv, flc, bcpu, root)
parse_fdt(new_dtb)
out_dtb = r"D:\fnos-arm\sdm710-nokia-pnx-sink-mem.dtb"
open(out_dtb, "wb").write(new_dtb)

# Also build variant with explicit 6GB RAM? (Wait: RAM on SDM710 is 0x80000000 + 6GB, might have holes -> better let ABL fill /memory first!)
r7_gz = open(r"D:\fnos-arm\mainline-6.18.5-r7\Image.gz", "rb").read()
tmpl = open(r"D:\fnos-arm\fnos-mainline-6.18.5-r7-fb.img", "rb").read()
magic, ks, ka, rs, ra, ss, sa, ta, ps, hv, ov, name, cmdline, idb, ec = struct.unpack_from("<8s10I16s512s32s1024s", tmpl, 0)
rd_sz, rd_off, hsz = struct.unpack_from("<IQI", tmpl, 1632)
def pad(b):
    r = len(b) % ps
    return b + (b"\x00" * (ps - r) if r else b"")
r_start = ps + ((ks + ps - 1) // ps) * ps
ramdisk = tmpl[r_start:r_start+rs]
new_k = r7_gz + new_dtb
h = hashlib.sha1()
h.update(new_k); h.update(struct.pack("<I", len(new_k)))
h.update(ramdisk); h.update(struct.pack("<I", len(ramdisk)))
h.update(b""); h.update(struct.pack("<I", 0))
id_bytes = h.digest().ljust(32, b"\x00")
hdr_v0 = struct.pack("<8s10I16s512s32s1024s", magic, len(new_k), ka, len(ramdisk), ra, ss, sa, ta, ps, hv, ov, name, cmdline, id_bytes, ec)
hdr = hdr_v0 + struct.pack("<IQI", rd_sz, rd_off, hsz)
out = pad(hdr) + pad(new_k) + pad(ramdisk)
out_img = r"D:\fnos-arm\fnos-mainline-6.18.5-r7-sink-mem-fb.img"
open(out_img, "wb").write(out)
print(f"Wrote {out_img}: {len(out)} B ({len(out)/1048576:.2f} MiB)")
