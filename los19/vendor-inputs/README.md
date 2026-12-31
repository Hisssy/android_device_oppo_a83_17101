# LOS 19.1 原始厂商文件

仓库只保存清单、适配源码和校验值。自行取得有权使用的固件，离线运行提取器。不要提交固件、缓存、签名密钥或从手机读出的 NVRAM、校准值、地址和账号信息。发布 ROM 前需另行确认再分发权限。

## 输入与版本

[版本锁](sources.json)记录固件版本和 Volla 下载地址。Volla 按所用分区的压缩流与传输表逐个检查 SHA-256。OPPO 原包摘要用于人工识别，提取器只读已解包的目录或普通可读 ZIP。[文件锁](blobs.lock)每行依次为原始 SHA-256、供体内路径、适配键，使用 Tab 分隔。无论输入格式，最终都要校验每个原文件。

| 供体 | 读取内容 | 唯一文件数 |
| --- | --- | ---: |
| OPPO M6763C A.40 | system/vendor、system/lib64 等和 boot.img 中的 fuelgauged_static | 218 |
| Volla 9 20201019 | vendor 和 system 中的 ImsService.apk、boot-mediatek-common.vdex | 48 |
| Volla 12.1 20260908 | vendor 中的图形、音频、Wi-Fi、视频、AGPS 等 | 225 |

共 491 个原始文件，492 条适配记录。OPPO 的 libprotobuf-cpp-lite.so 同时用于相机和 TEE。

在设备仓库根目录运行。需要 Python 3.11+、cpio、brotli、debugfs 和约 5 GiB 临时空间。提取器不会联网，也不会覆写已有目录。

```sh
export A83_VENDOR_INPUTS="$PWD/../proprietary_vendor_oppo_a83_17101"
los19/extract-files.py --oppo-a40 /path/to/a40 \
  --volla-pie /path/to/volla9.zip --volla-12 /path/to/volla12.zip \
  --output "$A83_VENDOR_INPUTS"
los19/extract-files.py --from-cache "$A83_VENDOR_INPUTS"
tools/a83/test-vendor-inputs.py
```

OPPO 目录支持 system/vendor 或独立的 vendor 子目录，另需 system 与 boot.img。也可按文件锁预先展开 vendor、system 和 ramdisk。Volla 可提供原版完整 OTA、仅含所需分区的 *.new.dat.br 和 *.transfer.list 的目录，或按锁展开的 vendor 和 system 目录。Pie system 镜像内从 /system 读取，VDEX 取 framework 下的实体文件。展开目录仅核验被使用文件，无法证明整包身份。缓存缺省放在仓库的同级目录，权限 0700。换版本请使用新路径，保留旧缓存以便回退。

## 从输入到产物

[稳定版清单](vendor-map.tsv)按 2026-12-30 #110 eMMC 集成版的 /system/vendor 相对路径列出来源、构建输入、适配键及内容摘要。软链接的 source 列为实际目标。源码模块来自 Kati 到 Soong 的构建边，列出直接生产模块或首个输入，完整依赖由源码清单和各模块构建文件决定。目录、标签和权限另由审计工具采集。

- 490 个供体输出中，424 个直接复制，66 个经过适配。准备脚本对每个产物检查路径与摘要。未启用 TEE 的 SD 构建会跳过相应输出。
- [补丁模块](../../tools/a83/blob_fixups)分别处理相机私有命名空间、RAW16 与 13 MP、音频依赖、GNSS、IMS、Trustonic 和平台兼容项。上层 *.sha256 中的音频摘要对应重建的中间层。
- System 的 A83ImsService 由 Pie APK 修改回调并更新资源 ID，classes2.dex 来自 Pie VDEX 的三个运营商类，classes3.dex 来自 los19/ims/compat。签名、ZIP 顺序与 DEX 内部表布局可变。[IMS 基准](ims-stable.json)核验资源原始字节与三个 DEX 的全部类反汇编，签名由打包流程单独验证。

## 回归

对解压后的集成版原始 ext4 使用对应的 OUT_DIR。比较时返回非零代表有差异，需逐项检查。不要自动用新结果覆盖审核基准。

```sh
tools/a83/audit-vendor.py stable.img --out "$OLD_OUT" --map old.tsv --save old.json
tools/a83/audit-vendor.py rebuilt.img --out "$OUT_DIR" --map new.tsv --save new.json --compare old.json
tools/a83/audit-ims.py rebuilt.img --los "$A83_LOS_SOURCE" --compare los19/vendor-inputs/ims-stable.json
```

升级供体时，将版本、原文件锁、受影响的适配逻辑与中间摘要一起更新。在临时分支单独重建并审核变化后再调整产物基准。用同一组功能检查覆盖启动、IMS 通话、相机、音频、无线和锁屏解锁。
