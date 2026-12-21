import struct

def inspect_dtbo(p):
    d = open(p, "rb").read()
    magic, total_size, hdr_size, entry_size, entry_cnt, entries_off, page_size, ver = struct.unpack_from(">8I", d, 0)
    print(f"DTBO header: magic=0x{magic:x} total={total_size} hdr={hdr_size} esz={entry_size} cnt={entry_cnt} eoff={entries_off} page={page_size} ver={ver}")
    for i in range(entry_cnt):
        off = entries_off + i * entry_size
        dt_sz, dt_off, id_, rev, c0, c1, c2, c3 = struct.unpack_from(">8I", d, off)
        sub = d[dt_off:dt_off+dt_sz]
        has_fix = b"__fixups__" in sub
        has_hw = b"fih,hw-id" in sub
        has_msm = b"qcom,msm-id" in sub
        has_pmic = b"qcom,pmic-id" in sub
        print(f"  entry[{i}]: sz={dt_sz} off=0x{dt_off:x} id=0x{id_:x} rev=0x{rev:x} custom=[0x{c0:x},0x{c1:x},0x{c2:x},0x{c3:x}] fixups={has_fix} hw-id={has_hw} msm-id={has_msm} pmic-id={has_pmic}")
        # Extract model or target strings
        for key in (b"PNX", b"SDM710", b"qcom,board-id", b"fih,hw-id"):
            idx = sub.find(key)
            if idx >= 0:
                print(f"    {key.decode()}: {sub[max(0,idx-8):idx+28]!r}")
        # If __fixups__ present, dump first 200 bytes of string table
        if has_fix:
            fdt_magic, fdt_ts, off_struct, off_str = struct.unpack_from(">4I", sub, 0)
            st = sub[off_str:fdt_ts]
            syms = [s.decode("ascii", "replace") for s in st.split(b"\x00") if s and not s.startswith(b"/")]
            print(f"    prop/sym count={len(syms)}, sample={syms[:12]}")

inspect_dtbo(r"C:\Users\43888\.gemini\antigravity\scratch\nokia81-trim-6.18.18-oot\backup_20261220_live\dtbo_b_live.img")

print("\n=== Compare r7.img vs r7-match.img vs r7-fb.img headers ===")
for fn in ("fnos-mainline-6.18.5-r7.img", "fnos-mainline-6.18.5-r7-match.img", "fnos-mainline-6.18.5-r7-fb.img"):
    d = open(rf"D:\fnos-arm\{fn}", "rb").read()
    magic, ks, ka, rs, ra, ss, sa, ta, ps, hv, ov, name, cmdline, idb, ec = struct.unpack_from("<8s10I16s512s32s1024s", d, 0)
    print(f"{fn}: len={len(d)} ks={ks} ka=0x{ka:x} rs={rs} ra=0x{ra:x} ov=0x{ov:x} name={name.rstrip(b'\x00')!r}")
    print(f"  cmd={cmdline.rstrip(b'\x00')!r}")
