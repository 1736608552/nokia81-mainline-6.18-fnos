import struct

def dump_fdt(fdt, label):
    fm, fts, ofs, ofstr, ofrsv, fv, flc, bcpu, szstr, szst = struct.unpack_from(">10I", fdt, 0)
    print(f"  {label}: magic=0x{fm:x} fts={fts} ofs={ofs} ofstr={ofstr} ofrsv={ofrsv} fv={fv}/{flc} szstr={szstr} szst={szst} end_tok={struct.unpack_from('>I', fdt, ofs+szst-4)[0]}")
    # Walk struct
    pos = ofs; depth = 0; strtab = fdt[ofstr:ofstr+szstr]
    while pos < ofs + szst:
        tok = struct.unpack_from(">I", fdt, pos)[0]; pos += 4
        if tok == 1:
            end = fdt.index(b"\x00", pos)
            nm = fdt[pos:end].decode("ascii", "replace")
            pos = (end + 4) & ~3
            print("    " + "  "*depth + f"NODE({nm!r})")
            depth += 1
        elif tok == 2:
            depth -= 1
        elif tok == 3:
            plen, noff = struct.unpack_from(">II", fdt, pos); pos += 8
            pval = fdt[pos:pos+plen]; pos = (pos + plen + 3) & ~3
            nend = strtab.index(b"\x00", noff)
            pn = strtab[noff:nend].decode("ascii", "replace")
            print("    " + "  "*depth + f"PROP {pn} len={plen}")
        elif tok == 9:
            print(f"    END at {pos} (expected {ofs+szst})")
            break
        else:
            print(f"    BAD TOK {tok} at {pos-4}")
            break

def check_dtbo(p, label, dump13=False):
    d = open(p, "rb").read()
    magic, ts, hs, es, ec, eo, ps, ver = struct.unpack_from(">8I", d, 0)
    print(f"=== {label}: file={len(d)} magic=0x{magic:x} ts={ts} hs={hs} es={es} ec={ec} eo={eo} ps={ps} ver={ver} ===")
    for i in (0, 13, 19):
        if i >= ec: continue
        dsz, doff, id_, rev, c0, c1, c2, c3 = struct.unpack_from(">8I", d, eo + i*es)
        fdt = d[doff:doff+dsz]
        fm, fts, ofs, ofstr, ofrsv, fv, flc, bcpu, szstr, szst = struct.unpack_from(">10I", fdt, 0)
        print(f"  [{i:2d}] doff=0x{doff:x} dsz={dsz} fts={fts} match={fts==dsz} end={struct.unpack_from('>I', fdt, ofs+szst-4)[0]} ver={fv}/{flc}")
        if dump13 and i == 13:
            dump_fdt(fdt, "entry[13]")

check_dtbo(r"C:\Users\43888\.gemini\antigravity\scratch\nokia81-trim-6.18.18-oot\backup_20261220_live\dtbo_b_live.img", "LIVE")
check_dtbo(r"D:\fnos-arm\dtbo_b_all_empty_8m.img", "ALL_EMPTY", dump13=True)
check_dtbo(r"D:\fnos-arm\dummy_match_dtbo_v2.img", "DUMMY_V2")

# Also check if dtbo_b_live.img entry[13] has any non-fragment top nodes or special properties!
d = open(r"C:\Users\43888\.gemini\antigravity\scratch\nokia81-trim-6.18.18-oot\backup_20261220_live\dtbo_b_live.img", "rb").read()
_, _, _, es, _, eo, _, _ = struct.unpack_from(">8I", d, 0)
dsz, doff = struct.unpack_from(">II", d, eo + 13*es)
fdt = d[doff:doff+dsz]
_, _, ofs, ofstr, _, _, _, _, szstr, szst = struct.unpack_from(">10I", fdt, 0)
pos = ofs; depth = 0; tops = []
while pos < ofs + szst:
    tok = struct.unpack_from(">I", fdt, pos)[0]; pos += 4
    if tok == 1:
        end = fdt.index(b"\x00", pos); nm = fdt[pos:end].decode("ascii", "replace"); pos = (end + 4) & ~3
        if depth == 1: tops.append(nm)
        depth += 1
    elif tok == 2: depth -= 1
    elif tok == 3:
        plen, noff = struct.unpack_from(">II", fdt, pos); pos += 8; pos = (pos + plen + 3) & ~3
    elif tok == 9: break
print("\nLIVE entry[13] non-fragment top nodes:", [t for t in tops if not t.startswith("fragment@")])
print("LIVE entry[13] fragment count:", sum(1 for t in tops if t.startswith("fragment@")))
