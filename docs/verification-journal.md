# Nokia 8.1 飞牛 fnOS 6.18 内核验证 — 完整工作日记

> 整理时间：2026-12-20 19:00 GMT+8
> 设备：Nokia 8.1 / PNX_sprout / SDM710 / 4+64GB eMMC / SN PNXGAM48A1106661
> 当前目标：把官方飞牛 ARM64 `6.18.18.c1275-trim` 内核刷入手机启动，验证可行性

---

## 〇、当前手机状态（重要）

- **手机停在 fastboot 模式**，当前 slot = b。
- **⚠️ `userdata` 分区处于"部分刷写"状态**：最后一次刷写 3.25GB rootfs 时被中断（任务被 kill），只写入了一部分。**此时不要直接启动到 Android**，否则 Android 可能因分区损坏反复重建数据。
- slot a：`boot_a` 已是 Magisk 修补版 + `dtbo_a` 已恢复备份（健康）；slot b：Magisk 系统完好。
- 恢复方式（任选其一）：
  1. 重新完整刷一遍 rootfs：`fastboot flash userdata D:/fnos-arm/fnos-rootfs.btrfs.img`（约 2 分钟，不要中断）
  2. 或直接让 Android 重建：`fastboot erase userdata` 后 `fastboot reboot`（数据会被清空，但手机恢复可用）

---

## 一、刷机方向与整体方案

### 1.1 最终目标
在 Nokia 8.1 上用**官方飞牛 ARM64 内核**（`vmlinuz-6.18.18.c1275-trim`）启动飞牛 fnOS 用户态，验证内核移植是否正确。

### 1.2 启动链路设计
```
ABL（熔断的 bootloader）
  └─ 加载 boot_a（Android Boot Image v1）
       ├─ kernel: Image.gz-dtb（官方飞牛内核 + Nokia dtb）
       └─ ramdisk: 精简 initrd（busybox + 57 个启动模块）
            └─ /init 脚本：
                 1. 加载 OOT 模块（pinctrl/NoC/面板/触控/音频/WiFi）
                 2. 寻找卷标为 fnos-root 或 rootfs 的 btrfs 分区
                 3. mount 到 /newroot → switch_root /sbin/init（飞牛 systemd）
                 4. 失败则进入救援 shell 打印诊断信息到屏幕
```

### 1.3 介质选择（受限于硬件）
- 手机**无 MicroSD 卡、用户无读卡器**，所以 rootfs 放在内置 `userdata`（mmcblk0p89，约 49 GiB）。
- `system_a/b` 只有 3 GiB，装不下 3.25 GB 的 rootfs，故不用。
- 沿用刷 LineageOS 的同一套 fastboot 流程（`fastboot flash boot/userdata`）。

### 1.4 双槽策略
- 飞牛内核只写 `boot_a`（测试槽），slot b 保留可用的 LineageOS + Magisk 作为救命槽。
- ABL 在 slot a 重试耗尽后会自动切到 slot b —— 这个保护机制已实际生效，救过手机两次。

---

## 二、内核与产物

### 2.1 内核本体
| 项目 | 内容 |
|---|---|
| 内核版本 | `6.18.18.c1275-trim`（飞牛官方 ARM64 vmlinuz，devops@fnnas.com 编译） |
| 格式 | gzip 压缩的 **UEFI PE/COFF Image**（开头 `MZ`，PE 头在 0x40，入口 0x220ef18） |
| 解压后大小 | 51,907,072 字节（49.5 MiB） |
| 压缩后大小 | 16,154,533 字节 |
| 关键特性 | 内置 btrfs；含飞牛专有补丁（trimacl、trim-trashbin、trimafs2）；未开启模块签名校验 |
| dtb | `sdm710-nokia-pnx.dtb`，111,566 字节，639 个节点，含 memory/chosen/ramoops |

### 2.2 外置模块（12 个 .ko，vermagic 全部匹配）
pinctrl-sdm670 / qnoc-sdm670 / qcom_common（含真实 glink_smem）/ qrtr-smd / ath10k_snoc / qcom-wled / panel-nokia-pnx-hx83112 / himax_hx83112b / snd-soc-tas2557 / snd-soc-msm8916-wcd-analog / snd-soc-msm8916-wcd-digital / snd-soc-sdm660-internal

### 2.3 产物清单
| 文件 | 路径 | 大小 | 说明 |
|---|---|---|---|
| 原始 boot.img | `dist/fnos-trim-6.18.18-pnx-boot.img` | 20,070,400 | ramdisk @0x1000000（有冲突，见报错） |
| 调试 boot.img | `D:/fnos-arm/fnos-boot-debug.img` | 20,058,112 | 改了 init 脚本（卷标回退+诊断输出） |
| 重定位 boot.img | `D:/fnos-arm/fnos-boot-reloc.img` | 20,070,400 | **最新版**：ramdisk 抬到 0x4000000，cmdline 换 LineageOS 风格 |
| initrd | `dist/initrd-pnx-trim-6.18.18.img` | 3,793,896 | 原版 |
| 调试 initrd | `D:/fnos-arm/initrd-fnos-debug.img` | 3,784,308 | 加了诊断输出 |
| rootfs 镜像 | `D:/fnos-arm/fnos-rootfs.btrfs.img` | 3,411,017,728 | 从官方 ARM 整机镜像切出，卷标 rootfs |
| 整机镜像 | `D:/fnos-arm/fnos-arm-1.2.1011-bcm27xx.img.gz` | 1,946,447,697 | 官方飞牛 ARM 1.2.1011 bcm27xx 版 |
| 解压镜像 | `D:/fnos-arm/fnos-arm.img` | 3,706,716,160 | MBR 分区：p1 FAT32 265MB，p2 btrfs 3253MB |

