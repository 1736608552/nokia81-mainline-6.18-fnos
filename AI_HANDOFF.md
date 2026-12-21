# AI Handoff: Nokia 8.1 (`PNX_sprout` / SDM710) Mainline Linux 6.18.5 + fnOS Bring-up

> **Purpose**: Complete, evidence-grounded engineering handoff so any AI or developer can resume work immediately without repeating solved experiments or risking a brick.
> **Last Updated**: 2026-12-21T19:04+08:00
> **Repository**: `https://github.com/1736608552/nokia81-mainline-6.18-fnos`

---

## 1. Hard Safety Rules (DO NOT VIOLATE)

1. **NEVER** run `bootctl set-active-boot-slot` (caused fused-ABL `Device Error` brick earlier; recovery required `OSTRemote 2` full reflash).
2. **NEVER** wipe `userdata` (`-w`), lock the bootloader, or touch `abl`, `xbl`, `tz`, `aop`, `hyp`, `keymaster`, `persist`.
3. **STAY on `slot _b`** (do not modify `slot _a`).
4. **KEEP `dtbo_b` 100% STOCK** (`dtbo_b_live.img`, `SHA256=ADE792DD14F1BB06FC82D0FB6F1778853256F4E828487ECE34A3075CF78BE6E1`). Proven on hardware that Nokia 8.1 ABL strictly rejects any modification to the active `entry[13]` of `dtbo_b` (see Section 3).
5. `fastboot boot`, `fastboot --set-active`, and `fastboot flash partition` are blocked by fused ABL. Always test by flashing `boot_b` and running **`fastboot reboot`** (NOT `fastboot continue` — `fastboot continue` hangs on `Resuming boot` and prints `Press any key to shutdown`).
6. Always redirect `fastboot getvar all` to a file instead of piping to `Select-Object -First` (stalls Fastboot USB endpoint).

---

## 2. Verified Hardware & Live Environment

- **Device**: Nokia 8.1 (`PNX_sprout`, Qualcomm SDM710, serial `PNXGAM48A1106661`)
- **RAM**: **6 GB** (`MemTotal: 5824620 kB`), **64 GB** eMMC (`variant:SDM EMMC`)
- **Bootloader**: `unlocked:yes`, `secure:yes`, `hw-revision:10001`, `kernel:uefi`, `max-download-size:0x20000000`
- **Stock Android slot `_b`**: LineageOS `22.2-20261219-UNOFFICIAL-PNX_sprout`, `Linux 4.9.227-jh.p552`, `adb root` available (`uid=0`)
- **Live Android `/proc/cmdline` confirmed**:
  - `androidboot.dtbo_idx=13` (**`PNX PVT CN`**)
  - `androidboot.dtb_idx=6` (**`SDM710 PM660 + PM660L SoC, FIH`**)
  - `androidboot.hardware.revision=3.1`, `androidboot.skuid=600WW`, `androidboot.hwmodel=PNX`
  - `msm_drm.dsi_display0=dsi_hx83112_ctc_fhd_video_display:`
