"""Trustonic Gatekeeper and Keymaster 3."""
from pathlib import Path
import shutil
import subprocess


def stage(source, device, vendor, base, patchelf, copies):
    # Keymaster 3.0 runs as nobody:drmrpc; leave the admin node system-only.
    uevent = device / "ueventd.mt6763.rc"
    uevent.write_text(uevent.read_text().replace(
        "/dev/mobicore-user       0600   system    system",
        "/dev/mobicore-user       0660   system    drmrpc"))
    tee = vendor / "trustonic"
    tee.mkdir(exist_ok=True)
    tee_files = (
        ("bin/mcDriverDaemon", "bin/mcDriverDaemon"),
        ("lib64/hw/libMcGatekeeper.so", "lib64/hw/gatekeeper.mt6763.so"),
        ("app/mcRegistry/07061000000000000000000000000000.tlbin",
         "app/mcRegistry/07061000000000000000000000000000.tlbin"),
        ("lib64/hw/libMcTeeKeymaster.so", "lib64/hw/keystore.mt6763.so"),
        ("app/mcRegistry/0706000000000000000000000000004d.tlbin",
         "app/mcRegistry/0706000000000000000000000000004d.tlbin"),
        ("app/mcRegistry/07050000000000000000000000000000.tlbin",
         "app/mcRegistry/07050000000000000000000000000000.tlbin"),
    )
    for relative, target in tee_files:
        blob = tee / Path(relative).name
        blob.write_bytes((base / "a40/vendor" / relative).read_bytes())
        copies.append(f"{blob.relative_to(source)}:vendor/{target}")
    protobuf = "liba83_keymaster_protobuf.so"
    shutil.copyfile(base / "a40/vendor/lib64/libMcClient.so", tee / "libMcClient.so")
    shutil.copyfile(base / "a40/system/lib64/libprotobuf-cpp-lite.so", tee / protobuf)
    subprocess.run([patchelf, "--replace-needed", "libprotobuf-cpp-lite.so", protobuf, tee / "libMcClient.so"], check=True)
    subprocess.run([patchelf, "--set-soname", protobuf, tee / protobuf], check=True)
    for name in ("libMcClient.so", protobuf):
        copies.append(f"{(tee / name).relative_to(source)}:vendor/lib64/{name}")
    copies.append(f"{(device / 'init.a83.tee.rc').relative_to(source)}:vendor/etc/init/init.a83.tee.rc")
    manifest = device / "manifest.xml"
    # Keystore2 negotiates shared secrets only with KM4+. Publishing the
    # software 4.0 instance alongside KM3 causes a perpetual -100 retry.
    xml = manifest.read_text().replace("@4.0::IKeymasterDevice/default",
                                       "@3.0::IKeymasterDevice/default")
    manifest.write_text(xml.replace("</manifest>", """    <hal format="hidl">
        <name>android.hardware.gatekeeper</name>
        <transport>hwbinder</transport>
        <fqname>@1.0::IGatekeeper/default</fqname>
    </hal>
</manifest>"""))