### 2.4 boot.img 头部参数（原始 vs LineageOS）
```
LineageOS: kernel=14962049 @0x8000, ramdisk=15188195 @0x1000000, page=4096, hdr_ver=1, osver=0x1e0001ac
飞牛:      kernel=16266099 @0x8000, ramdisk=3793896  @0x1000000, page=4096, hdr_ver=1, osver=0x1e0001a9
重定位版:  kernel=16266099 @0x8000, ramdisk=3784308  @0x4000000（64MiB），cmdline 用 LineageOS 风格
```

---

## 三、修改日记（按时间）

1. **下载官方 ARM 整机镜像**：迅雷镜像站 `http://thunder.liveupdate.fnnas.com:8080/arm/image/1.2.1011/bcm27xx/fnos_Mainland-PE_arm_1.2.1011_bcm27xx_3137.img.gz`，用 24 线程 Range 下载 3 分钟完成。
2. **解压并切出 rootfs**：gunzip 得 3.7GB 镜像；解析 MBR，p2 是 btrfs（magic `_BHRfS_M`，卷标 `rootfs`，已用 2.06GB），切出 `fnos-rootfs.btrfs.img`。
3. **发现卷标不匹配**：initrd 原脚本只找 `fnos-root`，而官方镜像卷标是 `rootfs`。
4. **修改 init 脚本**（`mk_initrd.py`）：
   - 回退查找 `fnos-root` → `rootfs` → `/dev/mmcblk0p89`（检测 btrfs）
   - 挂载后打印 os-release / fstab / init 文件列表到屏幕和 kmsg
   - 找不到时进入救援 shell 打印 blkid 全部设备
   - 重新打包 initrd（gzip-cpio newc，162 entries）和 boot.img
5. **换用旧版 fastboot**：新版 37.0.3 刷 userdata 时报 `fetch:super` 不支持，改用 34.0.5 成功。
6. **清除 dtbo_a**：怀疑 LineageOS 4.9 的 dtbo overlay 与 6.18 内核冲突，erase 后内核 retry 计数从 7 降到 5（说明开始执行了）。
7. **恢复 slot a**：刷回 Magisk boot 和 dtbo 备份，retry 计数重置为 7。
8. **重定位 ramdisk**：发现内核解压区与 ramdisk 重叠 33.5MiB，生成 `fnos-boot-reloc.img`（ramdisk @0x4000000）。
9. **重装 Magisk App**：Android 重建 userdata 后 App 丢失，重装 v31.1 APK 成功。
10. **重新刷 rootfs（被中断）**：最后一次 `fastboot flash userdata` 被用户中断，userdata 现在部分写入。

---

## 四、报错日记（按时间）

| # | 报错 | 原因 | 处理 |
|---|---|---|---|
| 1 | `iso.liveupdate.fnnas.com` 全部 403 | 官网直链反盗链 | 从页面源码解码 thunder:// 链接，改用 `thunder.liveupdate.fnnas.com:8080` 成功 |
| 2 | 官网只有整机镜像，无 Droidspaces rootfs 直链 | — | 从 bcm27xx 整机镜像切出 btrfs rootfs |
| 3 | `fastboot flash userdata` → `Fetching super ... FAILED (fetch ... unknown command)` / `bad_alloc` | fastboot 37.0.3 客户端走 fetch super 逻辑，ABL 不支持 | 换 fastboot 34.0.5，分 5 个 sparse 包刷入成功（140 秒） |
| 4 | 刷入飞牛 boot 后重启直接回 FASTBOOT MODE，无任何内核输出 | 初判 boot.img 格式/内核被拒 | 逐字段对比头部，格式一致；后发现 retry 计数不变→未进入内核 |
| 5 | Android 启动后 `/sys/fs/pstore` Permission denied，无 su（slot b 未 root） | pstore 需 root | 未能读取崩溃日志 |
| 6 | 清除 dtbo 后内核仍重启，但 `slot-retry-count:a` 7→5 | ABL 实际尝试启动 2 次，内核崩溃 | 确认 boot.img 格式 OK，问题在内核执行阶段 |
| 7 | 刷回 Magisk boot 时 `Write to device failed` | 手机在重启循环中 USB 不稳定 | 用户手动进 fastboot / 等待稳定后成功 |
| 8 | 手机连续重启（slot a 失败→切 slot b） | ABL 双槽保护机制 | 刷回 slot a 健康镜像，重试计数恢复 7 |
| 9 | `su: inaccessible or not found` / Magisk App 消失 | userdata 被刷写后 Android 重建 ext4，App 丢失 | 重装 Magisk v31.1 APK |
| 10 | **内核解压区与 ramdisk 重叠 33.5MiB** | kernel @0x8000 解压后到 0x3188a00，ramdisk @0x1000000 | 生成重定位版 boot.img（ramdisk @0x4000000）—— **待验证** |
| 11 | dtb 节点统计最初误报"无 memory" | 自写解析器有 bug | 修正后确认 dtb 完整，有 memory/chosen/ramoops |