- **DT identifiers** (from live `4.9` DTB #6):
  - `qcom,msm-id = <0x168 0x0 0x189 0x0>` (`360, 0, 393, 0`)
  - `qcom,board-id = <0x8 0x0>`
  - `qcom,pmic-id = <0x1001b 0x101011a 0x0 0x0>, <0x1001b 0x102001a 0x0 0x0>, <0x1001b 0x201011a 0x0 0x0>`
  - Base DTB #6 has `fih,hw-id = <0 0 0>`; `dtbo_b` `entry[13]` overlays `fih,hw-id = <1 3 3>`
- **Live framebuffer (`cont_splash_region`)**: `0x9c000000`, size `0x2300000` (1080x2246x4 = 9.7 MB; verified visually with solid-color ARM64 `code0` stubs!)
- **Live `ramoops` (`pstore_region`)**: `mem_address=0xaf800000`, `mem_size=0x200000`, `record_size=0x1000`, `console_size=0x40000`, `ftrace_size=0x40000`, `pmsg_size=0x80000`, `ecc=0`
- **Fresh stock backups (host PC)**:
  - `boot_b_live.img`: `67,108,864` B (`SHA256=66D304070F9EDA4916515A76200D621700081EABA6AAE51E02122EEB93EBCCA1`)
  - `dtbo_b_live.img`: `8,388,608` B (`SHA256=ADE792DD14F1BB06FC82D0FB6F1778853256F4E828487ECE34A3075CF78BE6E1`)
  - `vbmeta_b.img`: `AVB0`, `flags=3` (verification disabled)
- **Live `boot_b_live.img` metadata**: `hdr_ver=1`, `hdr_size=1648`, `page_size=4096`, `kernel_addr=0x8000`, `ramdisk_addr=0x1000000`, `tags_addr=0x100`, `os_ver=0x1e0001ac`, `name=b""`
- **Extracted Nokia 8.1 firmware**: 62 files, 84.69 MiB (ELF-squashed via `tools/squash_pnx_fw.py`, stored on host at `D:\fnos-arm\firmware\`).

---

## 3. Root-Cause Breakthrough (2026-12-21): Why All Earlier Boots Failed & How We Solved It

### Problem
For multiple runs (`reloc-v2`, `Run #5`, `Run #7` `r7.img`, `r7-match.img`, `r7-fb.img`), booting mainline `6.18.5` either bounced back to Fastboot or showed `Press any key to shutdown` on `fastboot continue`, with empty `/sys/fs/pstore`.

### Hardware Binary-Search Proof Table (ALL Executed on Live Nokia 8.1)

Every probe used an 18-instruction ARM64 stub appended to `Image` (jumped from `code0`) that fills `0x9c000000..0x9cc00000` with a solid 32-bit color, executes `dc cvac` + `dsb sy`, and loops forever (`b .`).

| Test Image | `boot_img` hdr + ramdisk | `Image` | Appended DTB | `dtbo_b` | Result | Conclusion |
|---|---|---|---|---|---|---|
| `probe-49-green.img` | `4.9` (no `AVBf`, 30 MB) | `4.9` (GREEN `0xFF00FF00`) | `4.9` (8 DTBs) | **Stock** | **SOLID GREEN** | Framebuffer `0x9c000000` probe works; `boot_b` needs NO `AVBf` & NO 64 MiB pad! |
| `probe-r7-magenta.img` | `R7` | `R7 6.18.5` (MAGENTA) | `R7` (1 DTB, no `__symbols__`) | **Stock** | Fastboot `t=5..25s` | ABL rejected `R7` before `code0`! |
| `probe-swap1-r7img-mag.img` | `4.9` | **`R7 6.18.5`** (MAGENTA) | `4.9` (8 DTBs) | **Stock** | **SOLID MAGENTA** | **`R7 6.18.5` `Image` IS 100% ACCEPTED by ABL!** |
| `probe-swap2-r7dtb-cyn.img` | `4.9` | `4.9` (CYAN) | **`R7`** (1 DTB, no `__symbols__`) | **Stock** | Fastboot `t=5..25s` | **100% proven: ABL rejected `R7`'s DTB!** |
| `probe-49-green` + `empty_dtbo_4k` | `4.9` | `4.9` (GREEN) | `4.9` | 0-entry 4K | Fastboot | 0-entry DTBO rejected |
| `probe-49-green` + `dummy_match_dtbo_v2` | `4.9` | `4.9` (GREEN) | `4.9` | 1-entry 4K | Fastboot | 1-entry DTBO rejected |
| `probe-49-green` + `zero_dtbo_4k` | `4.9` | `4.9` (GREEN) | `4.9` | 4K zeros | Fastboot | Zeroed DTBO rejected |
| `probe-49-green` + `dtbo_b_all_empty_8m` | `4.9` | `4.9` (GREEN) | `4.9` | 20-entry empty 8M | Fastboot | Empty overlays rejected |
| `probe-49-green` + `dtbo_b_all_noop_in_place` | `4.9` | `4.9` (GREEN) | `4.9` | 20-entry in-place noop | Fastboot | Modified `entry[13]` rejected |
| `probe-49-green` + `dtbo_b_1byte` | `4.9` | `4.9` (GREEN) | `4.9` | **1-byte flip in `entry[0]`** | **SOLID GREEN** | Whole `dtbo_b` is NOT AVB-hashed! |
| `probe-49-green` + `dtbo_b_e13_1byte` | `4.9` | `4.9` (GREEN) | `4.9` | 1-byte flip in `entry[13]` (`PVT`->`PWT`) | Fastboot | Active `entry[13]` is checked! |
| `probe-49-green` + `dtbo_b_e13_qual` | `4.9` | `4.9` (GREEN) | `4.9` | 1-byte flip in `entry[13]` (`Qualcomm`->`Rualcomm`) | Fastboot | Active `entry[13]` must stay 100% unmodified! |
| **`probe-swap2-sink-cyn.img`** | `4.9` | `4.9` (CYAN) | **`R7` + `/pnx-dtbo-sink/` + `/__symbols__`** | **Stock** | **SOLID CYAN** | **`/pnx-dtbo-sink/` PASSES ABL WITH 100% STOCK `dtbo_b`!** |
| **`fnos-mainline-6.18.5-r7-sink-fb.img`** | `R7` | **Real `R7 6.18.5`** | **`R7` + `/pnx-dtbo-sink/`** | **Stock** | **Boots (`fb=[] t=15..20s`), warm-reboots `t=25s`, repeats!** | **First real `6.18.5` execution loop!** (`pstore` still empty — resets before `ramoops` registers at ~0.3s!) |
| **`probe-r7-sink-mag.img`** | `R7` | `R7 6.18.5` (MAGENTA) | **`R7` + `/pnx-dtbo-sink/`** | **Stock** | **SOLID MAGENTA (CONFIRMED!)** | **100% proof: full `R7` hdr + `R7` ramdisk + `R7 6.18.5` `Image` + `sink.dtb` + stock `dtbo_b` executes `code0`!** |
| **`fnos-mainline-6.18.5-r7-sink-mem-fb.img`** | `R7` | Real `R7 6.18.5` | `/memory` rename | **Stock** | Same ~20s loop (`pstore` empty) | Not `/memory` node name |
| **`fnos-mainline-6.18.5-r7-sink-6gb-fb.img`** | `R7` | Real `R7 6.18.5` | Exact live 6 GB `/memory/reg` | **Stock** | Same ~20s loop (`pstore` empty) | Not RAM bank sizing |
| **`fnos-mainline-6.18.5-r7-sink-panic0.img`** | `R7` | Real `R7 6.18.5` | `sink.dtb`, **`panic=0`** | **Stock** | **Halts cleanly on logo (`t=20..50s fb=[]`)** | **100% proof: clean soft `panic()`, NOT watchdog/SError!** |
| **`fnos-r7-sink-bar-minimal-mid.img`** | `R7` | `R7` + green bar (`0x9c200000..0x9c300000`) -> `stext` | 61 `/soc@0` nodes disabled | **Stock** | **Green bar confirmed**, reboots `t=35s`, `pstore` empty | Eliminates `/soc@0` peripherals; panics before `ramoops` (~0.3s) |
| **`fnos-r7-safe-cmdline.img`** | `R7` | Same + `nokaslr maxcpus=1 nr_cpus=1 arm64.nopauth arm64.nobti arm64.nompam` | 61 `/soc@0` nodes disabled | **Stock** | Same green bar + reboot | Eliminates KASLR, SMP, pauth, bti |

### Key Lesson About `Press any key to shutdown`
`Press any key to shutdown` is printed by **ABL itself** when `fastboot continue` fails (earlier even a `b .` infinite-loop probe printed it on `fastboot continue`). Always use **`fastboot reboot`**, never `fastboot continue`.

### The `/pnx-dtbo-sink/` Solution (`tools/build_sink_dtb.py`)
`dtbo_b_live.img` `entry[13]` (`PNX PVT CN`) has:
- **94 fragments**, ALL targeting phandles via `__fixups__` (0 `target-path` fragments, 0 `reserved-memory`/`chosen` subnodes)
- **141 `__fixups__` symbols** (`pm660_0`, `mdss_mdp`, `tlmm`, `usb0`, ...)
- Root properties: `model`, `compatible`, `qcom,msm-id`, `qcom,board-id`, `qcom,pmic-id`, `fih,hw-id=<1 3 3>`

`tools/build_sink_dtb.py` parses `sdm710-nokia-pnx.dtb` and injects:
1. `/fih,hw-id = <0 0 0>` (matching stock `4.9` DTB #6; stock `dtbo_b` `entry[13]` overlays `<1 3 3>`).
2. `/pnx-dtbo-sink/s0 .. s140` — 141 empty nodes with NO `compatible`, each assigned a unique `phandle` starting at `max_phandle + 1` (`225..365`).
3. `/__symbols__` mapping all 141 `__fixups__` labels to `/pnx-dtbo-sink/sN`.

Result: **100% unmodified stock `dtbo_b_live.img`** applies cleanly with zero errors, dumps all 94 Android `4.9` fragments harmlessly into `/pnx-dtbo-sink/`, and leaves Linux `6.18.5`'s `/soc@0/` completely untouched!

---

## 4. Kernel Build Status (Run #7 → Run #8)

- **Workflow**: `.github/workflows/build-pnx-6.18.yml`
- **Upstream baseline**: `https://github.com/ellyq/sdm710-mainline.git` (`on-stable`, Linux `6.18.5`)
- **Run #7** (`4c0a02b`, run ID `50627096853`): succeeded, `# CONFIG_EFI is not set`, **BUG FOUND**: `CONFIG_DRM=m` silently demoted `CONFIG_DRM_SIMPLEDRM=y` to `=m`; also had `CONFIG_ARM64_VA_BITS_52=y` (`PGTABLE_LEVELS=5`).
- **Run #8 (IN PROGRESS)**: commit `b1a7fc6`, run ID `50788065720` (`https://github.com/1736608552/nokia81-mainline-6.18-fnos/actions/runs/50788065720`)
  - **Verified `Configure kernel` output**: `CONFIG_DRM=y`, `CONFIG_DRM_KMS_HELPER=y`, `CONFIG_DRM_CLIENT_LIB=y`, `CONFIG_DRM_SYSFB_HELPER=y`, `CONFIG_DRM_GEM_SHMEM_HELPER=y`, `CONFIG_DRM_SIMPLEDRM=y`, `CONFIG_FRAMEBUFFER_CONSOLE=y`, `CONFIG_ARM64_VA_BITS_48=y`, `CONFIG_USB_F_ACM=y`, `CONFIG_USB_CONFIGFS_ACM=y`, `CONFIG_USB_F_RNDIS=y`, `CONFIG_USB_CONFIGFS_RNDIS=y`, `CONFIG_EFI` off.
  - **8-bar hardware framebuffer checkpoint ladder (`0x9c000000`)**: Bar 0 WHITE (`preserve_boot_args`), Bar 1 RED (`init_kernel_el`), Bar 2 ORANGE (`setup_arch`), Bar 3 YELLOW (`mm_core_init`), Bar 4 GREEN (`init_IRQ`), Bar 5 CYAN (`time_init`), Bar 6 BLUE (`console_init`), Bar 7 MAGENTA (`do_basic_setup`).
  - **Build-speed note**: `defconfig` currently enables **107 `CONFIG_ARCH_*`** options (Apple, Exynos, Mediatek, Rockchip, Renesas, etc.), causing ~40 min builds. Disable non-`ARCH_QCOM` platforms in Run #9+ to cut build time to ~4–6 min!
  - **Other suspects if Run #8 stops early**: `CONFIG_CFI=y`, `CONFIG_SHADOW_CALL_STACK=y`, `CONFIG_QCOM_TZMEM_MODE_SHMBRIDGE=y`.
  - **Note on flashing**: Full step-by-step flashing, `pstore` capture, and recovery guide lives in `docs/verification-journal.md` Section 10.

---

## 5. Exact Repository File Map

| Path | Description |
|---|---|
| `AI_HANDOFF.md` | **This file** — complete AI-friendly state & root-cause handoff |
| `README.md` | Project overview and build instructions |
| `sdm710-nokia-pnx.dts` | Mainline `6.18.5` Device Tree for Nokia 8.1 (`PNX PVT CN`) |
| `pnx-fnos.config` | Kernel config fragment (fnOS, NAS, Docker, Qualcomm, pstore, USB gadget) |
| `panel-nokia-pnx-hx83112.c` | Linux `6.18.5` DRM panel driver for CTC `HX83112` FHD+ (`1080x2246`) |
| `tas2557/` | Ported `tas2557` smart amp driver (`i2c7 @ 0x4c`) |
| `extract-firmware.sh` | ADB script to pull firmware from live Android |
| `.github/workflows/build-pnx-6.18.yml` | GitHub Actions workflow building `6.18.5` `Image.gz-dtb` + modules |
| `tools/build_sink_dtb.py` | **KEY TOOL**: Injects `/pnx-dtbo-sink/` + `/__symbols__` into `sdm710-nokia-pnx.dtb` for 100% stock `dtbo_b` compatibility; builds `probe-swap2-sink-cyn.img`, `probe-r7-sink-mag.img`, `fnos-mainline-6.18.5-r7-sink-fb.img` |
| `tools/build_r7_fb.py` | Packs Run #7 non-EFI `Image.gz-dtb` + 9 decompressed `.ko` modules (`simpledrm` dep closure + `phy-qcom-qmp-usb.ko`) + USB RNDIS/ACM gadget + `/dev/tty0` banner |
| `tools/build_color_probes.py` | ARM64 `0x9c000000` solid-color `code0` probe builder (MMU off, `dc cvac`, `dsb sy`, `b .`) |
| `tools/build_swaps.py` | 3-way binary search builder (`swap1` R7 Image, `swap2` R7 DTB, `swap3` R7 hdr+ramdisk) |
| `tools/build_mainline_boot.py` | General mainline boot.img packer with static busybox + configfs USB RNDIS/ACM |
| `tools/setup_wifi_services.sh` | Post-boot fnOS script: Qualcomm daemons (`qrtr-ns`/`rmtfs`/`tqftpserv`/`pd-mapper`), `apt-mark hold` kernel lock, `pnx-usb-gadget.service` |
| `tools/squash_pnx_fw.py` | Squashes Qualcomm `.mdt + .bXX` split ELF firmware into `.mbn` files |
| `tools/inspect_dtbo.py`, `list_dtbo.py`, `check_dtbos.py`, `inspect_e13_frags.py`, `inspect_all_dtbs.py` | Read-only FDT / DTBO analysis tools |
| `docs/验证日记.md` | Full Chinese chronological verification log (`Sections 一..八`) |

---

## 6. Exact Next Steps (In Priority Order)

1. **`probe-r7-sink-mag.img` CONFIRMED SOLID MAGENTA on real hardware!** Every single ABL / DTBO blocker is now 100% solved: `fnos-mainline-6.18.5-r7-sink-fb.img` definitely entered Linux `6.18.5` `code0` and crashed/reset inside the kernel before `ramoops` registered (~0.3s).
2. **Locate exact early crash inside `6.18.5` (`code0 -> start_kernel -> ramoops`)**:
   - **Fastest path A (recommended)**: Recompile Run #8 on GitHub Actions with:
     - `CONFIG_DRM=y`, `CONFIG_DRM_SIMPLEDRM=y` (built-in!) so early `fbcon` prints kernel logs directly to `0x9c000000` the instant `simpledrm` probes.
     - `CONFIG_DEBUG_LL` / simplefb earlycon OR a tiny 10-line `early_fb_putc` / color-bar checkpoint helper right inside `start_kernel()` (write different solid colors to `0x9c000000` at `setup_arch`, `mm_core_init`, `init_IRQ`, `time_init`, `rest_init`).
     - Integrate `tools/build_sink_dtb.py` into the workflow so every artifact ships with `sdm710-nokia-pnx-sink.dtb` ready to flash.
     - Note: Check `CONFIG_QCOM_RPROC_COMMON` / `sdm710-nokia-pnx.dts` `reserved-memory` & `memory@80000000` vs `/memory`! (Live `4.9` DTB #6 uses `/memory`, NOT `/memory@80000000` — check if ABL fails to populate RAM size into `/memory@80000000`! If `ABL` only updates `/memory`, Linux `6.18.5` could see `0 MB` RAM or wrong RAM size and panic immediately!)
     - **WAIT — CHECK `/memory` vs `/memory@80000000` FIRST!** In `R7` DTB, `/memory@80000000` has `reg = <0 0x80000000 0 0>` (size 0!). If ABL patches `/memory` instead of `/memory@80000000`, `size` stays `0` → instant boot crash! Testing a `/memory` node (1-line change in `build_sink_dtb.py`!) takes **20 seconds without even recompiling**!
   - **Fastest path B**: Also test setting `/chosen/bootargs` and matching `4.9` `cmdline` (`clk_ignore_unused arm64.nompam`), or chainload **U-Boot (`qcom_defconfig` + `qcom-phone.config`)** for interactive framebuffer console.
3. **Once `6.18.5` reaches `initrd` shell / USB RNDIS (`172.16.42.1`)**:
   - Load native display/touch modules (`msm.ko`, `panel-nokia-pnx-hx83112.ko`, `qcom-wled.ko`, `himax_hx83112b.ko`).
   - Populate `fnos-rootfs.btrfs.img` with Run #7/`#8` modules, `D:\fnos-arm\firmware\`, clean `/etc/fstab`, and run `setup_wifi_services.sh`.
