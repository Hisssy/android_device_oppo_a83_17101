"""Build the IMS compatibility DEX from original Pie VDEX and LOS sources."""
from hashlib import sha1, sha256
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
import zlib


def operator_dex(source, vdex):
    tools = source / "prebuilts/extract-tools/linux-x86/bin"
    java = source / "prebuilts/jdk/jdk11/linux-x86/bin/java"
    smali = source / "prebuilts/extract-tools/common/smali"
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        shutil.copyfile(vdex, work / "ims.vdex")
        def run(*args):
            subprocess.run(args, cwd=work, check=True)
        run(tools / "vdexExtractor", "-i", "ims.vdex")
        run(tools / "compact_dex_converter", "ims_classes.cdex")
        run(java, "-jar", smali / "baksmali.jar", "d", "--debug-info", "false",
            "ims_classes.cdex.new", "-o", "asm")
        classes = work / "classes"
        classes.mkdir()
        for name in ("", "$OperatorInfo", "$OperatorFactoryInfo"):
            shutil.copy(work / "asm/com/mediatek/common/util" /
                        f"OperatorCustomizationFactoryLoader{name}.smali", classes)
        run(java, "-jar", smali / "smali.jar", "a", "-j", "1", "-a", "28", "classes", "-o", "operator.dex")
        dex = (work / "operator.dex").read_bytes()
        if sha256(dex).hexdigest() != "0ce349c0f2e0d58ffde14e21b77b0b0a9b46a7ef128c162475d2a3edf15b6a61":
            raise ValueError("unexpected operator DEX")
        return dex


def adapt_ims_callbacks(source, scratch, dex):
    java = source / "prebuilts/jdk/jdk11/linux-x86/bin/java"
    smali = source / "prebuilts/extract-tools/common/smali"
    dex_path = scratch / "ims-base.dex"
    dex_path.write_bytes(dex)
    assembly = scratch / "ims-smali"
    subprocess.run([java, "-jar", smali / "baksmali.jar", "d", dex_path, "-o", assembly],
                   check=True)
    plugin = assembly / "com/mediatek/ims/plugin/impl/ImsManagerOemPluginBase.smali"
    text = plugin.read_text()
    old = ("invoke-static {p1, p2, p3}, Lcom/android/ims/ImsManager;"
           "->updateImsServiceConfig(Landroid/content/Context;IZ)V")
    # The Android 12L instance method reevaluates the current IMS capabilities.
    new = ("invoke-static {p1, p2}, Lcom/android/ims/ImsManager;"
           "->getInstance(Landroid/content/Context;I)Lcom/android/ims/ImsManager;\n"
           "    move-result-object p1\n"
           "    invoke-virtual {p1}, Lcom/android/ims/ImsManager;->updateImsServiceConfig()V")
    if text.count(old) != 1:
        raise ValueError("unexpected legacy ImsManager update callback")
    plugin.write_text(text.replace(old, new, 1))
    suppserv = assembly / "com/mediatek/ims/MtkSuppServExt.smali"
    text = suppserv.read_text()
    for kind, result, target in (
        ("get", "Ljava/lang/String;", "getPreviousSubId"),
        ("set", "V", "savePreviousSubId"),
    ):
        old = (f"invoke-static {{v0, v1, v2}}, Landroid/telephony/TelephonyManager;"
               f"->{kind}TelephonyProperty(ILjava/lang/String;Ljava/lang/String;){result}")
        new = ("iget-object v1, p0, Lcom/mediatek/ims/MtkSuppServExt;->mContext:Landroid/content/Context;\n"
               "    invoke-static {v1, v0, v2}, Lcom/android/ims/A83SuppServStore;"
               f"->{target}(Landroid/content/Context;ILjava/lang/String;){result}")
        if kind == "get":
            new = old + "\n    move-result-object v2\n    " + new
        if text.count(old) != 1:
            raise ValueError(f"unexpected supplementary service {kind} callback")
        text = text.replace(old, new, 1)
    suppserv.write_text(text)
    subprocess.run([java, "-jar", smali / "smali.jar", "a", assembly, "-o", dex_path],
                   check=True)
    return dex_path.read_bytes()