---

## 五、下一步（待执行）

1. **先恢复 userdata**（当前被中断）：重新完整刷 rootfs，或 `fastboot erase userdata` 让 Android 重建。
2. 刷入 `fnos-boot-reloc.img` 到 `boot_a`，erase `dtbo_a`，`set-active a`，重启。
3. 观察屏幕：
   - 出现飞牛启动文字 / 救援 shell 诊断 → 内核启动成功，进入下一步调优
   - 仍直接回 fastboot → 抓 pstore/ramoops 日志（需在 slot b 临时 root）
4. 成功后把用户态模块、firmware 装进 rootfs，验证 WiFi/音频/触控。

---

## 六、关键路径速查

```
D:/fnos-arm/                              工作目录
  fnos-boot-reloc.img                     ← 最新待验证 boot.img
  fnos-rootfs.btrfs.img                   ← 飞牛 rootfs
  mk_initrd.py                            ← initrd 修改脚本
  lineage-dtb.dtb                         ← 对照用 LineageOS dtb
C:/Users/43888/.gemini/antigravity/scratch/nokia81-trim-6.18.18-oot/
  dist/                                   ← 原始内核产物 + 12 个 .ko
  backup/                                 ← boot_a/b, dtbo_a/b, vbmeta 备份
D:/PNX430E/
  lineage-20261219/magisk_patched.img     ← 救命 boot
  lineage-20261219/Magisk-v31.1.apk       ← Magisk App
  extracted/                              ← 官方底包
tools/platform-tools/                     ← adb/fastboot 37.0.3
tools/pt-r34/platform-tools/              ← fastboot 34.0.5（刷大分区用）
```


---

## 七、晚间深度排查、固件补齐与 Run #5 / Run #7 实测记录（2026-12-20 19:00–20:50）

### 7.1 手机状态核实（全部实机验证）
- 手机已安全恢复并稳运行在 **Android 15（LineageOS `22.2-20261219-UNOFFICIAL-PNX_sprout`，`slot _b`，`is-bootable=1`, `is-succ=1`，`adb root` 可用）**。
- **硬件实测修正**：`MemTotal: 5824620 kB` → 实机为 **6+64 GB**（并非 4+64 GB）。
- **DT 标识符实测**：`fih,hw-id = <1 3 3>`、`qcom,msm-id = <360 0x0 393 0x0>`（LineageOS 4.9 DTB #6）、`qcom,board-id = <8 0>`、`qcom,pmic-id = <0x1001b 0x101011a 0 0>, <0x1001b 0x102001a 0 0>, <0x1001b 0x201011a 0 0>`。
- **双槽对比**：`vendor_a == vendor_b`、`dtbo_a == dtbo_b`、`vbmeta_a == vbmeta_b`（字节级一致）；`system_a/b` 同 UUID（`4b27189f-6df3-5882-88f1-278cf20bfee2`）；`boot_a`（Magisk 版）与 `boot_b`（原版 `22.2-20261219`）内核相同、`os_ver=0x1e0001ac`。
- **备份已落盘**：`C:/Users/43888/.gemini/antigravity/scratch/nokia81-trim-6.18.18-oot/backup_20261220_live/{boot_b_live.img, dtbo_b_live.img}`。
- **铁律**：熔断 ABL 锁死 `fastboot boot` / `--set-active` / `flash partition`，**后续绝不手动调用 `bootctl set-active-boot-slot`**。

### 7.2 查出并修复的历史隐藏 Bug
1. **`fnos-boot-reloc.img` 含 `earlycon=msm_geni_serial,0xA90000`**：DTS 中 `uart12`（`0xa90000`）刻意关闭，写未开时钟寄存器会导致崩溃且缺少 `console=tty0`；已移除并恢复 `console=tty0 clk_ignore_unused arm64.nompam`。
2. **`fnos-boot-reloc.img` 打包了旧 initrd**（`3,793,896` B 而非调试版 `3,784,308` B）：已在 `fnos-boot-reloc-v2.img` 修正。
3. **`initrd` 缺少 `configfs` USB Gadget 初始化**：已在新版 `initrd` 和 `build_mainline_boot.py` 中加入 `RNDIS (172.16.42.1) + ACM (/dev/ttyGS0)` 自动绑定。
4. **`ramoops` 偏移尺寸与 Android 4.9 不一致**：
   - Android 4.9 实测：`mem_address=0xaf800000`, `mem_size=0x200000`, **`record_size=0x1000`**, `console_size=0x40000`, **`ftrace_size=0x40000`**, **`pmsg_size=0x80000`**, `ecc=0`。
   - 原 DTS 误写为 `0x40000 / 0x40000 / 0x20000 / 0x20000`；已全部字节级对齐。
