"""Stage the A83 test camera provider and its private legacy linker namespace."""

from csv import DictReader
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import re
import tarfile


BACKUPS = Path(__file__).resolve().parents[3] / "a83-device-backup"
LEGACY = BACKUPS / "2026-11-25-268-los16-camera-legacy"
STOCK = BACKUPS / "2026-11-25-267-los16-camera-stock"
PROVIDER_DIRECTORY = "/vendor/bin/hw"
PIE_CONFIG_SHA256 = "afe44e762357495b48e010dfd985dcd462c2f19defb49922ce4e3a1046ba7cbe"


def camera_linker_config(config):
    vendor_section = re.search(r"(?ms)^\[vendor\]\n.*?(?=^\[|\Z)", config)
    if vendor_section is None:
        raise ValueError("linker config has no vendor section")
    body = vendor_section[0].rstrip()
    line = next((item for item in body.splitlines()
                 if item in ("additional.namespaces = system,vndk",
                             "additional.namespaces = runtime,system,vndk")), None)
    if line is None or body.count(line) != 1:
        raise ValueError("unexpected vendor namespaces")
    body = body.replace(line, line + ",a83_camera")
    if line == "additional.namespaces = runtime,system,vndk":
        system_link = "namespace.default.link.system.shared_libs += "
        if body.count(system_link) != 1:
            raise ValueError("unexpected Android 10 system namespace link")
        body = body.replace(system_link, system_link + "libdl_android.so:")
    return f"""dir.vendor = {PROVIDER_DIRECTORY}
{body}

namespace.a83_camera.isolated = true
namespace.a83_camera.visible = true
namespace.a83_camera.search.paths = /vendor/${{LIB}}/a83_camera
namespace.a83_camera.permitted.paths = /vendor/${{LIB}}/a83_camera
namespace.a83_camera.links = system,default
namespace.a83_camera.link.system.shared_libs = libc.so:libm.so:libdl.so:liblog.so:libselinux.so:libpcre2.so
namespace.a83_camera.link.default.shared_libs = gralloc.mt6763.so:libgralloc_extra.so
"""


def stage(source, factory_vendor):
    vendor = source / "vendor/oppo/a83_17101"
    device = source / "device/oppo/a83_17101"
    config = source / "out/target/product/a83_17101/system/etc/ld.config.28.txt"
    if sha256(config.read_bytes()).hexdigest() != PIE_CONFIG_SHA256:
        raise ValueError("linker config does not match the A83 LOS system image")
    link_path = vendor / "ld.config.a83-camera.txt"
    link_path.write_text(camera_linker_config(config.read_text()))
    init_path = vendor / "init.a83-camera.rc"
    init_path.write_text("on post-fs\n    setprop debug.camera.force_device 3\n")
    copies = [
        f"{link_path.relative_to(source)}:vendor/etc/{link_path.name}",
        f"{init_path.relative_to(source)}:vendor/etc/init/{init_path.name}",
    ]
    copies.extend(stage_legacy_libraries(source, factory_vendor))
    (vendor / "camera.mk").write_text(
        "PRODUCT_PACKAGES += android.hardware.camera.provider@2.4-service_64 "
        "android.hardware.camera.provider@2.4-impl liba83alloc\n"
        "PRODUCT_COPY_FILES += " + " \\\n    ".join(copies) + "\n"
    )
    manifest = device / "manifest.camera.xml"
    with (device / "BoardConfig.mk").open("a") as board:
        board.write(f"\nDEVICE_MANIFEST_FILE += {manifest.relative_to(source)}\n")
        board.write("BOARD_KERNEL_CMDLINE += a83_camera_legacy64=1\n")


def stage_legacy_libraries(source, factory_vendor):
    vendor = source / "vendor/oppo/a83_17101"
    copies = []
    with TemporaryDirectory() as work:
        roots = {"a40-vendor": factory_vendor / "lib64"}
        for origin, archive in (
            ("a40-system", STOCK / "a40-camera-system.tar.gz"),
            ("a40-ota", LEGACY / "a40-camera-extra.tar.gz"),
        ):
            dest = Path(work) / origin
            with tarfile.open(archive, "r:gz") as inputs:
                inputs.extractall(dest, filter="data")
            roots[origin] = dest / "lib64"
        with (LEGACY / "legacy-closure.tsv").open() as manifest:
            records = [(row["library"], row["source"], row["sha256"])
                       for row in DictReader(manifest, delimiter="\t")]
        plugins = Path(__file__).resolve().parents[2] / "los16/camera-dynamic.sha256"
        for line in plugins.read_text().splitlines():
            digest, name = line.split()
            records.append((name, "a40-vendor", digest))
        for name, origin, digest in records:
            if origin == "pie" or name in ("libselinux.so", "libgralloc_extra.so"):
                continue
            if not re.fullmatch(r"(hw/)?[A-Za-z0-9_.@+-]+\.so", name):
                raise ValueError(f"invalid camera library path: {name}")
            data = (roots[origin] / name).read_bytes()
            if sha256(data).hexdigest() != digest:
                raise ValueError(f"camera blob SHA-256 mismatch: {name}")
            if name == "libui.so":
                # Adapt the legacy loader to the same Gralloc used by Pie.
                # Keep the old ELF's packed relocations at their original offsets.
                for old, new in ((b"libhardware.so\0", b"liba83alloc.so\0"),
                                 (b"hw_get_module\0", b"a83_get_alloc\0")):
                    if len(old) != len(new) or data.count(old) != 1:
                        raise ValueError(f"unexpected A.40 {name} string: {old!r}")
                    data = data.replace(old, new)
            if name == "libui_ext.so":
                # Resolve the A.40 GraphicBufferExtra singleton from the compatibility library.
                old = b"libhardware.so\0"
                if data.count(old) != 1:
                    raise ValueError("unexpected A.40 libui_ext hardware dependency")
                data = data.replace(old, b"liba83alloc.so\0")
            dest = vendor / "camera-legacy" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            copies.append(f"{dest.relative_to(source)}:vendor/lib64/a83_camera/{name}")
    return copies