def stage(source, vendor, overlay, output, base):
    components = base / "pie/system/priv-app/ImsService"
    operator = operator_dex(source, base / "pie/system/framework/boot-mediatek-common.vdex")
    ims = vendor / "ims"
    if ims.exists():
        shutil.rmtree(ims)
    shutil.copytree(overlay / "ims", ims)
    with tempfile.TemporaryDirectory() as scratch:
        scratch_dir = Path(scratch)
        compat_src = overlay / "ims/compat/com/android/ims"
        compat_classes = scratch_dir / "compat-classes"
        compat_classes.mkdir()
        framework_jar = output / "target/common/obj/JAVA_LIBRARIES/framework-minus-apex_intermediates/classes.jar"
        java = source / "prebuilts/jdk/jdk11/linux-x86/bin/java"
        javac = java.with_name("javac")
        sdk = source / "prebuilts/sdk/current/public/android.jar"
        subprocess.run([
            javac, "-source", "1.9", "-target", "1.9", "-cp", sdk,
            "-d", compat_classes, compat_src / "A83SuppServStore.java",
        ], check=True)
        if framework_jar.exists():
            subprocess.run([
                javac, "-source", "1.9", "-target", "1.9", "-cp", framework_jar,
                "-d", compat_classes, compat_src / "ImsServiceBase.java",
            ], check=True)
        class_files = sorted(compat_classes.rglob("*.class"))
        subprocess.run([
            java, "-cp", source / "prebuilts/r8/r8.jar", "com.android.tools.r8.D8",
            "--min-api", "28", "--output", scratch_dir, *class_files,
        ], check=True)
        unsigned = scratch_dir / "ImsService.apk"
        with ZipFile(unsigned, "w", ZIP_DEFLATED) as dst:
            with ZipFile(components / "ImsService.apk", "r") as src:
                for info in src.infolist():
                    blob = src.read(info.filename)
                    if info.filename == "classes.dex":
                        # Pie's R.bool.config_dynamic_bind_ims (0x01120051) moved/removed in
                        # Android 12; redirect to LOS 19.1's config_device_volte_available (true).
                        old_id = struct.pack("<I", 0x01120051)
                        new_id = struct.pack("<I", 0x011100aa)
                        if blob.count(old_id) != 1:
                            raise ValueError("unexpected config_dynamic_bind_ims ID count in ImsService")
                        dex = bytearray(blob.replace(old_id, new_id, 1))
                        dex[12:32] = sha1(dex[32:]).digest()
                        dex[8:12] = struct.pack("<I", zlib.adler32(dex[12:]) & 0xffffffff)
                        blob = adapt_ims_callbacks(source, scratch_dir, dex)
                    dst.writestr(info, blob)
            if "classes2.dex" in dst.namelist():
                raise ValueError("unexpected secondary DEX in the Volla IMS service")
            dst.writestr("classes2.dex", operator)
            dst.writestr("classes3.dex", (scratch_dir / "classes.dex").read_bytes())
        security = source / "build/make/target/product/security"
        subprocess.run([
            source / "prebuilts/jdk/jdk11/linux-x86/bin/java", "-jar",
            source / "prebuilts/sdk/tools/linux/lib/apksigner.jar", "sign",
            "--key", security / "platform.pk8", "--cert", security / "platform.x509.pem",
            "--out", ims / "ImsService.apk", unsigned,
        ], check=True)



def apply(patchelf, filename, origin, relative, native_ims):
    if origin == "a40" and native_ims:
        needed = subprocess.check_output([patchelf, "--print-needed", filename], text=True)
        if "libstdc++.so" in needed.splitlines():
            subprocess.run([patchelf, "--remove-needed", "libstdc++.so", filename], check=True)
        if relative == "lib/libipsec_ims_shr.so":
            # Both PID accesses are in this digest-checked A.40 library.
            old, new = b"net.ims.volte.pid", b"vendor.a83.vpid"
            data = filename.read_bytes()
            if data.count(old + b"\0") != 1 or len(new) > len(old):
                raise ValueError("unexpected IMS PID property layout")
            filename.write_bytes(data.replace(old, new.ljust(len(old), b"\0")))
        if relative == "bin/volte_stack":
            subprocess.run([
                patchelf, "--replace-needed", "libnetd_client.so", "liba83_ims_netd.so", filename,
            ], check=True)