5. **官方 `vmlinuz-6.18.18.c1275-trim` 的 `ramoops`/`simpledrm`/`pinctrl`/`qnoc` 全为外置 `.ko`**：导致进入 `initrd` 前崩溃必然黑屏 + 空 `pstore`，因此改走 **先用 `6.18.5` 主线探路内核内置 `=y` 打通启动** 的两步法。
6. **主线 DTB 缺少 `qcom,pmic-id` 与 `fih,hw-id`**：已从真机 LineageOS 4.9 DTB #6 提取补齐。

### 7.3 已全部提取/补全的本地配套
- **62 个真机固件（84.69 MiB，0 跳过）** → `D:/fnos-arm/firmware/`（含 ELF 段按 `p_offset` 拼接的 `modem.mbn`, `adsp.mbn`, `cdsp.mbn`, `venus.mbn`, `a615_zap.mbn`, `ipa_fws.mbn`, `wlanmdsp.mbn`, `mba.mbn`, `ath10k/WCN3990/hw1.0/board.bin` + 30 个 `bdwlan.*`, `wlan_mac.bin`, `qca/` 10 个蓝牙固件, `a630_gmu.bin`/`a630_sqe.fw`, `PNX_TAS2557.bin`, `Himax_firmware_CTC.bin`）。
- **主线 6.18.5 打包脚本**：`D:/fnos-arm/build_mainline_boot.py`（静态 ARM64 `busybox`、`ramdisk @ 0x4000000`、内置 `pstore` + USB `RNDIS/ACM` 调试壳 + `/bin/boot-fnos.sh`）。
- **Wi-Fi 服务 + 锁内核 + USB 兜底脚本**：`D:/fnos-arm/setup_wifi_services.sh`（一键启用 `qrtr-ns`/`rmtfs`/`tqftpserv`/`pd-mapper`、`apt-mark hold linux-image-* linux-headers-*`、安装 `pnx-usb-gadget.service`）。
- **新增 9 项驱动模块**（已写入 `pnx-fnos.config` 并推送 Run #7）：`CONFIG_QCOM_FASTRPC=m`、`CONFIG_CHARGER_QCOM_SMB2=m`、`CONFIG_BATTERY_QCOM_FG=m`、`CONFIG_QCOM_SPMI_TEMP_ALARM=m`、`CONFIG_QCOM_SPMI_RRADC=m`、`CONFIG_USB_NET_RTL8152=m`、`CONFIG_USB_NET_AX88179_178A=m`、`CONFIG_USB_NET_CDCETHER=m`、`CONFIG_USB_NET_RNDIS_HOST=m`。

### 7.4 云端编译与真机对比实验结果
| 实验 | 配置 / 镜像 | 现象 | 结论 |
|---|---|---|---|
| `fnos-boot-reloc-v2.img` | 官方 `6.18.18.c1275-trim` + 去 `0xA90000` + `erase dtbo_b` | `retry-count:b` `7→6`，回 Fastboot，空 `pstore` | ABL 拉起了镜像，但 `ramoops.ko` 外置无法留早期日志 |
| Run #5 (`b2f03d6`) | 主线 `6.18.5`，`text_offset=0x80000`，`image_size=37.69 MiB`，`PSTORE_RAM=y`，`PINCTRL/QNOC=y`，**但 `CONFIG_EFI_STUB=y` 仍开（`code0=0xfa405a4d`）** | 编译 `success`（`285,939,578` B，`sha256:aeb88844...`） | 确认原厂 `4.9` 是无 `EFI` 的纯 ARM64 跳转 `0x146e0000` |
| `stext` 探针 | `code0` 写 `DBGC` 到 `0xaf900000` 再跳 `stext` + `erase dtbo_b` | 回 Fastboot，空 `pstore` | 需要二分区分 ABL 拒收还是内核崩溃 |
| `b .` 死循环探针（擦 `dtbo_b`） | `code0`/`code1` 改为 `0x14000000` + `erase dtbo_b` | **5 秒弹回 Fastboot** | 擦 `dtbo_b` 时 ABL 直接拒收 |
| `b .` 死循环探针（保 `dtbo_b` + `qcom,pmic-id`） | 同上，保留 `dtbo_b` + 补 `qcom,pmic-id` | `fastboot continue` **卡住不弹回 Fastboot**（后显示 `Press any key to shutdown`） | **ABL 与交接路径出现关键差异** |
| `fnos-mainline-6.18.5-real.img`（保 `dtbo_b`） | 完整 `6.18.5` + `qcom,pmic-id` + 对齐 `ramoops` + 保留 `dtbo_b` | **`+11s` 回 Fastboot**，空 `pstore`（已自动恢复安卓） | 仍卡在 `ABL → t=0.3s` 盲区 |
| `fnos-mainline-6.18.5-real.img` + `empty_dtbo.img` | 同上，合法空 DTBO 头（`0xd7b7ab1e`，`0` 叠加项） | **`+11s` 回 Fastboot**，空 `pstore`（已自动恢复安卓） | 排除空表头差异，聚焦 `CONFIG_EFI`（`MZ` 头） |

