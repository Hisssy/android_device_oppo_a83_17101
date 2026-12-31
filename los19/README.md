# OPPO A83 (17101) · LineageOS 19.1

Android 12L，MT6763，Linux 4.9.337，Mali r20p0。设备树包含 eMMC 与 SD 卡配置。近期真机使用 #110 内核与 DTB，eMMC 版本将 vendor 集成在 system 内。

- [产品配置与 HAL](device/oppo/a83_17101) · [设备补丁顺序](device/oppo/a83_17101/patches/series) · [通用构建补丁](patches/series)
- [IMS 适配](ims) · [源码版本清单](a83-source.xml) · [Vendor 准备脚本](../tools/a83/prepare-los19.py)
- [4.9 内核仓库](https://github.com/Hisssy/android_kernel_oppo_a83/tree/a83/4.9.337)

## 构建输入

使用 [LineageOS 清单](https://github.com/LineageOS/android/tree/cbe1696822ac0165e00c64b89af3dc3190204893)及本目录锁定的各项目版本。宿主需要支持非特权用户命名空间与 OverlayFS。脚本使用独立 OUT_DIR 和临时挂载视图。主机兼容库、Python 2 和 patchelf 放在 toolchains/twrp-host 下。

先按[厂商输入说明](vendor-inputs/README.md)准备三份固件并校验缓存。使用 Python 3.11+。实测主机工具为 toolchains/twrp-host/bin 下的 patchelf 0.19.3 和 zip、python2/bin/python2、lib 下的 libncurses.so.5 和 libtinfo.so.5。内核使用 GCC 10.3.0 nolibc 的 aarch64-linux 和 arm-linux-gnueabi，目录见 [内核脚本](../tools/a83/build-kernel-4.9.sh)。请按宿主环境核对 OpenSSL 3 开发文件路径。打包还需要 e2fsprogs、simg2img、zstd、unzip、openssl。

## eMMC 集成版

从设备仓库根目录运行。LOS 源码使用本目录 a83-source.xml 锁定的版本。OUT_DIR 必须独立，首次构建先生成 framework-minus-apex，再重新准备 IMS。内核和私有输入无需使用以前构建的 boot、已处理的相机库或本地备份。

```sh
git clone -b a83/4.9.337 https://github.com/Hisssy/android_kernel_oppo_a83 kernel-4.9
git -C kernel-4.9 checkout 151136e6889a0c97693b1724f97e6734e510325e
A83_KERNEL49_TOOLCHAIN=gcc10 tools/a83/build-kernel-4.9.sh
export A83_LOS_SOURCE=/absolute/path/to/lineage-19.1
export OUT_DIR="$PWD/out/los19"
export A83_LOS_STORAGE=emmc A83_VENDOR_LAYOUT=integrated A83_BUILD_VARIANT=user
export A83_KERNEL_IMAGE="$PWD/out/a83-4.9/arch/arm64/boot/Image.gz-dtb"
tools/a83/build-los19.sh
```

可通过 A83_BUILD_JOBS 和 A83_KERNEL_JOBS 限制并发。可选 A83_SAR_BASELINE_BOOT 兼容已有 boot，显式设置 A83_KERNEL_IMAGE 优先。SD 调试请另设独立 OUT_DIR、A83_LOS_STORAGE=sd、A83_VENDOR_LAYOUT=partition 和 A83_SD_CID，值为测试卡的 32 位十六进制 CID。

## 签名与打包

使用自有签名密钥并保持上述环境变量。A83_KEYS 指向包含 releasekey、platform、media、shared、networkstack、osulogin、wifi-resources 和 connectivity-resources 的 .pk8 与 .x509.pem 的目录。设置 A83_SERIAL 和 A83_SD_CID 后签名检查也会搜索对应标识，避免测试信息混入发布包。

```sh
export A83_KEYS=/absolute/path/to/private-keys
tf="$OUT_DIR/target/product/a83_17101/obj/PACKAGING/target_files_intermediates"
tools/a83/sign-los19-emmc.sh "$tf"/*.zip "$PWD/out/a83-signed.zip"
```

确保通配符只匹配本次构建的一个 ZIP。集成版由打包脚本将 Vendor 合入 System。不要把构建目录中的独立 vendor.img 写入原厂分区。
