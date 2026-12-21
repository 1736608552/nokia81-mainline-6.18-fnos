import struct

p = r"C:\Users\43888\.gemini\antigravity\scratch\nokia81-trim-6.18.18-oot\backup_20261220_live\dtbo_b_live.img"
d = open(p, "rb").read()
_, _, _, es, ec, eo, _, _ = struct.unpack_from(">8I", d, 0)
dsz, doff = struct.unpack_from(">II", d, eo + 13*es)
fdt = d[doff:doff+dsz]
_, ts, ofs, ofstr, _, _, _, _, szstr, szst = struct.unpack_from(">10I", fdt, 0)
strtab = fdt[ofstr:ofstr+szstr]

pos = ofs; stack = []
fixups = []
target_paths = []
interesting = []
while pos < ofs + szst:
    tok = struct.unpack_from(">I", fdt, pos)[0]; pos += 4
    if tok == 1:
        end = fdt.index(b"\x00", pos); nm = fdt[pos:end].decode("ascii", "replace"); pos = (end + 4) & ~3
        stack.append(nm)
        if len(stack) == 3 and stack[2] != "__overlay__":
            interesting.append("/".join(stack))
        if len(stack) == 4 and any(w in nm for w in ("fih", "mem", "chosen", "splash", "ramoops", "pstore", "vendor", "battery", "disp", "panel")):
            interesting.append("/".join(stack))
    elif tok == 2:
        stack.pop()
    elif tok == 3:
        plen, noff = struct.unpack_from(">II", fdt, pos); pos += 8
        pval = fdt[pos:pos+plen]; pos = (pos + plen + 3) & ~3
        nend = strtab.index(b"\x00", noff); pn = strtab[noff:nend].decode("ascii", "replace")
        if pn == "target-path":
            target_paths.append(("/".join(stack), pval.rstrip(b"\x00").decode("ascii", "replace")))
        if len(stack) == 2 and stack[1] == "__fixups__":
            fixups.append(pn)
    elif tok == 9: break

print(f"target-path fragments ({len(target_paths)}):", target_paths[:20])
print(f"__fixups__ count={len(fixups)}, sample={fixups[:15]}")
print(f"interesting nodes ({len(interesting)}):", interesting[:30])

# Also check if dtbo_b entry[13] model string exists and build 1-byte flip in entry[13]
b = bytearray(d)
idx = b.index(b"PNX PVT CN")
print(f"\nFlipping 1 byte in entry[13] at 0x{idx:x}: {bytes(b[idx:idx+10])}")
b[idx+4] = ord("W")  # PVT -> PWT
open(r"D:\fnos-arm\dtbo_b_e13_1byte.img", "wb").write(b)