### 7.5 正在进行与下一步
- **Run #7（`50627096853`，commit `4c0a02b`）编译中**：https://github.com/1736608552/nokia81-mainline-6.18-fnos/actions/runs/50627096853
  - 改动：**`# CONFIG_EFI is not set`**（彻底移除 `MZ`/`EFI_STUB`）、`qcom,pmic-id`、`qcom,msm-id=<360 0 393 0>`、`fih,hw-id=<1 3 3>`、对齐 `ramoops`、9 项电源/电池/温度/`fastrpc`/USB 网卡模块。
- **下一步**：等 Run #7 出包后核对 `config-6.18.5-pnx-fnos` 中 **`CONFIG_EFI` 已关闭**且 `Image` `code0` 为纯 ARM64 跳转 `0x14xxxxxx`，再打包测试一次；若仍为空 `pstore` 回 Fastboot，则改走 `U-Boot`（`qcom_defconfig`）二阶引导方案研究，不再盲刷真机。


---

## 八、2026-12-21 真机破案：纯色探针二分定位 + `/pnx-dtbo-sink/` 通关原厂 `dtbo_b`（18:25–19:04）

### 8.1 重大误区澄清
1. **`Press any key to shutdown` 是 ABL 自己打印的，不是内核卡死在 Logo**：只要走 `fastboot continue` 失败（含早前的 `b .` 死循环探针），ABL 就会挂起并印这行字。**后续统一改用 `fastboot reboot`。**
2. **Run #7（`# CONFIG_EFI is not set`）+ `r7-fb.img` 已成功打包**（`20,942,848` B，`simpledrm.ko` 8 个依赖模块 + `phy-qcom-qmp-usb.ko`），确认 `D:/fnos-arm/pstore_r7/pstore` 为空。

### 8.2 `0x9c000000` 纯色刷屏探针 + 三刀二分铁证
编写 `tools/build_color_probes.py` 与 `tools/build_swaps.py`（在 `code0` 跳转到 `Image` 末尾 18 条 ARM64 指令，直写 `0x9c000000..0x9cc00000` 并 `dc cvac` + `dsb sy` + `b .`）：

| 测试镜像 | 头部/`ramdisk` | `Image` | DTB | `dtbo_b` | 真机结果 | 结论 |
|---|---|---|---|---|---|---|
| `probe-49-green.img` | `4.9`（无 `AVBf`，30 MiB） | `4.9` 绿 | `4.9`（8 个） | 原厂 | **纯绿屏** | `0x9c000000` 刷屏探针 100% 有效；`boot_b` 不需要 `AVBf`/64 MiB 对齐 |
| `probe-r7-magenta.img` | `R7` | `R7 6.18.5` 品红 | `R7`（无 `__symbols__`） | 原厂 | 回 Fastboot | ABL 在 `code0` 前拒收 |
| `probe-swap1-r7img-mag.img` | `4.9` | **`R7 6.18.5` 品红** | `4.9`（8 个） | 原厂 | **品红屏** | **`R7 6.18.5` 的 `Image` 100% 通过 ABL！** |
| `probe-swap2-r7dtb-cyn.img` | `4.9` | `4.9` 青 | **`R7`（1 个）** | 原厂 | 回 Fastboot | **100% 实锤问题只在 `R7` DTB！** |
| `dtbo_b` 清空/空条目/全零/20条原地noop | `4.9` | `4.9` 绿 | `4.9` | 改写版 | 全部回 Fastboot | 无法通过空 `dtbo_b` 绕过 |
| `dtbo_b_1byte.img` | `4.9` | `4.9` 绿 | `4.9` | 改 `entry[0]` 1 字节 | **纯绿屏** | 整包不做 AVB 哈希校验 |
| `dtbo_b_e13_1byte.img` / `e13_qual.img` | `4.9` | `4.9` 绿 | `4.9` | 改 `entry[13]` 1 字节 | 回 Fastboot | 当前激活的 `entry[13]`（`PNX PVT CN`）必须 100% 原样保留！ |
| **`probe-swap2-sink-cyn.img`** | `4.9` | `4.9` 青 | **`R7` + `/pnx-dtbo-sink/`** | **原厂** | **青色屏** | **`/pnx-dtbo-sink/` + 原厂 `dtbo_b` 一次通关！** |
| **`fnos-mainline-6.18.5-r7-sink-fb.img`** | `R7` | **真 `R7 6.18.5`** | **`R7` + `/pnx-dtbo-sink/`** | **原厂** | **`t=15..20s` 离 Fastboot，`t=25s` 热重启循环** | **首次真正拉起 `6.18.5`，但在 `ramoops` 注册前崩溃重启！** |
| **`probe-r7-sink-mag.img`** | `R7` | `R7 6.18.5` 品红 | **`R7` + `/pnx-dtbo-sink/`** | **原厂** | **品红屏（已肉眼确认！）** | **100% 实锤完整 `R7` 头部/`ramdisk`/`Image`/`sink.dtb`/原厂 `dtbo_b` 全部通关并跳进 `6.18.5` `code0`！** |

