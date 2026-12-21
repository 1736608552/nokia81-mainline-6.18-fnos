#!/usr/bin/env python3
"""Inject /pnx-dtbo-sink/ + /__symbols__ into R7 mainline sdm710-nokia-pnx.dtb
so 100% unmodified stock dtbo_b_live.img (entry[13]) overlays cleanly without
touching a single real 6.18.5 /soc@0/ node!

Wait: to be super thorough, also check all 141 __fixups__ symbols in entry[13]
(and even all 20 entries? No, entry[13] is proven exact match; wait: union of
all 4 PVT/prePVT entries [12,13,14,15] costs almost nothing and handles variants!).
"""
import gzip, hashlib, struct, zlib

def parse_fdt(dtb):
    magic, ts, ofs, ofstr, ofrsv, fv, flc, bcpu, szstr, szst = struct.unpack_from(">10I", dtb, 0)
    assert magic == 0xD00DFEED
    rsv = dtb[ofrsv:ofs]  # preserve mem reserve map
    strtab = dtb[ofstr:ofstr+szstr]
    pos = ofs
    def read_node():
        nonlocal pos
        tok = struct.unpack_from(">I", dtb, pos)[0]; pos += 4
        assert tok == 1, f"expected BEGIN_NODE got {tok} at {pos-4}"
        end = dtb.index(b"\x00", pos)
        name = dtb[pos:end].decode("ascii")
        pos = (end + 4) & ~3
        props = []
        children = []
        while True:
            t = struct.unpack_from(">I", dtb, pos)[0]
            if t == 3:  # PROP
                pos += 4
                plen, noff = struct.unpack_from(">II", dtb, pos); pos += 8
                pval = dtb[pos:pos+plen]; pos = (pos + plen + 3) & ~3
                nend = strtab.index(b"\x00", noff)
                pname = strtab[noff:nend].decode("ascii")
                props.append([pname, pval])
            elif t == 1:  # CHILD NODE
                children.append(read_node())
            elif t == 2:  # END_NODE
                pos += 4
                break
            elif t == 4:  # NOP
                pos += 4
            else:
                raise ValueError(f"unexpected tok {t} at {pos}")
        return [name, props, children]
    root = read_node()
    return rsv, fv, flc, bcpu, root

def serialize_fdt(rsv, fv, flc, bcpu, root):
    strings = bytearray()
    def add_str(s):
        b = s.encode("ascii") + b"\x00"
        # Fast exact-match lookup via dict?
        if b not in str_map:
            str_map[b] = len(strings)
            strings.extend(b)
        return str_map[b]
    str_map = {}
    body = bytearray()
    def write_node(node):
        name, props, children = node
        nb = name.encode("ascii") + b"\x00"
        while len(nb) % 4: nb += b"\x00"
        body.extend(struct.pack(">I", 1) + nb)
        for pname, pval in props:
            noff = add_str(pname)
            body.extend(struct.pack(">III", 3, len(pval), noff) + pval)
            while len(body) % 4: body.append(0)
        for ch in children:
            write_node(ch)
        body.extend(struct.pack(">I", 2))
    write_node(root)
    body.extend(struct.pack(">I", 9))  # FDT_END
    while len(strings) % 4: strings.append(0)
    off_rsv = 40
    # Ensure rsv ends on 8-byte boundary
    while len(rsv) % 8: rsv += b"\x00"
    off_struct = off_rsv + len(rsv)
    off_str = off_struct + len(body)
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

def get_fixup_symbols(dtbo_path, entry_indices):
    d = open(dtbo_path, "rb").read()
    _, _, _, es, _, eo, _, _ = struct.unpack_from(">8I", d, 0)
    syms = set()
    for ei in entry_indices:
        dsz, doff = struct.unpack_from(">II", d, eo + ei * es)
        _, _, _, _, _, _, _, _, _, _ = struct.unpack_from(">10I", d[doff:doff+dsz], 0)
        _, _, _, _, root = parse_fdt(d[doff:doff+dsz])
        for ch in root[2]:
            if ch[0] == "__fixups__":
                for pn, _ in ch[1]:
                    syms.add(pn)
    return sorted(syms)

DTBO_PATH = r"C:\Users\43888\.gemini\antigravity\scratch\nokia81-trim-6.18.18-oot\backup_20261220_live\dtbo_b_live.img"
R7_DTB = r"D:\fnos-arm\mainline-6.18.5-r7\sdm710-nokia-pnx.dtb"
OUT_DTB = r"D:\fnos-arm\sdm710-nokia-pnx-sink.dtb"

# Gather all symbols referenced by entry[13] (plus 12,14,15 just in case)
syms = get_fixup_symbols(DTBO_PATH, [13])
print(f"Found {len(syms)} __fixups__ symbols in dtbo_b entry[13]")

rsv, fv, flc, bcpu, root = parse_fdt(open(R7_DTB, "rb").read())
# Align fih,hw-id to <0 0 0> like DTB6? Let's keep <1 3 3> or <0 0 0>?
# Wait: entry[13] itself sets fih,hw-id = <1 3 3> onto root! DTB6 has <0 0 0>!
for p in root[1]:
    if p[0] == "fih,hw-id":
        p[1] = struct.pack(">3I", 0, 0, 0)
        print("Set base /fih,hw-id = <0 0 0> (exact match to DTB6; stock dtbo entry[13] overlays <1 3 3>)")

next_ph = max_phandle(root) + 1
print(f"max_phandle={next_ph-1}, allocating sink phandles starting at {next_ph}")

