#!/usr/bin/env python3
"""Build two 100% decisive visual framebuffer probes:
  1. D:\fnos-arm\probe-49-green.img  (LIVE 4.9 boot_b_live.img, ONLY code0 patched -> bright GREEN)
  2. D:\fnos-arm\probe-r7-magenta.img (R7 6.18.5 Image.gz-dtb + r7 header, ONLY code0 patched -> bright MAGENTA)

ARM64 Linux boot protocol: ABL jumps to kernel with MMU=off, D-cache=off,
and cont_splash_region framebuffer at 0x9c000000 (size 0x2300000).
We fill 0x9c000000 .. 0x9ca00000 (10 MiB > 1080x2246x4) with solid color,
clean cache line (dc cvac), dsb sy, and spin in `b .`!
Wait: to be safe in case of watchdogs, we just paint and spin forever.
"""
import gzip, hashlib, struct, zlib

def enc_b(from_off, to_off):
    diff = to_off - from_off
    assert diff % 4 == 0
    imm26 = (diff >> 2)
    assert -(1 << 25) <= imm26 < (1 << 25)
    return 0x14000000 | (imm26 & 0x03FFFFFF)

def enc_movz(rd, imm16, shift=0):
    hw = shift // 16
    assert hw in (0, 1, 2, 3)
    return 0xD2800000 | (hw << 21) | (imm16 << 5) | rd

def enc_movk(rd, imm16, shift=0):
    hw = shift // 16
    assert hw in (0, 1, 2, 3)
    return 0xF2800000 | (hw << 21) | (imm16 << 5) | rd