### 8.3 安卓实机进一步核实
- `/proc/cmdline` 明确显示：`androidboot.dtbo_idx=13 androidboot.dtb_idx=6`。
- `dtbo_b_live.img` 的 `entry[13]` 含 94 个 `fragment`、141 个 `__fixups__` 符号、0 个 `target-path`、0 个敏感子节点（不碰 `reserved-memory`/`chosen`）。
- 编写 `tools/build_sink_dtb.py` 在 `sdm710-nokia-pnx.dtb` 中注入 `/pnx-dtbo-sink/s0..s140` 与 `/__symbols__`（phandle `225..365`）并设基础 `/fih,hw-id = <0 0 0>`，让 100% 原厂 `dtbo_b` 无害叠加进垃圾桶节点，完全不碰 `6.18.5` 的 `/soc@0/`。

### 8.4 当前状态与下一步
1. 确认 `probe-r7-sink-mag.img` 屏显品红。
2. **优先检查 `/memory` vs `/memory@80000000`**：原厂 `4.9` DTB #6 是 `/memory`（大小由 ABL 写入），`R7` 是 `/memory@80000000`（`size=0`）——若 ABL 没写进 `/memory@80000000`，Linux 启动即崩溃！只需 20 秒改节点名即可验证。
3. 云端 Run #8 将 `CONFIG_DRM=y`、`CONFIG_DRM_SIMPLEDRM=y` 内置并集成 `build_sink_dtb.py`，必要时在 `start_kernel()` 加纯色进度条定位崩溃点。
4. 全部代码与 `AI_HANDOFF.md` 同步上传至 GitHub `1736608552/nokia81-mainline-6.18-fnos`。


---

## 九、2026-12-21 深入排查：`panic=0` 定性、极简 DTB 隔离与 Run #8（19:04–19:39）

### 9.1 已全部实锤的真机证据汇总
1. **`probe-r7-sink-mag.img` 已肉眼确认亮品红屏**：
   - 完整 `R7` 头部 + `R7` `ramdisk` + `R7 6.18.5` `Image` + `sdm710-nokia-pnx-sink.dtb`（`/pnx-dtbo-sink/` + `/__symbols__`）+ **100% 原厂 `dtbo_b_live.img`** 全部通关 ABL，确切跳进了 `6.18.5` 的 `code0`。
2. **真机安卓 4.9 与 `R7` DTB 逐项核对结果（`tools/audit_live_mem.py`）**：
   - `/memory/reg`（实机 **6 GB**）：Bank 0 `0x080000000 + 0x080000000`（2048 MiB）、Bank 1 `0x100000000 + 0x0fd6c0000`（4054.8 MiB）。
   - `reserved-memory`：全部 `no-map` 区域与实机逐字节吻合（`removed_region@85fc0000` 由 `aop-mem` + `aop-cmd-db-mem` + `smem` + `tz` 完整拼接覆盖）。
   - `GIC-v3`（`0x17a00000`/`0x17a60000`）、`PDC`（`0x0b220000`，4.9 长度 `0x40000` vs R7 `0x30000`）、`PSCI smc`、`arm,armv8-timer`、8 核 `psci` 全部吻合。
   - `/proc/cmdline` 实测确认：`androidboot.dtbo_idx=13`、`androidboot.dtb_idx=6`、`androidboot.hardware.revision=3.1`、`androidboot.skuid=600WW`。
3. **本地对 `r7` 已完成的全量排除矩阵**：

| 测试镜像 | 单一改动 | 现象 | 结论 |
|---|---|---|---|
| `fnos-mainline-6.18.5-r7-sink-fb.img` | `R7` + `/pnx-dtbo-sink/` + `panic=10` | `t=15..20s` 离 Fastboot，`t=25s` 回 Fastboot 循环；`pstore` 空 | 在 `ramoops` 注册（`~0.3s`）前复位/崩溃 |
| `fnos-mainline-6.18.5-r7-sink-mem-fb.img` | `/memory@80000000` → `/memory` | 相同 ~20s 循环；`pstore` 空 | 排除 `/memory` 节点名问题 |
| `fnos-mainline-6.18.5-r7-sink-6gb-fb.img` | 写入实机精确 6 GB `/memory/reg` | 相同 ~20s 循环；`pstore` 空 | 排除 RAM 大小填充问题 |
| **`fnos-mainline-6.18.5-r7-sink-panic0.img`** | **`panic=10` → `panic=0`** | **`t=20..50s` 彻底停住不再重启（纯卡 Logo）** | **重大定性：是干净的软 `panic()`，不是看门狗/硬复位/SError！** |
| `fnos-r7-sink-bar-minimal.img` | 顶部 `0..53px` 白条 + 关掉 61 个 `/soc@0` 外设 | 卡 Logo（白条与诺基亚白底 Logo 同色不可见） | 需高对比颜色且避开刘海区 |
| **`fnos-r7-sink-bar-minimal-mid.img`** | **屏幕正上方 `240px` 亮绿条（`0x9c200000..0x9c300000`）+ 保留 `x0..x3` 跳 `stext` + 关 61 个外设 + `panic=10`** | **肉眼确认亮绿大横条**，`t=20..30s` 后 `t=35s` 重启；`pstore` 空 | 排除外设驱动；`stext` 确实执行了且在 `ramoops` 前 `panic()` |
| `fnos-r7-safe-cmdline.img` | 追加 `nokaslr maxcpus=1 nr_cpus=1 arm64.nopauth arm64.nobti arm64.nompam` | 依然亮绿条后 ~20s 重启 | 排除 KASLR、SMP 多核、pauth、bti |

