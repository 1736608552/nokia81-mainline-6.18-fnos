// SPDX-License-Identifier: GPL-2.0-only
/*
 * DRM DSI panel driver for Nokia 8.1 (PNX_sprout) CTC HX83112 FHD+ video panel.
 *
 * Derived from downstream vendor device tree:
 *   arch/arm64/boot/dts/fih/pnx/dsi-panel-hx83112-ctc-fhd-video.dtsi
 *   arch/arm64/boot/dts/fih/pnx/display.dtsi
 *
 * NOTE: Downstream comments state LAB/IBB bias voltages are preconfigured by UEFI
 *       and inherited by the kernel; only vddio (pm660l_l6, 3.3V) and reset (gpio21)
 *       are managed here.
 */

#include <linux/delay.h>
#include <linux/gpio/consumer.h>
#include <linux/mod_devicetable.h>
#include <linux/module.h>
#include <linux/regulator/consumer.h>

#include <drm/drm_mipi_dsi.h>
#include <drm/drm_modes.h>
#include <drm/drm_panel.h>
#include <drm/drm_probe_helper.h>

struct pnx_hx83112_panel {
	struct drm_panel panel;
	struct mipi_dsi_device *dsi;
	struct regulator *vddio;
	struct gpio_desc *reset_gpio;
};

static inline struct pnx_hx83112_panel *to_pnx_hx83112(struct drm_panel *panel)
{
	return container_of(panel, struct pnx_hx83112_panel, panel);
}

/*
 * Downstream reset sequence: <1 5>, <0 5>, <1 50> (physical pin levels).
 * reset_gpio is declared GPIO_ACTIVE_LOW in DT, so logical 0 = physical HIGH
 * and logical 1 = physical LOW (asserted reset).
 */
static void pnx_hx83112_reset(struct pnx_hx83112_panel *ctx)
{
	gpiod_set_value_cansleep(ctx->reset_gpio, 0);
	usleep_range(5000, 6000);
	gpiod_set_value_cansleep(ctx->reset_gpio, 1);
	usleep_range(5000, 6000);
	gpiod_set_value_cansleep(ctx->reset_gpio, 0);
	msleep(50);
}

static int pnx_hx83112_on(struct pnx_hx83112_panel *ctx)
{
	struct mipi_dsi_multi_context dsi_ctx = { .dsi = ctx->dsi };

	mipi_dsi_dcs_exit_sleep_mode_multi(&dsi_ctx);
	mipi_dsi_msleep(&dsi_ctx, 120);
	mipi_dsi_dcs_set_display_on_multi(&dsi_ctx);
	mipi_dsi_msleep(&dsi_ctx, 20);

	return dsi_ctx.accum_err;
}

static int pnx_hx83112_off(struct pnx_hx83112_panel *ctx)
{
	struct mipi_dsi_multi_context dsi_ctx = { .dsi = ctx->dsi };

	ctx->dsi->mode_flags &= ~MIPI_DSI_MODE_LPM;
	mipi_dsi_dcs_set_display_off_multi(&dsi_ctx);
	mipi_dsi_msleep(&dsi_ctx, 20);
	mipi_dsi_dcs_enter_sleep_mode_multi(&dsi_ctx);
	mipi_dsi_msleep(&dsi_ctx, 120);
	ctx->dsi->mode_flags |= MIPI_DSI_MODE_LPM;

	return dsi_ctx.accum_err;
}

static int pnx_hx83112_prepare(struct drm_panel *panel)
{
	struct pnx_hx83112_panel *ctx = to_pnx_hx83112(panel);
	struct device *dev = &ctx->dsi->dev;
	int ret;

	ret = regulator_enable(ctx->vddio);
	if (ret < 0) {
		dev_err(dev, "Failed to enable vddio: %d\n", ret);
		return ret;
	}

	usleep_range(1000, 2000);
	pnx_hx83112_reset(ctx);

	ret = pnx_hx83112_on(ctx);
	if (ret < 0) {
		dev_err(dev, "Failed to initialize panel: %d\n", ret);
		gpiod_set_value_cansleep(ctx->reset_gpio, 1);
		regulator_disable(ctx->vddio);
		return ret;
	}

	return 0;
}

static int pnx_hx83112_unprepare(struct drm_panel *panel)
{
	struct pnx_hx83112_panel *ctx = to_pnx_hx83112(panel);
	struct device *dev = &ctx->dsi->dev;
	int ret;

	ret = pnx_hx83112_off(ctx);
	if (ret < 0)
		dev_err(dev, "Failed to turn off panel: %d\n", ret);

	gpiod_set_value_cansleep(ctx->reset_gpio, 1);
	regulator_disable(ctx->vddio);

	return 0;
}

