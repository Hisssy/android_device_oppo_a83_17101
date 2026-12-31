# OPPO A83 (17101) · LineageOS 19.1

Android 12L，MT6763，Linux 4.9.337，Mali r20p0。设备树包含 eMMC 与 SD 卡配置。近期真机使用 #110 内核与 DTB，eMMC 版本将 vendor 集成在 system 内。

- [产品配置与 HAL](device/oppo/a83_17101) · [设备补丁顺序](device/oppo/a83_17101/patches/series) · [通用构建补丁](patches/series)
- [IMS 适配](ims) · [源码版本清单](a83-source.xml) · [Vendor 准备脚本](../tools/a83/prepare-los19.py)
- [4.9 内核仓库](https://github.com/Hisssy/android_kernel_oppo_a83/tree/a83/4.9.337)

## 构建输入

使用 [LineageOS 清单](https://github.com/LineageOS/android/tree/cbe1696822ac0165e00c64b89af3dc3190204893)及本目录锁定的各项目版本。宿主需要支持非特权用户命名空间与 OverlayFS。脚本使用独立 OUT_DIR 和临时挂载视图。主机兼容库、Python 2 和 patchelf 放在 toolchains/twrp-host 下。

本仓库是设备源码快照。构建还需要自行准备 A.40、Volla 9 和 12.1 厂商文件、IMS 组件、相机依赖以及适配该机的基线 boot。各来源和本地归档布局见 prepare-los19.py 的 origins、backups 及 [相机准备脚本](../tools/a83/prepare-los19-camera.py)，文件摘要见本目录的 *.sha256 和 [相机插件清单](../los16/camera-dynamic.sha256)。基线 boot 提供内核和尾附 DTB，脚本不会自动编译内核。远端内核分支与 #110 实测工作树可能存在差异。签名私钥、刷机包及专有二进制均不随附。

## eMMC 构建示例

准备上述输入后，从仓库根目录运行：

```sh
A83_LOS_SOURCE=/absolute/path/to/lineage-19.1 \
OUT_DIR="$PWD/out/los19" A83_LOS_STORAGE=emmc \
A83_VENDOR_LAYOUT=integrated A83_BUILD_VARIANT=user \
A83_SAR_BASELINE_BOOT=/absolute/path/to/boot-r8-k110.img \
tools/a83/build-los19.sh
```

集成布局需要后续打包处理。请勿直接将单独生成的 vendor.img 写入原厂分区。SD 测试构建需另设 A83_SD_CID 为本人测试卡的 32 位十六进制 CID。使用电池日志主机工具时需提供 A83_SERIAL。