4. **`busybox` 与 `initrd` 完整性复核**：
   - `D:/fnos-arm/busybox`：`ELF64 little-endian aarch64 (e_machine=183)`，无 `PT_INTERP`（纯静态）。
   - `r7-sink-fb.img` 的 `initrd`：`070701` cpio 校验通过（71 项，含 `init`、`/dev/console`、`/dev/tty0`、9 个 `.ko`）。
5. **Run #7 `.config` 隐藏问题排查（关键发现）**：
   - `CONFIG_DRM=m` 把 `pnx-fnos.config` 中的 `CONFIG_DRM_SIMPLEDRM=y` **静默降级成了 `=m`**！
   - `CONFIG_ARM64_VA_BITS_52=y`（`CONFIG_PGTABLE_LEVELS=5`，SDM710 为 ARMv8.2-A，已改回 `48` 位）。
   - 其他待观察高危项：`CONFIG_CFI=y` / `CONFIG_SHADOW_CALL_STACK=y`、`CONFIG_QCOM_TZMEM_MODE_SHMBRIDGE=y`。
   - **编译耗时元凶**：`defconfig` 默认开启了 **107 个 `CONFIG_ARCH_*`**（含 Apple/Exynos/Mediatek/Allwinner/Broadcom/Rockchip/Renesas 等），导致全量 LLVM 编译需要 ~40 分钟；后续精简非 `ARCH_QCOM` 平台可压到 **4–6 分钟**。

### 9.2 GitHub Actions Run #8（进行中）
- **Run ID**：`50788065720`（commit `b1a7fc6`，多余的 `50787989233` 已取消）
- **URL**：https://github.com/1736608552/nokia81-mainline-6.18-fnos/actions/runs/50788065720
- **已验证 `Configure kernel` 输出**：`CONFIG_DRM=y`、`CONFIG_DRM_KMS_HELPER=y`、`CONFIG_DRM_CLIENT_LIB=y`、`CONFIG_DRM_SYSFB_HELPER=y`、`CONFIG_DRM_GEM_SHMEM_HELPER=y`、`CONFIG_DRM_SIMPLEDRM=y`、`CONFIG_FRAMEBUFFER_CONSOLE=y`、`CONFIG_ARM64_VA_BITS_48=y`、`CONFIG_USB_F_ACM=y`、`CONFIG_USB_CONFIGFS_ACM=y`、`CONFIG_USB_F_RNDIS=y`、`CONFIG_USB_CONFIGFS_RNDIS=y`、`CONFIG_EFI` 已关闭。
- **内置 8 条彩色进度条（`0x9c000000`，每条高 `~53px`、间隔 `~7px`）**：
  - 条 0 **白**：`head.S` `preserve_boot_args` 后（白底/刘海区）
  - 条 1 **红**：`head.S` `init_kernel_el` 后
  - 条 2 **橙**：`start_kernel()` `setup_arch()` 后
  - 条 3 **黄**：`start_kernel()` `mm_core_init()` 后
  - 条 4 **绿**：`start_kernel()` `init_IRQ()` 后
  - 条 5 **青**：`start_kernel()` `time_init()` 后
  - 条 6 **蓝**：`start_kernel()` `console_init()` 后
  - 条 7 **品红**：`kernel_init_freeable()` `do_basic_setup()` 后（`ramoops` + `simpledrm` 均已注册）

---

## 十、完整刷机、测试与救砖方法（可复现操作手册）

> [!CAUTION]
> **操作前必读安全铁律（违反可能变砖）：**
> 1. **绝对不要**运行 `bootctl set-active-boot-slot` 或 `fastboot --set-active`（熔断 ABL 会触发 `Device Error` 砖）。
> 2. **固定停留在 `slot _b`**，不要动 `slot _a`。
> 3. **保持 `dtbo_b` 为 100% 原厂 `dtbo_b_live.img`**（任何修改 `entry[13]` 的尝试都会被 ABL 拒收）。
> 4. **不要**擦除 `userdata`（禁止 `-w`），不要碰 `abl` / `xbl` / `tz` / `aop` / `hyp` / `keymaster` / `persist`，不要重新上锁 BL。
> 5. **始终用 `fastboot reboot`**（不要用 `fastboot continue`，后者在 PNX ABL 上会卡在 `Resuming boot` 并打印 `Press any key to shutdown`）。
> 6. 查询 `fastboot getvar all` 时必须重定向到文件，禁止管道接 `Select-Object -First`（会卡死 Fastboot USB）。

