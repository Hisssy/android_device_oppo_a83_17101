"""Pair Volla assisted GPS with the stock A.40 MNL stack."""
import subprocess


def apply(patchelf, filename, data, origin, relative):
    if origin == "volla12-agps" and relative == "etc/agps_profiles_conf2.xml":
        # A.40's TLS endpoint. No verified 460 MCC profiles in this donor.
        for old, new in (
            (b'<cur_supl_profile name="Vodafone"', b'<cur_supl_profile name="GOOGLE"'),
            (b'addr="supl.vodafone.com"', b'addr="supl.google.com"'),
            (b'ca_enable="false"', b'ca_enable="true"'),
            (b'auto_profile_enable="true"', b'auto_profile_enable="false"'),
            (b'\n    tls_version="1"', b'\n    tls_version="2"'),
            # Match A.40's assisted constellations (GNSSOPMode 0x302).
            (b'a_beidou_satellite_enable="true"', b'a_beidou_satellite_enable="false"'),
            (b'a_galileo_satellite_enable="true"', b'a_galileo_satellite_enable="false"'),
        ):
            if data.count(old) != 1:
                raise ValueError("unexpected Volla SUPL configuration")
            data = data.replace(old, new)
        filename.write_bytes(data)
    if origin == "volla12-agps" and relative == "bin/mtk_agpsd":
        # Share the private directory with A.40 mnld, preserving ELF offsets.
        for old in (b"/data/agps_supl", b"/data/vendor/agps_supl", b"/data/vendor/gps"):
            for path in set(data.split(b"\0")):
                if path == old or path.startswith(old + b"/"):
                    dest = b"/data/vendor/g" + path[len(old):]
                    data = data.replace(path + b"\0", dest.ljust(len(path) + 1, b"\0"))
        for name in (b"mnl_to_agps", b"agps_to_mnl"):
            if b"/data/vendor/g/" + name + b"\0" not in data:
                raise ValueError("unexpected Volla MNL socket path")
        data = data.replace(b"ro.vendor.mtk_log_hide_gps\0", b"vendor.gps.hide\0".ljust(27, b"\0"))
        filename.write_bytes(data)

    if origin == "a40" and relative == "bin/mnld":
        # linux_gps_init reads four per-device oscillator coefficients at
        # ML4A_000 + 64. Reuse space in the preceding log string so the
        # longer vendor path fits without moving any other ELF data.
        log = b"%s: linux_setup_signal_handler() success\n\0"
        old = b"/data/nvram/md/NVRAM/CALIBRAT/ML4A_000\0"
        new = b"/mnt/vendor/nvdata/md/NVRAM/CALIBRAT/ML4A_000\0"
        literal, pc = 0x11EBC, 0x1100C  # Thumb ADD r0, pc at 0x11008
        path = pc + int.from_bytes(data[literal:literal + 4], "little")
        if data[path - len(log):path + len(old)] != log + old:
            raise ValueError("unexpected A.40 ML4A path reference")
        start = path + len(old) - len(new)
        short_log = b"%s: signal handler ready\n\0"
        data = data.replace(log + old, short_log.ljust(start - path + len(log), b"\0") + new, 1)
        data = data[:literal] + (start - pc).to_bytes(4, "little") + data[literal + 4:]
        data = data.replace(b"ro.mtk_log_hide_gps\0", b"vendor.gps.hide\0".ljust(20, b"\0"))
        # Keep the A.40 daemon's fixed-width properties and paths in the vendor namespace.
        old_path, new_path = b"/data/misc/gps", b"/data/vendor/g"
        if old_path not in data:
            raise ValueError("missing A.40 GNSS state directory")
        data = data.replace(old_path, new_path)
        for old, new in (
            (b"service.nvram_init", b"vendor.gps.nvready"),
            (b"persist.radio.mnl.prop", b"vendor.gps.mnl"),
            (b"/sys/class/gpsdrv/gps/state", b"/data/vendor/g/state"),
            (b"/data/agps_supl/agps_to_mnl", b"/data/vendor/g/agps_to_mnl"),
            (b"/data/agps_supl/mnl_to_agps", b"/data/vendor/g/mnl_to_agps"),
            (b"/data/gps_mnl/flp2mnld", b"/data/vendor/g/flp2mnl"),
            (b"/data/gps_mnl/mnld2flp", b"/data/vendor/g/mnl2flp"),
            (b"/data/mpe_mnl/mnl2mpe", b"/data/vendor/g/m2mpe"),
            (b"/data/mpe_mnl/mpe2mnl", b"/data/vendor/g/mpe2m"),
        ):
            if len(new) > len(old) or old + b"\0" not in data:
                raise ValueError(f"unexpected A.40 GNSS string: {old!r}")
            data = data.replace(old + b"\0", new.ljust(len(old) + 1, b"\0"))
        filename.write_bytes(data)
        subprocess.run([patchelf, "--add-needed", "liblog.so",
                        "--add-needed", "libutilscallstack.so", filename], check=True)
    if origin == "a40" and relative == "lib/libmnl.so":
        # The stop path repeats the mutex-3 destroy in mtk_gps_uninit.
        # Keep the common destructor and remove only the duplicate Thumb call.
        call = 0x1F9BE
        if data[call - 2:call + 4] != bytes.fromhex("03 20 ef f7 03 ff"):
            raise ValueError("unexpected A.40 MNL stop instruction")
        filename.write_bytes(data[:call] + bytes.fromhex("00 bf 00 bf") + data[call + 4:])
        subprocess.run([patchelf, "--remove-needed", "libstdc++.so",
                        "--add-needed", "libcutils.so", filename], check=True)
