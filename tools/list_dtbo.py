import struct

p = r"C:\Users\43888\.gemini\antigravity\scratch\nokia81-trim-6.18.18-oot\backup_20261220_live\dtbo_b_live.img"
d = open(p, "rb").read()
magic, total_size, hdr_size, entry_size, entry_cnt, entries_off, page_size, ver = struct.unpack_from(">8I", d, 0)
print(f"total={total_size} cnt={entry_cnt} page={page_size} ver={ver}")
f = d[-64:]
am, v1, v2, orig, vboff, vbsz = struct.unpack_from(">4sIIQQQ", f, 0)
print(f"AVBf: {am} orig=0x{orig:x} vboff=0x{vboff:x} vbsz={vbsz}")
vb = d[vboff:vboff+vbsz]
print("vbmeta:", vb[:4], "flags=", struct.unpack_from(">I", vb, 120)[0])

for i in range(entry_cnt):
    off = entries_off + i * entry_size
    dt_sz, dt_off, id_, rev, c0, c1, c2, c3 = struct.unpack_from(">8I", d, off)
    sub = d[dt_off:dt_off+dt_sz]
    _, ts, off_struct, off_str, _, _, _ = struct.unpack_from(">7I", sub, 0)
    pos = off_struct; depth = 0; strtab = sub[off_str:]; props = {}
    while pos < len(sub):
        tok = struct.unpack_from(">I", sub, pos)[0]; pos += 4
        if tok == 1:
            end = sub.index(b"\x00", pos); pos = (end + 4) & ~3; depth += 1
        elif tok == 2:
            depth -= 1
            if depth == 0: break
        elif tok == 3:
            plen, nameoff = struct.unpack_from(">II", sub, pos); pos += 8
            pval = sub[pos:pos+plen]; pos = (pos + plen + 3) & ~3
            nend = strtab.index(b"\x00", nameoff); pn = strtab[nameoff:nend].decode("ascii", "replace")
            if depth == 1: props[pn] = pval
        elif tok == 9: break
    hw_b = props.get("fih,hw-id")
    msm_b = props.get("qcom,msm-id")
    brd_b = props.get("qcom,board-id")
    hw = list(struct.unpack(f">{len(hw_b)//4}I", hw_b)) if hw_b else None
    msm = [hex(x) for x in struct.unpack(f">{len(msm_b)//4}I", msm_b)] if msm_b else None
    brd = [hex(x) for x in struct.unpack(f">{len(brd_b)//4}I", brd_b)] if brd_b else None
    mod = props.get("model", b"").rstrip(b"\x00").decode("ascii", "replace")
    print(f"[{i:2d}] sz={dt_sz:6d} msm={msm} brd={brd} hw={hw} model={mod}")