### 10.1 环境与备份
- 使用 **platform-tools r34 (`34.0.5`)**（避开 `37.0.3` 的 `fetch:super` 干扰）。
- 在 LineageOS (`adb root`) 下预先备份当前健康槽位：
  ```sh
  adb root
  adb shell "dd if=/dev/block/bootdevice/by-name/boot_b of=/data/local/tmp/boot_b_live.img bs=4M"
  adb shell "dd if=/dev/block/bootdevice/by-name/dtbo_b of=/data/local/tmp/dtbo_b_live.img bs=4M"
  adb pull /data/local/tmp/boot_b_live.img ./backup/
  adb pull /data/local/tmp/dtbo_b_live.img ./backup/
  ```
- 核对槽位：`adb shell getprop ro.boot.slot_suffix` 必须输出 `_b`。

### 10.2 生成兼容原厂 `dtbo_b` 的主线启动镜像
1. 从 GitHub Actions 下载产物 `nokia81-mainline-6.18.5-pnx-fnos.zip` 并解压得到 `Image.gz`、`sdm710-nokia-pnx.dtb`、`config-6.18.5-pnx-fnos`、`modules-6.18.5-pnx-fnos.tar.gz`。
2. 注入 `/pnx-dtbo-sink/` 与 `/__symbols__`（让 100% 原厂 `dtbo_b` 零报错把 94 个 Android 4.9 `fragment` 导流进空节点，不碰 `/soc@0/`）：
   ```powershell
   # Run #7（外置 simpledrm.ko 版）
   python tools/build_sink_dtb.py
   # Run #8（内置 DRM_SIMPLEDRM=y + 8 条彩条版）
   python tools/build_r8_sink_fb.py D:\fnos-arm\mainline-6.18.5-r8
   ```
3. 打包参数（已实机验证与 `4.9` 兼容）：
   - `header_version = 1`、`header_size = 1648`、`page_size = 4096`
   - `kernel_addr = 0x8000`、`ramdisk_addr = 0x4000000`、`tags_addr = 0x100`
   - `os_version = 0x1e0001ac`、`name = ""`（**不需要 `AVBf` 尾部，也不需要补齐 64 MiB**）
   - 推荐调试 `cmdline`：
     - 查崩溃位置用 `panic=0`（停在现场彩条/文字）
     - 捞 `ramoops` 日志用 `panic=10`（自动热重启，不清空 DRAM）
     ```text
     clk_ignore_unused arm64.nompam console=tty0 rootwait rw init=/init loglevel=8 ignore_loglevel panic=0
     ```

### 10.3 刷入 `boot_b` 并测试（只动 `boot_b`！）
```powershell
adb reboot bootloader
# 确认进入 Fastboot 且在 b 槽
fastboot devices
fastboot getvar current-slot
fastboot getvar battery-voltage

# 只刷 boot_b（严禁刷/擦 dtbo_b！）
fastboot flash boot_b D:\fnos-arm\fnos-mainline-6.18.5-r8-sink-fb.img
fastboot reboot
```
- 启动时序：
  - `t=0..10s`：ABL 阶段（`fastboot devices` 显示 `PNXGAM48A1106661`）
  - `t=15s`：交接给 Linux 内核（`fastboot devices` 变空）
  - 若 `init` 成功：屏幕输出 `[PNX-R8] NOKIA 8.1 MAINLINE LINUX 6.18.5 ALIVE!`；Windows 枚举出 `VID_1D6B&PID_0104`（RNDIS `172.16.42.1` + ACM `/dev/ttyGS0`）
  - 若早期崩溃：看屏幕停在哪一条彩条（白/红/橙/黄/绿/青/蓝/品红）

### 10.4 无损捞 `pstore` 日志 & 恢复安卓 15
- **切忌长按「音量下 + 电源」15 秒冷重启**（会清空 DRAM `0xaf800000` 里的 `ramoops`！）。
- 若镜像带 `panic=10`，会每 ~20–30 秒热重启回 Fastboot，趁窗口抓回来并直接刷回原厂 `boot_b_live.img`：
  ```powershell
  fastboot flash boot_b .\backup\boot_b_live.img
  fastboot reboot
  # 等进安卓后拉取崩溃日志
  adb wait-for-device
  adb root
  adb shell "ls -la /sys/fs/pstore"
  adb pull /sys/fs/pstore .\pstore_dump\
  adb shell "dmesg | grep -iE 'pstore|ramoops|persistent_ram'"
  ```
- 若镜像带 `panic=0` 停在屏幕上，手动长按 **「音量下 + 电源」** 进 Fastboot 后同样执行 `fastboot flash boot_b .\backup\boot_b_live.img && fastboot reboot` 即可秒回安卓 15，数据零丢失。

### 10.5 极端情况（`Device Error` 砖）救砖记录
- 此前因误触 `bootctl set-active-boot-slot` 触发熔断 ABL `Device Error` 时，是通过 **OSTRemote 2**（`DragToFlash.cmd` + 官方底包 `PNX-430E-0-00WW-B01.mlf`）完整重刷官方固件后恢复，再刷回 LineageOS `22.2-20261219`（`slot _b`）救回来的。遵循 10.1 铁律即可完全避免再次发生。