/*
 * Timings from dsi-panel-hx83112-ctc-fhd-video.dtsi:
 *   1080x2246 @ 60Hz, hfp=48, hsync=12, hbp=16, vfp=32, vsync=5, vbp=5
 */
static const struct drm_display_mode pnx_hx83112_mode = {
	.clock = (1080 + 48 + 12 + 16) * (2246 + 32 + 5 + 5) * 60 / 1000,
	.hdisplay = 1080,
	.hsync_start = 1080 + 48,
	.hsync_end = 1080 + 48 + 12,
	.htotal = 1080 + 48 + 12 + 16,
	.vdisplay = 2246,
	.vsync_start = 2246 + 32,
	.vsync_end = 2246 + 32 + 5,
	.vtotal = 2246 + 32 + 5 + 5,
	.width_mm = 68,
	.height_mm = 142,
	.type = DRM_MODE_TYPE_DRIVER,
};

static int pnx_hx83112_get_modes(struct drm_panel *panel,
				 struct drm_connector *connector)
{
	return drm_connector_helper_get_modes_fixed(connector, &pnx_hx83112_mode);
}

static const struct drm_panel_funcs pnx_hx83112_panel_funcs = {
	.prepare = pnx_hx83112_prepare,
	.unprepare = pnx_hx83112_unprepare,
	.get_modes = pnx_hx83112_get_modes,
};

static int pnx_hx83112_probe(struct mipi_dsi_device *dsi)
{
	struct device *dev = &dsi->dev;
	struct pnx_hx83112_panel *ctx;
	int ret;

	ctx = devm_drm_panel_alloc(dev, struct pnx_hx83112_panel, panel,
				   &pnx_hx83112_panel_funcs,
				   DRM_MODE_CONNECTOR_DSI);
	if (IS_ERR(ctx))
		return PTR_ERR(ctx);

	ctx->vddio = devm_regulator_get(dev, "vddio");
	if (IS_ERR(ctx->vddio))
		return dev_err_probe(dev, PTR_ERR(ctx->vddio),
				     "Failed to get vddio regulator\n");

	ctx->reset_gpio = devm_gpiod_get(dev, "reset", GPIOD_OUT_LOW);
	if (IS_ERR(ctx->reset_gpio))
		return dev_err_probe(dev, PTR_ERR(ctx->reset_gpio),
				     "Failed to get reset-gpios\n");

	ctx->dsi = dsi;
	mipi_dsi_set_drvdata(dsi, ctx);

	dsi->lanes = 4;
	dsi->format = MIPI_DSI_FMT_RGB888;
	dsi->mode_flags = MIPI_DSI_MODE_VIDEO | MIPI_DSI_MODE_VIDEO_BURST |
			  MIPI_DSI_MODE_LPM;

	ctx->panel.prepare_prev_first = true;

	ret = drm_panel_of_backlight(&ctx->panel);
	if (ret)
		return dev_err_probe(dev, ret, "Failed to get backlight\n");

	drm_panel_add(&ctx->panel);

	ret = mipi_dsi_attach(dsi);
	if (ret < 0) {
		drm_panel_remove(&ctx->panel);
		return dev_err_probe(dev, ret, "Failed to attach to DSI host\n");
	}

	return 0;
}

static void pnx_hx83112_remove(struct mipi_dsi_device *dsi)
{
	struct pnx_hx83112_panel *ctx = mipi_dsi_get_drvdata(dsi);
	int ret;

	ret = mipi_dsi_detach(dsi);
	if (ret < 0)
		dev_err(&dsi->dev, "Failed to detach from DSI host: %d\n", ret);

	drm_panel_remove(&ctx->panel);
}

static const struct of_device_id pnx_hx83112_of_match[] = {
	{ .compatible = "ctc,hx83112-pnx" },
	{ /* sentinel */ }
};
MODULE_DEVICE_TABLE(of, pnx_hx83112_of_match);

static struct mipi_dsi_driver pnx_hx83112_driver = {
	.probe = pnx_hx83112_probe,
	.remove = pnx_hx83112_remove,
	.driver = {
		.name = "panel-nokia-pnx-hx83112",
		.of_match_table = pnx_hx83112_of_match,
	},
};
module_mipi_dsi_driver(pnx_hx83112_driver);

MODULE_DESCRIPTION("DRM driver for Nokia 8.1 (PNX) CTC HX83112 FHD+ DSI panel");
MODULE_LICENSE("GPL");