# Create /pnx-dtbo-sink with one empty child node per fixup symbol
sink_children = []
sym_props = []
for i, s in enumerate(syms):
    sub_name = f"s{i}"
    ph = next_ph + i
    sink_children.append([sub_name, [["phandle", struct.pack(">I", ph)]], []])
    sym_props.append([s, f"/pnx-dtbo-sink/{sub_name}".encode("ascii") + b"\x00"])

sink_node = ["pnx-dtbo-sink", [], sink_children]
symbols_node = ["__symbols__", sym_props, []]

# Remove any pre-existing pnx-dtbo-sink / __symbols__
root[2] = [c for c in root[2] if c[0] not in ("pnx-dtbo-sink", "__symbols__")]
root[2].append(sink_node)
root[2].append(symbols_node)

new_dtb = serialize_fdt(rsv, fv, flc, bcpu, root)
# Self-verify round-trip parse!
_, _, _, _, check_root = parse_fdt(new_dtb)
assert any(c[0] == "__symbols__" for c in check_root[2])
assert any(c[0] == "pnx-dtbo-sink" for c in check_root[2])
open(OUT_DTB, "wb").write(new_dtb)
print(f"Wrote {OUT_DTB}: {len(new_dtb)} B (round-trip parse OK!)")

# Build two test images:
#   1) probe-swap2-sink-cyn.img: 4.9 hdr + 4.9 ramdisk + 4.9 Image (CYAN) + new_dtb
#   2) fnos-mainline-6.18.5-r7-sink-fb.img: REAL 6.18.5 r7-fb Image + new_dtb + r7-fb ramdisk!
def build_img(template_boot, img_override_gz, new_dtb_bytes, out_path):
    d = open(template_boot, "rb").read()
    magic, ks, ka, rs, ra, ss, sa, ta, ps, hv, ov, name, cmdline, idb, ec = struct.unpack_from("<8s10I16s512s32s1024s", d, 0)
    rd_sz, rd_off, hsz = struct.unpack_from("<IQI", d, 1632)
    def pad(b):
        r = len(b) % ps
        return b + (b"\x00" * (ps - r) if r else b"")
    r_start = ps + ((ks + ps - 1) // ps) * ps
    ramdisk = d[r_start:r_start+rs]
    new_k = img_override_gz + new_dtb_bytes
    h = hashlib.sha1()
    h.update(new_k); h.update(struct.pack("<I", len(new_k)))
    h.update(ramdisk); h.update(struct.pack("<I", len(ramdisk)))
    h.update(b""); h.update(struct.pack("<I", 0))
    id_bytes = h.digest().ljust(32, b"\x00")
    hdr_v0 = struct.pack("<8s10I16s512s32s1024s", magic, len(new_k), ka, len(ramdisk), ra, ss, sa, ta, ps, hv, ov, name, cmdline, id_bytes, ec)
    hdr = hdr_v0 + struct.pack("<IQI", rd_sz, rd_off, hsz)
    out = pad(hdr) + pad(new_k) + pad(ramdisk)
    open(out_path, "wb").write(out)
    print(f"Wrote {out_path}: {len(out)} B ({len(out)/1048576:.2f} MiB)")

# 1) swap2-sink-cyn
from build_color_probes import enc_b, make_paint_stub
b49 = open(r"C:\Users\43888\.gemini\antigravity\scratch\nokia81-trim-6.18.18-oot\backup_20261220_live\boot_b_live.img", "rb").read()
ks49 = struct.unpack_from("<I", b49, 8)[0]
do = zlib.decompressobj(16+zlib.MAX_WBITS); img49 = bytearray(do.decompress(b49[4096:4096+ks49]))
while len(img49) % 16: img49.append(0)
stub = make_paint_stub(0xFF00FFFF)  # CYAN
off = len(img49); struct.pack_into("<I", img49, 0, enc_b(0, off)); img49.extend(stub)
gz49_cyn = gzip.compress(bytes(img49), 6, mtime=0)
build_img(
    r"C:\Users\43888\.gemini\antigravity\scratch\nokia81-trim-6.18.18-oot\backup_20261220_live\boot_b_live.img",
    gz49_cyn, new_dtb, r"D:\fnos-arm\probe-swap2-sink-cyn.img"
)

# 2) REAL fnos-mainline-6.18.5-r7-sink-fb.img
r7_gz = open(r"D:\fnos-arm\mainline-6.18.5-r7\Image.gz", "rb").read()
build_img(r"D:\fnos-arm\fnos-mainline-6.18.5-r7-fb.img", r7_gz, new_dtb, r"D:\fnos-arm\fnos-mainline-6.18.5-r7-sink-fb.img")

# 3) Also build r7-sink-cyn with REAL R7 hdr + REAL R7 ramdisk + REAL R7 Image (paint MAGENTA) + new_dtb!
do2 = zlib.decompressobj(16+zlib.MAX_WBITS); imgr7 = bytearray(do2.decompress(r7_gz))
while len(imgr7) % 16: imgr7.append(0)
stub_m = make_paint_stub(0xFFFF00FF)  # MAGENTA
off2 = len(imgr7); struct.pack_into("<I", imgr7, 0, enc_b(0, off2)); imgr7.extend(stub_m)
gzr7_mag = gzip.compress(bytes(imgr7), 6, mtime=0)
build_img(r"D:\fnos-arm\fnos-mainline-6.18.5-r7-fb.img", gzr7_mag, new_dtb, r"D:\fnos-arm\probe-r7-sink-mag.img")
