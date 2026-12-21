import subprocess, struct

ADB = r"C:\Users\43888\WorkBuddy AI\2026-12-06-11-19-19\tools\pt-r34\platform-tools\adb.exe"
def sh(cmd):
    r = subprocess.run([ADB, "shell", cmd], capture_output=True, text=True)
    return r.stdout.strip()

print("=== LIVE ANDROID /memory/reg ===")
mem_hex = sh("od -An -tx1 -v /sys/firmware/devicetree/base/memory/reg | tr -d ' \\n'")
print("  raw:", mem_hex)
if mem_hex and len(mem_hex) % 32 == 0:
    b = bytes.fromhex(mem_hex)
    for i in range(0, len(b), 16):
        a, s = struct.unpack(">QQ", b[i:i+16])
        print(f"  RAM bank {i//16}: 0x{a:09x} + 0x{s:09x} = 0x{a+s:09x} ({s/1048576:.1f} MiB)")

print("\n=== LIVE ANDROID /proc/iomem (System RAM) ===")
print(sh("grep -i 'System RAM' /proc/iomem"))

print("\n=== LIVE ANDROID /reserved-memory ===")
live_res = {}
out = sh("for d in /sys/firmware/devicetree/base/reserved-memory/*/; do n=$(basename \"$d\"); r=$(od -An -tx1 -v \"$d/reg\" 2>/dev/null | tr -d ' \\n'); nm=$( [ -e \"$d/no-map\" ] && echo nomap || echo map ); echo \"$n|$r|$nm\"; done")
for line in sorted(out.splitlines()):
    parts = line.split("|")
    if len(parts) == 3 and len(parts[1]) == 32:
        a, s = struct.unpack(">QQ", bytes.fromhex(parts[1]))
        live_res[parts[0]] = (a, s, parts[2])
        print(f"  {parts[0]:34s} 0x{a:09x} + 0x{s:08x} = 0x{a+s:09x} ({parts[2]})")
    else:
        print("  ", line)

print("\n=== R7 DTB /reserved-memory ===")
dtb = open(r"D:\fnos-arm\mainline-6.18.5-r7\sdm710-nokia-pnx.dtb", "rb").read()
_, ts, ofs, ofstr, _, _, _, _, szstr, szst = struct.unpack_from(">10I", dtb, 0)
strtab = dtb[ofstr:ofstr+szstr]
pos = ofs; stack = []
r7_res = {}
while pos < ofs + szst:
    t = struct.unpack_from(">I", dtb, pos)[0]; pos += 4
    if t == 1:
        e = dtb.index(b"\x00", pos); nm = dtb[pos:e].decode("ascii"); pos = (e+4)&~3; stack.append(nm)
    elif t == 2: stack.pop()
    elif t == 3:
        pl, no = struct.unpack_from(">II", dtb, pos); pos += 8
        pv = dtb[pos:pos+pl]; pos = (pos+pl+3)&~3
        ne = strtab.index(b"\x00", no); pn = strtab[no:ne].decode("ascii")
        if len(stack) == 3 and stack[1] == "reserved-memory":
            if pn == "reg" and pl == 16:
                a, s = struct.unpack(">QQ", pv)
                r7_res.setdefault(stack[2], [0,0,"map"])
                r7_res[stack[2]][0] = a; r7_res[stack[2]][1] = s
            elif pn == "no-map":
                r7_res.setdefault(stack[2], [0,0,"map"])
                r7_res[stack[2]][2] = "nomap"
        if len(stack) == 2 and stack[1].startswith("memory") and pn == "reg":
            print(f"  R7 /{stack[1]} reg = {pv.hex()}")
    elif t == 9: break

for nm, (a, s, m) in sorted(r7_res.items(), key=lambda x: x[1][0]):
    if s:
        print(f"  {nm:34s} 0x{a:09x} + 0x{s:08x} = 0x{a+s:09x} ({m})")
    else:
        print(f"  {nm:34s} (dynamic/no-reg) ({m})")

print("\n=== CHECK LIVE NO-MAP REGIONS NOT COVERED BY R7 NO-MAP ===")
r7_nomap = [(a, a+s, nm) for nm, (a, s, m) in r7_res.items() if m == "nomap" and s > 0]
for nm, (la, ls, lm) in sorted(live_res.items(), key=lambda x: x[1][0]):
    if lm != "nomap" or ls == 0: continue
    le = la + ls
    covered = any(ra <= la and re >= le for ra, re, _ in r7_nomap)
    if not covered:
        partial = [(rn, hex(ra), hex(re)) for ra, re, rn in r7_nomap if max(la, ra) < min(le, re)]
        print(f"  GAP! LIVE {nm} 0x{la:09x}..0x{le:09x} (sz=0x{ls:x}) NOT fully covered by R7 no-map! overlap={partial}")
print("  (Done checking gaps.)")
print("\n=== LIVE PSCI / chosen / firmware / cpu count ===")
print("  psci/method:", sh("cat /sys/firmware/devicetree/base/psci/method 2>/dev/null"))
print("  cpus:", sh("ls -d /sys/firmware/devicetree/base/cpus/cpu@* | wc -l"))
print("  firmware:", sh("ls /sys/firmware/devicetree/base/firmware/ 2>/dev/null | tr '\\n' ' '"))
print("  chosen/linux,initrd:", sh("od -An -tx4 /sys/firmware/devicetree/base/chosen/linux,initrd-start 2>/dev/null"), sh("od -An -tx4 /sys/firmware/devicetree/base/chosen/linux,initrd-end 2>/dev/null"))