def make_paint_stub(color_u32, fb_base=0x9C000000, fb_size=0x00C00000):
    """Returns ARM64 machine code bytes that paint fb_base..fb_base+fb_size with color_u32."""
    lo_c = color_u32 & 0xFFFF
    hi_c = (color_u32 >> 16) & 0xFFFF
    lo_b = fb_base & 0xFFFF
    hi_b = (fb_base >> 16) & 0xFFFF
    fb_end = fb_base + fb_size
    lo_e = fb_end & 0xFFFF
    hi_e = (fb_end >> 16) & 0xFFFF

    # X0 = color (replicated to 64-bit by packing twice)
    # X1 = current ptr (fb_base)
    # X2 = end ptr (fb_end)
    insns = [
        enc_movz(0, lo_c, 0),    # movz x0, #lo_c
        enc_movk(0, hi_c, 16),   # movk x0, #hi_c, lsl #16
        enc_movk(0, lo_c, 32),   # movk x0, #lo_c, lsl #32
        enc_movk(0, hi_c, 48),   # movk x0, #hi_c, lsl #48
        enc_movz(1, lo_b, 0),    # movz x1, #lo_b
        enc_movk(1, hi_b, 16),   # movk x1, #hi_b, lsl #16
        enc_movz(2, lo_e, 0),    # movz x2, #lo_e
        enc_movk(2, hi_e, 16),   # movk x2, #hi_e, lsl #16
        # loop (idx=8):
        0xF8008420,              # str x0, [x1], #8
        0xD50B7A21,              # dc cvac, x1 (Wait: x1 already +8, still same/next line; fine, use sub or x1-8!)
    ]
    # Better: paint 64-byte cache lines cleanly and cvac the line we just wrote!
    insns = [
        enc_movz(0, lo_c, 0),    # 0: movz x0, #lo_c
        enc_movk(0, hi_c, 16),   # 1: movk x0, #hi_c, lsl #16
        enc_movk(0, lo_c, 32),   # 2: movk x0, #lo_c, lsl #32
        enc_movk(0, hi_c, 48),   # 3: movk x0, #hi_c, lsl #48
        enc_movz(1, lo_b, 0),    # 4: movz x1, #lo_b
        enc_movk(1, hi_b, 16),   # 5: movk x1, #hi_b, lsl #16
        enc_movz(2, lo_e, 0),    # 6: movz x2, #lo_e
        enc_movk(2, hi_e, 16),   # 7: movk x2, #hi_e, lsl #16
        # loop (idx=8):
        0xA9000020,              # 8:  stp x0, x0, [x1, #0]
        0xA9010020,              # 9:  stp x0, x0, [x1, #16]
        0xA9020020,              # 10: stp x0, x0, [x1, #32]
        0xA9030020,              # 11: stp x0, x0, [x1, #48]
        0xD50B7A21,              # 12: dc cvac, x1  (clean 64B line)
        0x91010021,              # 13: add x1, x1, #64
        0xEB02003F,              # 14: cmp x1, x2
        0x54FFFF23,              # 15: b.lo loop (-28 bytes -> idx=8: (8-15)*4 = -28 = 0xFFFFFFE4 -> imm19=-7 -> 0x54000003 | ((-7 & 0x7ffff) << 5))
        0xD5033F9F,              # 16: dsb sy
        0x14000000,              # 17: b .
    ]
    # Double-check b.lo encoding: imm19 = (8 - 15) = -7
    imm19 = (-7) & 0x7FFFF
    b_lo = 0x54000003 | (imm19 << 5)
    assert b_lo == 0x54FFFF23, f"expected 0x54FFFF23 got 0x{b_lo:x}"
    # Double-check dc cvac, x1: sys #3, c7, c10, #1, x1 = 0xD50B7A21
    # D5080000 | (3<<16) | (7<<12) | (10<<8) | (1<<5) | 1 = 0xD50B7A21
    assert (0xD5080000 | (3<<16) | (7<<12) | (10<<8) | (1<<5) | 1) == 0xD50B7A21
    # Double-check add x1, x1, #64: 0x91000000 | (64<<10) | (1<<5) | 1 = 0x91010021
    assert (0x91000000 | (64<<10) | (1<<5) | 1) == 0x91010021
    # Double-check cmp x1, x2: subs xzr, x1, x2 = 0xEB000000 | (2<<16) | (1<<5) | 31 = 0xEB02003F
    assert (0xEB000000 | (2<<16) | (1<<5) | 31) == 0xEB02003F
    # Double-check stp x0, x0, [x1, #off]: 0xA9000000 | ((off//8)<<15) | (0<<10) | (1<<5) | 0
    for idx, off in [(8,0),(9,16),(10,32),(11,48)]:
        assert insns[idx] == (0xA9000000 | ((off//8)<<15) | (1<<5))
    return struct.pack(f"<{len(insns)}I", *insns)

def patch_gz_dtb(gz_dtb, color_u32, label):
    do = zlib.decompressobj(16 + zlib.MAX_WBITS)
    img = bytearray(do.decompress(gz_dtb))
    rem = do.unused_data
    stub = make_paint_stub(color_u32)
    # Pad Image to 16 bytes, append stub
    while len(img) % 16:
        img.append(0)
    stub_off = len(img)
    old_c0, old_c1, toff, isz, iflg = struct.unpack_from("<IIQQQ", img, 0)
    # Ensure stub fits inside image_size
    new_isz = max(isz, (stub_off + len(stub) + 0xFFFF) & ~0xFFFF)
    # Patch code0 = b stub_off
    struct.pack_into("<I", img, 0, enc_b(0, stub_off))
    struct.pack_into("<Q", img, 16, new_isz)
    img.extend(stub)
    new_gz = gzip.compress(bytes(img), compresslevel=6, mtime=0)
    # Match xfl=2, os=3 if desired (optional)
    out = new_gz + rem
    print(f"[{label}] old_c0=0x{old_c0:x} -> b 0x{stub_off:x} (0x{enc_b(0,stub_off):x}), img_sz 0x{isz:x}->0x{new_isz:x}, gz_dtb {len(gz_dtb)}->{len(out)}")
    return out

def pack_boot_img(template_path, new_gz_dtb, out_path, keep_avb_size=False):
    d = open(template_path, "rb").read()
    magic, ks, ka, rs, ra, ss, sa, ta, ps, hv, ov, name, cmdline, idb, ec = struct.unpack_from("<8s10I16s512s32s1024s", d, 0)
    rd_sz, rd_off, hsz = struct.unpack_from("<IQI", d, 1632)
    def pad(b):
        r = len(b) % ps
        return b + (b"\x00" * (ps - r) if r else b"")
    r_start = ps + ((ks + ps - 1) // ps) * ps
    ramdisk = d[r_start:r_start+rs]
    h = hashlib.sha1()
    h.update(new_gz_dtb); h.update(struct.pack("<I", len(new_gz_dtb)))
    h.update(ramdisk); h.update(struct.pack("<I", len(ramdisk)))
    h.update(b""); h.update(struct.pack("<I", 0))
    id_bytes = h.digest().ljust(32, b"\x00")
    hdr_v0 = struct.pack(
        "<8s10I16s512s32s1024s",
        magic, len(new_gz_dtb), ka, len(ramdisk), ra, ss, sa, ta, ps, hv, ov, name, cmdline, id_bytes, ec
    )
    hdr = hdr_v0 + struct.pack("<IQI", rd_sz, rd_off, hsz)
    out = pad(hdr) + pad(new_gz_dtb) + pad(ramdisk)
    if keep_avb_size:
        assert len(out) <= 67108864
        out = out.ljust(67108864, b"\x00")
    open(out_path, "wb").write(out)
    print(f"  wrote {out_path}: {len(out)} B")

# 1) LIVE 4.9 -> BRIGHT GREEN (0xFF00FF00)
b49 = open(r"C:\Users\43888\.gemini\antigravity\scratch\nokia81-trim-6.18.18-oot\backup_20261220_live\boot_b_live.img", "rb").read()
ks49 = struct.unpack_from("<I", b49, 8)[0]
new_k49 = patch_gz_dtb(b49[4096:4096+ks49], 0xFF00FF00, "4.9-GREEN")
pack_boot_img(
    r"C:\Users\43888\.gemini\antigravity\scratch\nokia81-trim-6.18.18-oot\backup_20261220_live\boot_b_live.img",
    new_k49,
    r"D:\fnos-arm\probe-49-green.img",
    keep_avb_size=False,
)

# 2) R7 6.18.5 -> BRIGHT MAGENTA (0xFFFF00FF)
br7 = open(r"D:\fnos-arm\fnos-mainline-6.18.5-r7-fb.img", "rb").read()
ksr7 = struct.unpack_from("<I", br7, 8)[0]
new_kr7 = patch_gz_dtb(br7[4096:4096+ksr7], 0xFFFF00FF, "R7-MAGENTA")
pack_boot_img(
    r"D:\fnos-arm\fnos-mainline-6.18.5-r7-fb.img",
    new_kr7,
    r"D:\fnos-arm\probe-r7-magenta.img",
    keep_avb_size=False,
)
