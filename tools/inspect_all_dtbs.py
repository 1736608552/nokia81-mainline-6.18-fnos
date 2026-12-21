import struct, zlib

def get_root_props(dtb):
    magic, totalsize, off_struct, off_str, off_rsv, ver, last_comp = struct.unpack_from(">7I", dtb, 0)
    pos = off_struct
    depth = 0
    strtab = dtb[off_str:]
    props = {}
    top_nodes = []
    while pos < len(dtb):
        tok = struct.unpack_from(">I", dtb, pos)[0]; pos += 4
        if tok == 1:
            end = dtb.index(b"\x00", pos)
            name = dtb[pos:end].decode("ascii", "replace")
            pos = (end + 4) & ~3
            if depth == 1:
                top_nodes.append(name)
            depth += 1
        elif tok == 2:
            depth -= 1
            if depth == 0: break
        elif tok == 3:
            plen, nameoff = struct.unpack_from(">II", dtb, pos); pos += 8
            pval = dtb[pos:pos+plen]; pos = (pos + plen + 3) & ~3
            nend = strtab.index(b"\x00", nameoff)
            pname = strtab[nameoff:nend].decode("ascii", "replace")
            if depth == 1:
                props[pname] = pval
        elif tok == 4:
            pass
        elif tok == 9:
            break
    return totalsize, ver, last_comp, props, top_nodes

def fmt_val(k, v):
    if k in ("model", "compatible"):
        return repr(v)
    if len(v) % 4 == 0:
        return [hex(x) for x in struct.unpack(f">{len(v)//4}I", v)]
    return v.hex()

d49 = open(r"C:\Users\43888\.gemini\antigravity\scratch\nokia81-trim-6.18.18-oot\backup_20261220_live\boot_b_live.img","rb").read()
ks49 = struct.unpack_from("<I", d49, 8)[0]
do = zlib.decompressobj(16+zlib.MAX_WBITS); do.decompress(d49[4096:4096+ks49]); rem49 = do.unused_data

pos = 0; i = 0
print("=== LIVE 4.9 DTBs ===")
while True:
    idx = rem49.find(b"\xd0\x0d\xfe\xed", pos)
    if idx < 0: break
    ts = struct.unpack_from(">I", rem49, idx+4)[0]
    sub = rem49[idx:idx+ts]
    _, ver, lc, props, tops = get_root_props(sub)
    print(f"DTB#{i} off=0x{idx:x} sz={ts} ver={ver}/{lc} __symbols__={'__symbols__' in tops} __fixups__={'__fixups__' in tops}")
    for k in ("model", "qcom,msm-id", "qcom,board-id", "qcom,pmic-id", "fih,hw-id"):
        if k in props:
            print(f"  {k}: {fmt_val(k, props[k])}")
    pos = idx + ts; i += 1

print("\n=== R7 MAINLINE DTB ===")
r7 = open(r"D:\fnos-arm\mainline-6.18.5-r7\sdm710-nokia-pnx.dtb","rb").read()
ts, ver, lc, props, tops = get_root_props(r7)
print(f"R7 sz={ts} (file={len(r7)}) ver={ver}/{lc} __symbols__={'__symbols__' in tops}")
for k, v in props.items():
    print(f"  {k}: {fmt_val(k, v)}")
print("  top nodes:", tops)

# Check DTB6 vs R7 top nodes diff
_, _, _, _, tops6 = get_root_props(rem49[0xd4223:0xd4223+0x5e0d9])
print("\n=== Top nodes in DTB6 but NOT in R7 ===")
for n in sorted(set(tops6) - set(tops)):
    print("  -", n)
print("=== Top nodes in R7 but NOT in DTB6 ===")
for n in sorted(set(tops) - set(tops6)):
    print("  +", n)
