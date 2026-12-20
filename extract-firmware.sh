#!/usr/bin/env bash
# Extract and squash Qualcomm split firmware (.mdt + .bXX) from a rooted Nokia 8.1 (PNX_sprout)
# into mainline-ready /lib/firmware/qcom/sdm710/pnx/ files without writing temp files to the phone.
#
# Usage:
#   ./extract-firmware.sh [adb-serial] [output-dir]
# Example:
#   ./extract-firmware.sh 192.168.1.52:40619 ./firmware

set -euo pipefail

SERIAL="${1:-192.168.1.52:40619}"
OUT_DIR="${2:-./firmware}"
ADB_BIN="${ADB:-$(command -v adb || echo "$HOME/.local/bin/adb")}"
DEST="$OUT_DIR/qcom/sdm710/pnx"

mkdir -p "$DEST" "$OUT_DIR/ath10k/WCN3990/hw1.0" "$OUT_DIR/qca"

TMP_RAW="$(mktemp -d)"
trap 'rm -rf "$TMP_RAW"' EXIT

echo "[1/3] Pulling split firmware images from $SERIAL (read-only)..."
"$ADB_BIN" -s "$SERIAL" exec-out \
  "su -c 'tar -C /vendor/firmware_mnt/image -cf - adsp.* cdsp.* modem.* mba.mbn venus.* wlanmdsp.mbn bdwlan.bin 2>/dev/null'" \
  | tar -C "$TMP_RAW" -xf -

mkdir -p "$TMP_RAW/vfw"
"$ADB_BIN" -s "$SERIAL" exec-out \
  "su -c 'tar -C /vendor/firmware -cf - a615_zap.* a630_gmu.bin a630_sqe.fw ipa_fws.* PNX_TAS2557.bin TAS2557MSSMono.bin 2>/dev/null'" \
  | tar -C "$TMP_RAW/vfw" -xf -

echo "[2/3] Squashing .mdt + .bXX ELF segments into standalone .mbn files..."
python3 - "$TMP_RAW" "$DEST" <<'PY'
import os, struct, sys

raw_dir, dest = sys.argv[1], sys.argv[2]

def squash_mdt(src_dir, prefix, out_path):
    mdt_path = os.path.join(src_dir, f"{prefix}.mdt")
    if not os.path.exists(mdt_path):
        print(f"  SKIP {prefix} (missing {mdt_path})")
        return
    mdt = open(mdt_path, "rb").read()
    e_ident = mdt[:16]
    if e_ident[:4] != b"\x7fELF":
        raise RuntimeError(f"{mdt_path} is not a valid ELF file")
    elf_class = e_ident[4]  # 1 = 32-bit, 2 = 64-bit
    if elf_class == 1:
        phoff = struct.unpack_from("<I", mdt, 28)[0]
        phentsize, phnum = struct.unpack_from("<HH", mdt, 42)
        def read_ph(i):
            off = phoff + i * phentsize
            p_type, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_flags, p_align = struct.unpack_from("<IIIIIIII", mdt, off)
            return p_type, p_offset, p_filesz, p_flags
    elif elf_class == 2:
        phoff = struct.unpack_from("<Q", mdt, 32)[0]
        phentsize, phnum = struct.unpack_from("<HH", mdt, 54)
        def read_ph(i):
            off = phoff + i * phentsize
            p_type, p_flags, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_align = struct.unpack_from("<IIQQQQQQ", mdt, off)
            return p_type, p_offset, p_filesz, p_flags
    else:
        raise RuntimeError(f"Unsupported ELF class {elf_class} in {mdt_path}")

    max_end = 0
    segs = []
    for i in range(phnum):
        p_type, p_offset, p_filesz, p_flags = read_ph(i)
        if p_filesz == 0:
            continue
        seg_path = os.path.join(src_dir, f"{prefix}.b{i:02d}")
        if not os.path.exists(seg_path):
            if i == 0:
                # Fallback if .b00 missing: segment 0 (ELF header + phdrs) lives at start of .mdt
                segs.append((p_offset, p_filesz, mdt[:p_filesz], i))
                max_end = max(max_end, p_offset + p_filesz)
            else:
                print(f"  WARN {prefix}: missing segment file {os.path.basename(seg_path)} (type={p_type}, off={hex(p_offset)})")
            continue
        data = open(seg_path, "rb").read()
        if len(data) != p_filesz:
            print(f"  WARN {prefix}.b{i:02d}: size {len(data)} != p_filesz {p_filesz}")
        # Standard pil-squasher placement: place EVERY segment (including PT_NULL hash segment seg1!)
        # strictly at its ELF p_offset instead of relying on compact .mdt layout.
        n = min(len(data), p_filesz)
        segs.append((p_offset, n, data[:n], i))
        max_end = max(max_end, p_offset + p_filesz)

    out = bytearray(max_end)
    for p_offset, n, payload, i in segs:
        out[p_offset:p_offset + n] = payload

    with open(out_path, "wb") as f:
        f.write(out)
    print(f"  OK   {os.path.basename(out_path)} ({len(out)} bytes, {len(segs)}/{phnum} segments placed at p_offset)")

for name in ["adsp", "cdsp", "modem", "venus"]:
    squash_mdt(raw_dir, name, os.path.join(dest, f"{name}.mbn"))

vfw = os.path.join(raw_dir, "vfw")
for name in ["a615_zap", "ipa_fws"]:
    elf_direct = os.path.join(vfw, f"{name}.elf")
    out_mbn = os.path.join(dest, f"{name}.mbn")
    if os.path.exists(elf_direct):
        data = open(elf_direct, "rb").read()
        with open(out_mbn, "wb") as f:
            f.write(data)
        print(f"  OK   {os.path.basename(out_mbn)} ({len(data)} bytes, from .elf)")
    else:
        squash_mdt(vfw, name, out_mbn)
PY

echo "[3/3] Copying standalone firmware blobs..."
for f in mba.mbn wlanmdsp.mbn; do
  [ -f "$TMP_RAW/$f" ] && cp "$TMP_RAW/$f" "$DEST/$f" && echo "  OK   $f"
done
for f in a630_gmu.bin a630_sqe.fw; do
  [ -f "$TMP_RAW/vfw/$f" ] && cp "$TMP_RAW/vfw/$f" "$OUT_DIR/qcom/$f" && echo "  OK   qcom/$f"
done
for f in PNX_TAS2557.bin TAS2557MSSMono.bin; do
  [ -f "$TMP_RAW/vfw/$f" ] && cp "$TMP_RAW/vfw/$f" "$OUT_DIR/$f" && echo "  OK   $f"
done
if [ -f "$TMP_RAW/bdwlan.bin" ]; then
  cp "$TMP_RAW/bdwlan.bin" "$OUT_DIR/ath10k/WCN3990/hw1.0/board.bin"
  echo "  OK   ath10k/WCN3990/hw1.0/board.bin"
fi

echo "Done! Install $OUT_DIR/* into /lib/firmware/ on your mainline rootfs."
echo "Note: WCN3990 Wi-Fi/BT may also need firmware-5.bin / crbtfw21.tlv / crnv21.bin from linux-firmware."
