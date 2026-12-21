# Nokia 8.1 (`PNX_sprout` / SDM710) Linux 6.18.5 主线内核移植包

> [!IMPORTANT]
> **AI / 开发者接手请先读 [AI_HANDOFF.md](AI_HANDOFF.md)**（包含完整真机硬件证据、熔断 ABL 安全铁律、`/pnx-dtbo-sink/` 突破方案、Run #7 状态与下一步指令）以及 [docs/verification-journal.md](docs/verification-journal.md)。

> [!CAUTION]
> **仅用于实验性主线 Linux / fnOS 探索，不可直接刷入替代 Android 15 (LineageOS 22.2) 内核！**
> 主线 Linux 6.18.5 不兼容 Android 15 的 vendor HAL 与闭源驱动。真机测试前请先备份原厂 `boot_a`、`boot_b`、`dtbo_a`、`dtbo_b`；**保持 `dtbo_b` 100% 原厂不动，绝不调用 `bootctl set-active-boot-slot`，始终用 `fastboot reboot` 而非 `fastboot continue`。**

## 1. 基线与文件清单
- **上游 6.x 基线**：`https://github.com/ellyq/sdm710-mainline.git`（`on-stable`，**Linux `6.18.5`**）
- **下游 4.9 参考**：`https://github.com/jh46/android_kernel_nokia_sdm710.git`（`lineage-22.2`，`arch/arm64/boot/dts/fih/pnx/`）
- **本目录文件**：
  - `sdm710-nokia-pnx.dts`：Nokia 8.1 (`PNX PVT CN`) 全功能实验设备树
  - `panel-nokia-pnx-hx83112.c`：基于 Linux `6.18.5` `devm_drm_panel_alloc` + `mipi_dsi_multi_context` API 的 CTC `HX83112` FHD+ (`1080×2246`) DSI 面板驱动
  - `pnx-fnos.config`：基于 `defconfig sdm670.config` 的飞牛/NAS/Docker/全外设配置片段
  - `extract-firmware.sh`：通过 ADB (`su`) 从真机无损提取并合并 `.mdt + .bXX` → `.mbn` 固件
  - `build-pnx-6.18.yml`：GitHub Actions 云端编译工作流（自动注入面板驱动与 DTS，输出 `Image.gz-dtb`、`Image.gz`、`sdm710-nokia-pnx.dtb`、`modules-6.18.5-pnx-fnos.tar.gz`）

## 2. 硬件适配状态矩阵（源码 + 真机实测核实）

