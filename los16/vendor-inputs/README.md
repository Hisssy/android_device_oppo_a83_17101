# Vendor 提取输入

`tools/a83/prepare-los16.py` 从本地解包目录按文件清单和 SHA-256 复制所需组件，并应用兼容改动。相机由 `prepare-los16-camera.py` 在独立链接命名空间准备。

| 来源 | 脚本读取的位置 |
| --- | --- |
| 初代 Volla Phone Android 9（2020-10-19） | 在 `out/a83/runs/2026-11-23-238-volla9/extracted` 放置解包后的 Vendor 根目录，包含 `bin/`、`lib/`、`lib64/` 等目录。Vendor 块镜像可以用 OTA 的 `vendor.new.dat.br` 和 `vendor.transfer.list` 重建。[Volla 官方 OTA](https://ota.volla.tech/volla-9.0-20201019-nightly-k63v2_64_bsp-signed.zip) |
| A83 原厂 ColorOS A.40（`M6763C_11.A.40_0400_202008211752`） | 在 `out/a83/runs/2026-11-23-239-a40-vendor/extracted/vendor` 放置原厂 `/system/vendor` 的提取件。保留原厂 boot 等输入，具体路径见准备脚本。 |
| 相机辅助库 | `../a83-device-backup/2026-11-25-267-los16-camera-stock/a40-camera-system.tar.gz` 和 `../a83-device-backup/2026-11-25-268-los16-camera-legacy/a40-camera-extra.tar.gz`。两个归档的库路径从 `lib64/` 起。 |
| Volla 系统侧 IMS / VT、A.40 IMS 和 Trustonic | 厂商文件在脚本列明的备份路径取用。精确的二进制身份见准备脚本及 [依赖清单](../)。 |

把本目录的 `legacy-closure.tsv` 放到 `../a83-device-backup/2026-11-25-268-los16-camera-legacy/`。本目录还提供从原厂 OTA 解析相机依赖闭包的 `resolve-camera.py` 和待提取的 `a40-camera-system.tsv`。旧版解析脚本按自身所在目录写出结果，使用时将它放到相机的 `legacy` 备份目录，并按脚本设置本地 OTA 路径和解包工具。

第一次打开相机构建选项前，把 `pie-ld.config.28.txt` 复制为 `out/los16/out/target/product/a83_17101/system/etc/ld.config.28.txt`。
