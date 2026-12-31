# OPPO A83 (17101)

- [LineageOS 19.1 · Android 12L · Linux 4.9.337](los19/README.md) · [设备树](los19/device/oppo/a83_17101)
- [LineageOS 16 · Android 9 · Linux 4.4.302](los16/device/oppo/a83_17101)

## LineageOS 16

OPPO A83 的 Android 9 设备配置、Vendor 提取与适配脚本、框架补丁及构建依赖清单。最后一次归档构建为 `16.0-20261128-UNOFFICIAL-a83_17101`，使用 eMMC system-as-root。

- [设备配置](los16/device/oppo/a83_17101) · [上游源码补丁](los16/patches)
- [Android 9 源码锁定清单](los16/a83-source.xml) · [Vendor 输入](los16/vendor-inputs/README.md)
- [设备构建脚本](tools/a83/build-los16.sh) · [Vendor 准备脚本](tools/a83/prepare-los16.py)

## 源码及内核

用 [LineageOS 16.0 上游清单](https://github.com/LineageOS/android/tree/e56f933c20b428410d1c53f41e6c0986880cb362)初始化 Android 源码目录 `out/los16`。清单仓库须检出 `e56f933c20b428410d1c53f41e6c0986880cb362`。按 `los16/a83-source.xml` 的锁定版本同步各项目。构建脚本会比较 `repo manifest -r` 与锁定清单。ARM64 WebView 由该项目的 Git LFS 获取，预期 SHA-256 为 `446ead71292578830d99e690fd8dded73bc63d85df80f0cfba37762ccb330326`。

将 [A83 内核仓库](https://github.com/Hisssy/android_kernel_oppo_a83) 克隆到 `kernel/`，使用分支 `a83/4.4.302-rebased`。最后一次归档采用内核提交 `a7679d399836c6c4d0ed75ae8878f05fbfdeb3c9`，使用 Mali Bifrost r14p0。将输出的独立 `Image.gz` 路径传给 `A83_LOS_KERNEL`。脚本调用的 Repo、Python 2 主机工具和 patchelf 见 `tools/a83/build-los16.sh` 和 `tools/a83/prepare-los16.py`。

## 构建 eMMC SAR 镜像

准备 [Vendor 输入](los16/vendor-inputs/README.md)后，从仓库根目录运行：

```sh
A83_LOS_SYSTEM_AS_ROOT=1 A83_LOS_STORAGE=emmc \
A83_LOS_IMS=1 A83_LOS_IMCB=1 A83_LOS_IMCB_SOURCE=a40 A83_LOS_VT=1 \
A83_LOS_GATEKEEPER=1 A83_LOS_KEYMASTER=1 A83_LOS_CAMERA=1 A83_LOS_HW_AVC=1 \
A83_LOS_KERNEL=/absolute/path/to/Image.gz \
A83_SAR_BASELINE_BOOT=/absolute/path/to/boot-bq24196.img \
tools/a83/build-los16.sh
```

完整系统镜像、厂商二进制、设备备份和编译缓存由构建者在本地准备。