### 已修复并启用（全部对照真机电源轨/引脚与 `6.18.5` 上游源码）
| 子系统 | 关键配置 / 实测证据 |
|---|---|
| 早期控制台 | `simple-framebuffer@9c000000` (`1080×2246`, `a8r8g8b8`) |
| 原生显示 + 背光 | `panel-nokia-pnx-hx83112.c` (`ctc,hx83112-pnx`)、`mdss_dsi0` `vdda = vreg_l1a_1p225` (1.2V 实锤)、`phy vdds = vreg_l1b_0p925`、`vddio = vreg_l6b_3p3`、`reset = tlmm 21`、`pm660l_wled` (2 串, 20mA)；LAB/IBB 继承 UEFI |
| 触控 | `himax,hx83112b` (`i2c9 @ 0x48`, `irq = gpio125`, `rst = gpio99`, `1080×2246`) |
| 存储 | eMMC `sdhc_1` (`qcom,ddr-config = <0xc3040873>`) + MicroSD `sdhc_2` (`cd = gpio96`) |
| USB | `usb_1` / `dwc3@a600000` (`high-speed`, USB 2.0 peripheral) |
| 按键 & 霍尔 | Power=`pon_pwrkey`、Vol Up=`pon_resin`、Vol Down=`pm660l_gpios 7`、Hall `ah1902`=`tlmm 124` (`SW_LID`, `vreg_l13a_1p8`) |
| Wi-Fi & 蓝牙 | WCN3990 (`wifi` + `uart6` `qcom,wcn3990-bt`)，4 路供电与真机完全一致 |
| 远核与硬件加速 | `adsp_pas`、`cdsp_pas`、`mss_pil`、`venus`、`gpu` (+ `a615_zap.mbn`)、`ipa`（真机固件全部齐全） |
| 音频（内部 + 外置功放） | `qcom,sdm660-internal-sndcard` + `pm660l_codec`（实测 `mbhc` 阈值 `<100 230 380...>`、`vdd-micbias = vreg_bob`）+ `lpass_codec` + **从 `4.9` 前向移植的 `tas2557/` (`i2c7 @ 0x4c`, `PNX_TAS2557.bin`, 已接通 `TERTIARY_MI2S_RX` `gpio75..78` 与 `sdm660-internal.c`)** |
| 后置主摄 | `sony,imx363` (`cci_i2c0 @ 0x1a`, `camss_port1`, `MCLK3 gpio16`, `rst gpio30`, `vana gpio11`, `vdig gpio25`, `vio vreg_l11a_1p8`) |
| 崩溃日志 | `ramoops@af800000` (2 MiB, `pstore`) |
| fnOS / Docker | `PSI`, `IPC_NS`, `MEMCG`, `CGROUPS`, `BTRFS`, `XFS`, `OVERLAY_FS`, `NFSD`, `CIFS`, `DM_CRYPT`, `MD_RAID`, `WIREGUARD`, `BPF_SYSCALL` |

### 确实无法在 `6.18.5` 主线启用（保留禁用及确凿证据）
| 子系统 | 原因（已查证） |
|---|---|
| `uart12` (`serial@a9000`) | 调试串口，Nokia 8.1 商用机未引出针脚；默认引脚 `gpio92`/`gpio96` 与 MicroSD 卡检测 `gpio96` 及 `camera_vdig_ldo2` (`gpio92`) 物理冲突 |
| 指纹 `gf3258` | `4.9` 源码 `gf_spi.c` 仅是 SPI/IRQ 薄壳；采集与比对锁在闭源 Android HAL + TrustZone TA 里 |
| 副摄 `s5k3l6` / 前摄 `s5k3t1` | 主线无驱动；寄存器序列位于闭源库 `com.qti.sensor.{s5k3l6,s5k3t1sp}.so` |

## 3. 提取真机固件 & 编译步骤
1. **提取真机固件**（无损只读，合成主线 `.mbn`）：
   ```bash
   chmod +x extract-firmware.sh
   ./extract-firmware.sh PNXGAM48A1106661 ./firmware
   ```
   将 `./firmware/*` 放入主线 rootfs 的 `/lib/firmware/`。*(已包含 `*.jsn`、`qdsp6m.qdb`、全部 `bdwlan.*`、`wlan_mac.bin`、WCN3990 蓝牙 `crbtfw*.tlv` / `crnv*.bin` 与 `Himax_firmware_CTC.bin`；`ath10k` 若需 `firmware-5.bin` / `board-2.bin` 可配合 `linux-firmware`。)*
2. **上传 GitHub Actions 编译**：
   ```text
   .github/workflows/build-pnx-6.18.yml
   sdm710-nokia-pnx.dts
   panel-nokia-pnx-hx83112.c
   pnx-fnos.config
   extract-firmware.sh
   README.md
   ```
   推送至 `main` 或手动触发 `workflow_dispatch`，下载产物 `nokia81-mainline-6.18.5-pnx-fnos`。
3. **备份与安全试启动**：
   ```sh
   dd if=/dev/block/bootdevice/by-name/boot_a of=/data/local/tmp/boot_a.img
   dd if=/dev/block/bootdevice/by-name/dtbo_a of=/data/local/tmp/dtbo_a.img
   fastboot boot linux-pnx-boot.img
   ```
   *(若启动失败重启回 Android 后可检查 `/sys/fs/pstore/` 读取 `ramoops` 崩溃日志。)*
