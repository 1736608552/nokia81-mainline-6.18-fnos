#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Squash Nokia 8.1 (PNX) split Qualcomm firmware (.mdt + .bXX) into D:/fnos-arm/firmware/"""
import os
import shutil
import struct
import tarfile

RAW = r"D:\fnos-arm\firmware_raw"
OUT = r"D:\fnos-arm\firmware"
DEST = os.path.join(OUT, "qcom", "sdm710", "pnx")
ATH = os.path.join(OUT, "ath10k", "WCN3990", "hw1.0")
ATH_VAR = os.path.join(ATH, "variants")
QCA = os.path.join(OUT, "qca")
QCOM = os.path.join(OUT, "qcom")

for d in (DEST, ATH_VAR, QCA, QCOM):
    os.makedirs(d, exist_ok=True)


def extract_tar(tar_path, target_dir):
    if not os.path.exists(tar_path) or os.path.getsize(tar_path) == 0:
        print(f"SKIP empty/missing tar: {tar_path}")
        return 0
    os.makedirs(target_dir, exist_ok=True)
    with tarfile.open(tar_path, "r:*") as tf:
        members = tf.getmembers()
        tf.extractall(target_dir)
        return len(members)


def squash_mdt(src_dir, prefix, out_path):
    mdt_path = os.path.join(src_dir, f"{prefix}.mdt")
    if not os.path.exists(mdt_path):
        print(f"SKIP {prefix} (missing {mdt_path})")
        return False
    mdt = open(mdt_path, "rb").read()
    if mdt[:4] != b"\x7fELF":
        raise RuntimeError(f"{mdt_path} is not ELF")
    elf_class = mdt[4]
    if elf_class == 1:
        phoff = struct.unpack_from("<I", mdt, 28)[0]
        phentsize, phnum = struct.unpack_from("<HH", mdt, 42)
        def read_ph(i):
            off = phoff + i * phentsize
            p_type, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_flags, p_align = struct.unpack_from("<IIIIIIII", mdt, off)
            return p_type, p_offset, p_filesz
    elif elf_class == 2:
        phoff = struct.unpack_from("<Q", mdt, 32)[0]
        phentsize, phnum = struct.unpack_from("<HH", mdt, 54)
        def read_ph(i):
            off = phoff + i * phentsize
            p_type, p_flags, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_align = struct.unpack_from("<IIQQQQQQ", mdt, off)
            return p_type, p_offset, p_filesz
    else:
        raise RuntimeError(f"Unsupported ELF class {elf_class}")

    segs = []
    max_end = 0
    for i in range(phnum):
        p_type, p_offset, p_filesz = read_ph(i)
        if p_filesz == 0:
            continue
        seg_path = os.path.join(src_dir, f"{prefix}.b{i:02d}")
        if not os.path.exists(seg_path):
            if i == 0:
                segs.append((p_offset, p_filesz, mdt[:p_filesz]))
                max_end = max(max_end, p_offset + p_filesz)
            else:
                print(f"  WARN {prefix}: missing {os.path.basename(seg_path)}")
            continue
        data = open(seg_path, "rb").read()
        n = min(len(data), p_filesz)
        segs.append((p_offset, n, data[:n]))
        max_end = max(max_end, p_offset + p_filesz)

    out = bytearray(max_end)
    for p_offset, n, payload in segs:
        out[p_offset:p_offset + n] = payload
    with open(out_path, "wb") as f:
        f.write(out)
    print(f"OK   {os.path.basename(out_path):16s} {len(out):10d} B ({len(segs)}/{phnum} segs)")
    return True


def main():
    img_dir = os.path.join(RAW, "image")
    vfw_dir = os.path.join(RAW, "vfw")
    bt_dir = os.path.join(RAW, "bt")
    per_dir = os.path.join(RAW, "persist")

    for name, td in [("image.tar", img_dir), ("vfw.tar", vfw_dir), ("bt.tar", bt_dir), ("persist.tar", per_dir)]:
        tp = os.path.join(RAW, name)
        if os.path.exists(tp):
            n = extract_tar(tp, td)
            print(f"Extracted {name}: {n} entries")
        else:
            print(f"Using pre-pulled dir: {td} ({len(os.listdir(td))} files)")

    print("\n=== Squashing ELF firmware ===")
    for name in ("adsp", "cdsp", "modem", "venus"):
        squash_mdt(img_dir, name, os.path.join(DEST, f"{name}.mbn"))

    for name in ("a615_zap", "ipa_fws"):
        direct = os.path.join(vfw_dir, f"{name}.elf")
        out_mbn = os.path.join(DEST, f"{name}.mbn")
        if os.path.exists(direct):
            shutil.copy2(direct, out_mbn)
            print(f"OK   {os.path.basename(out_mbn):16s} {os.path.getsize(out_mbn):10d} B (direct .elf)")
        else:
            squash_mdt(vfw_dir, name, out_mbn)

    print("\n=== Copying Wi-Fi / BT / DSP / GPU / Audio / Touch firmware ===")
    for fn in os.listdir(img_dir):
        if fn in ("mba.mbn", "wlanmdsp.mbn", "qdsp6m.qdb") or fn.endswith(".jsn"):
            shutil.copy2(os.path.join(img_dir, fn), os.path.join(DEST, fn))
        if fn.startswith("bdwlan"):
            shutil.copy2(os.path.join(img_dir, fn), os.path.join(ATH_VAR, fn))
            if fn == "bdwlan.bin":
                shutil.copy2(os.path.join(img_dir, fn), os.path.join(ATH, "board.bin"))

    for fn in ("a630_gmu.bin", "a630_sqe.fw"):
        p = os.path.join(vfw_dir, fn)
        if os.path.exists(p):
            shutil.copy2(p, os.path.join(QCOM, fn))

    for fn in ("PNX_TAS2557.bin", "TAS2557MSSMono.bin", "Himax_firmware_CTC.bin"):
        p = os.path.join(vfw_dir, fn)
        if os.path.exists(p):
            shutil.copy2(p, os.path.join(OUT, fn))

    if os.path.isdir(bt_dir):
        for fn in os.listdir(bt_dir):
            shutil.copy2(os.path.join(bt_dir, fn), os.path.join(QCA, fn))

    wmac = os.path.join(per_dir, "wlan_mac.bin")
    if os.path.exists(wmac):
        shutil.copy2(wmac, os.path.join(OUT, "wlan_mac.bin"))

    # Summary
    print("\n=== Summary ===")
    total_files = 0
    total_bytes = 0
    for root, _, files in os.walk(OUT):
        for fn in sorted(files):
            fp = os.path.join(root, fn)
            sz = os.path.getsize(fp)
            total_files += 1
            total_bytes += sz
            rel = os.path.relpath(fp, OUT)
            print(f"  {rel:48s} {sz:10d} B")
    print(f"\nTOTAL: {total_files} files, {total_bytes/1048576:.2f} MiB -> {OUT}")


if __name__ == "__main__":
    main()
