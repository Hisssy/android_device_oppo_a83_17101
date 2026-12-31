"""Private A.40 camera namespace, RAW16 and 13 MP adaptations."""
from pathlib import Path
import runpy
import subprocess


def stage(source, vendor, base, entries, patchelf):
    copies = []
    for key, (path, _) in entries.items():
        if not key.startswith('camera/'):
            continue
        name = key.split('/', 1)[1]
        data = (base / path).read_bytes()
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
    patch_metastore = runpy.run_path(str(Path(__file__).resolve().parents[1] / ("patch-a40-camera-13mp.py")))
    metastore = vendor / "camera-legacy/libmtkcam_metastore.so"
    metastore.write_bytes(patch_metastore["patch"](metastore.read_bytes()))
    patch_raw16 = runpy.run_path(str(Path(__file__).resolve().parents[1] / ("patch-a40-camera-raw16-neon.py")))
    unpacker = vendor / "camera-legacy/libcamalgo.dngop.so"
    clang_bin = source / "prebuilts/clang/host/linux-x86/clang-r416183b1/bin"
    unpacker.write_bytes(patch_raw16["patch"](unpacker.read_bytes(), clang_bin))
    subprocess.run([
        patchelf, "--add-needed", "liba83camera_heap.so",
        vendor / "camera-legacy/libmedia.so",
    ], check=True)
    for target in (
        "hw/camera.mt6763.so",
        "libmtkcam_hwnode.so",
        "libcam.hal3a.v3.so",
        "libfeature_eis.so",
        "libmfllcore.so",
    ):
        subprocess.run([
            patchelf, "--add-needed", "liba83camera_sensor.so",
            vendor / "camera-legacy" / target,
        ], check=True)
    return copies
