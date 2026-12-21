#!/usr/bin/env python3
"""Surgical binary search between WORKING probe-49-green.img and FAILING probe-r7-magenta.img.

swap1 (MAGENTA 0xFFFF00FF): 4.9 hdr + 4.9 ramdisk + 4.9 8 DTBs + R7 Image (paint magenta at code0)
swap2 (CYAN    0xFF00FFFF): 4.9 hdr + 4.9 ramdisk + R7  1 DTB  + 4.9 Image (paint cyan at code0)
swap3 (YELLOW  0xFFFFFF00): R7  hdr + R7  ramdisk + 4.9 8 DTBs + 4.9 Image (paint yellow at code0)
"""
import gzip, hashlib, struct, zlib
from build_color_probes import enc_b, make_paint_stub, pack_boot_img

def split_gz_dtb(boot_path):
    d = open(boot_path, "rb").read()
    ks = struct.unpack_from("<I", d, 8)[0]
    gz_dtb = d[4096:4096+ks]
    do = zlib.decompressobj(16 + zlib.MAX_WBITS)
    img = do.decompress(gz_dtb)
    rem = do.unused_data
    return img, rem

def make_painted_img(orig_img, color_u32):
    img = bytearray(orig_img)
    while len(img) % 16:
        img.append(0)
    stub = make_paint_stub(color_u32)
    stub_off = len(img)
    old_c0, old_c1, toff, isz, iflg = struct.unpack_from("<IIQQQ", img, 0)
    new_isz = max(isz, (stub_off + len(stub) + 0xFFFF) & ~0xFFFF)
    struct.pack_into("<I", img, 0, enc_b(0, stub_off))
    struct.pack_into("<Q", img, 16, new_isz)
    img.extend(stub)
    return gzip.compress(bytes(img), compresslevel=6, mtime=0)

B49 = r"C:\Users\43888\.gemini\antigravity\scratch\nokia81-trim-6.18.18-oot\backup_20261220_live\boot_b_live.img"
BR7 = r"D:\fnos-arm\fnos-mainline-6.18.5-r7-fb.img"

img49, dtb49 = split_gz_dtb(B49)
imgr7, dtbr7 = split_gz_dtb(BR7)

# swap1: 4.9 hdr + 4.9 ramdisk + 4.9 DTBs + R7 Image (MAGENTA)
gz_r7_mag = make_painted_img(imgr7, 0xFFFF00FF)
pack_boot_img(B49, gz_r7_mag + dtb49, r"D:\fnos-arm\probe-swap1-r7img-mag.img")

# swap2: 4.9 hdr + 4.9 ramdisk + R7 DTB + 4.9 Image (CYAN)
gz_49_cyn = make_painted_img(img49, 0xFF00FFFF)
pack_boot_img(B49, gz_49_cyn + dtbr7, r"D:\fnos-arm\probe-swap2-r7dtb-cyn.img")

# swap3: R7 hdr + R7 ramdisk + 4.9 DTBs + 4.9 Image (YELLOW)
gz_49_yel = make_painted_img(img49, 0xFFFFFF00)
pack_boot_img(BR7, gz_49_yel + dtb49, r"D:\fnos-arm\probe-swap3-r7hdr-yel.img")
