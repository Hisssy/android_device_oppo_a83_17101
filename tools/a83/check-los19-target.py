#!/usr/bin/env python3
"""Check A83 signed target-files and the distinct eMMC SAR boot before packaging."""
from collections import Counter
import gzip
import os
from pathlib import Path
import re
import ssl
import struct
import sys
import xml.etree.ElementTree as ET
import zlib
from zipfile import ZipFile

target, boot, keydir = map(Path, sys.argv[1:])
# Supply test identifiers privately to detect accidental inclusion in release builds.
ids = [os.environ[key].encode() for key in ('A83_SERIAL', 'A83_SD_CID') if os.getenv(key)]
certs = {p.name.split('.')[0]: ssl.PEM_cert_to_DER_cert(p.read_text())
         for p in keydir.glob('*.x509.pem')}
counts = Counter()

def check(condition, reason):
    if not condition:
        raise SystemExit('A83 release check failed: ' + reason)

def check_ids(data, name):
    check(all(identifier not in data for identifier in ids), 'development ID in ' + name)

b = boot.read_bytes()
check(b'buildvariant=user\0' in b[:576], 'boot header')
k, _, r = struct.unpack_from('<III', b, 8)
offset = 2048 + ((k + 2047) & ~2047)
decoder = zlib.decompressobj(31)
image = decoder.decompress(b[2048:2048+k])
check(decoder.eof and all(field in image for field in
      (b'oppoVersion', b'prjVersion', b'operatorName', b'pcbVersion', b'modemType')),
      'LK project proc driver')
dtb = decoder.unused_data
check(dtb.startswith(bytes.fromhex('d00dfeed')) and all(field in dtb for field in
      (b'oppo_project', b'nProject', b'nOperator', b'nPCBVersion', b'nModem')),
      'LK project DTB cells')
check_ids(b, 'boot')
check_ids(gzip.decompress(b[offset:offset+r]), 'ramdisk')
with ZipFile(target) as z:
    check({"SYSTEM/build.prop", "VENDOR/build.prop"}.issubset(z.namelist()), "expected target-files ZIP")
    for name in z.namelist():
        if not name.startswith(('BOOT/', 'SYSTEM/', 'VENDOR/')):
            continue
        check(not name.endswith(('.pk8', '/BT_Addr', '/WIFI', '/LD40_001', '/MD_SBP',
                                'a83-battery-log.sh', 'init.a83.battery-log.rc')), name)
        data = z.read(name)
        check_ids(data, name)
        if name.endswith('.apk') and Path(name).name not in ('CtsShimPrebuilt.apk', 'CtsShimPrivPrebuilt.apk'):
            found = [key for key, cert in certs.items() if cert in data]
            check(len(found) == 1, 'unexpected certificate in ' + name)
            if name.endswith(('/A83ImsService.apk', '/SystemUI.apk')):
                check(found == ['platform'], name)
            counts.update(found)
    for part in ('SYSTEM', 'VENDOR'):
        props = z.read(part + '/build.prop')
        check(b'test-keys' not in props and b'release-keys' in props, part)
        prefix = 'ro.product.' + part.lower() + '.'
        for field, value in [('device', 'A83'), ('name', 'A83'), ('model', 'OPPO A83')]:
            check(f'{prefix}{field}={value}'.encode() in props.splitlines(), prefix + field)
        check(f'ro.{part.lower()}.build.fingerprint=OPPO/A83/A83:12/'.encode() in props,
              part + ' identity')
    init_bin = z.read('SYSTEM/bin/init')
    check(b'/proc/oppoVersion/' in init_bin and b'A83: project=' in init_bin,
          'A83 vendor_load_properties')
    # A2DP alone lets media play but leaves calls on the phone.
    policy = ET.fromstring(z.read('VENDOR/etc/audio_policy_configuration.xml'))
    primary = policy.find("./modules/module[@name='primary']")
    check(primary is not None, 'primary audio policy')
    ports = {p.get('type'): p.get('tagName') for p in primary.findall('devicePorts/devicePort')}
    routes = {(r.get('sink'), src.strip()) for r in primary.findall('routes/route')
              for src in r.get('sources', '').split(',')}
    for suffix in ('', '_HEADSET', '_CARKIT'):
        device = 'AUDIO_DEVICE_OUT_BLUETOOTH_SCO' + suffix
        check((ports.get(device), 'primary output') in routes, device + ' route')
    check(('primary input', ports.get('AUDIO_DEVICE_IN_BLUETOOTH_SCO_HEADSET')) in routes,
          'Bluetooth SCO microphone route')
    check(b'persist.vendor.a83.radio_start=1' in z.read('VENDOR/build.prop'), 'radio default')
    check(b'--check' in z.read('VENDOR/bin/a83_radio_ready'), 'radio guard')
    ims_ipsec = z.read('VENDOR/lib/libipsec_ims_shr.so')
    check(b'vendor.a83.vpid\0' in ims_ipsec and b'net.ims.volte.pid' not in ims_ipsec,
          'IMS IPsec PID property')
    check(b'vendor.a83.vpid u:object_r:a83_ims_pid_prop:s0 exact int' in
          z.read('VENDOR/etc/selinux/vendor_property_contexts'), 'IMS PID context')
    check(b'ro.debuggable' not in z.read('VENDOR/etc/init/init.a83.ccci.rc'), 'CCCI user build')
    init = z.read('VENDOR/etc/init/hw/init.mt6763.rc')
    check(b'exec_start vendor.a83-calibration' in init and
          b'exec_start vendor.a83-seed' in init and
          b'property:vendor.a83.calibration=ready' in init and
          init.count(b'ro nosuid nodev noexec noload,context=') == 2,
          'first boot calibration stages')
    check(b'vendor.a83.calibration' in z.read('VENDOR/bin/a83_calibration'), 'calibration binary')
    check(b'/data/vendor/modem/WIFI' in z.read('SYSTEM/etc/init/init.a83.wifi-calibration.rc'),
          'Wi-Fi calibration path')
    manifest = z.read('VENDOR/etc/vintf/manifest.xml')
    check(b'@2.0::IDisplayColorCalibration/default' in manifest, 'LiveDisplay calibration HAL')
    service = 'vendor.lineage.livedisplay@2.0-service-sysfs'
    for path in ('bin/hw/' + service, 'etc/init/' + service + '.rc',
                 'lib64/vendor.lineage.livedisplay@2.0.so'):
        check('VENDOR/' + path in z.namelist(), 'LiveDisplay ' + path)
    rgb = b'/devices/platform/mtkfb@0/graphics/fb0/rgb'
    check(rgb in init and rgb in z.read('VENDOR/etc/selinux/vendor_sepolicy.cil'),
          'LiveDisplay node ownership and SELinux')
    check(b'mtkfb: failed to register LiveDisplay rgb' in image, 'LiveDisplay kernel driver')
    if b'@3.0::IKeymasterDevice/default' in manifest:
        check(b'@4.0::IKeymasterDevice/default' not in manifest, 'mixed Keymaster services')
        check(b'@1.0::IGatekeeper/default' in manifest, 'Gatekeeper instance')
        for required in ('bin/mcDriverDaemon', 'etc/init/init.a83.tee.rc',
                         'etc/permissions/android.software.secure_lock_screen.xml',
                         'bin/hw/android.hardware.keymaster@3.0-service',
                         'bin/hw/android.hardware.gatekeeper@1.0-service',
                         'lib64/libMcClient.so', 'lib64/liba83_keymaster_protobuf.so',
                         'lib64/hw/keystore.mt6763.so', 'lib64/hw/gatekeeper.mt6763.so',
                         'app/mcRegistry/07061000000000000000000000000000.tlbin',
                         'app/mcRegistry/0706000000000000000000000000004d.tlbin',
                         'app/mcRegistry/07050000000000000000000000000000.tlbin'):
            check('VENDOR/' + required in z.namelist(), 'missing ' + required)
        check(not any(n.endswith(('gatekeeper@1.0-service.software.rc',
                                  'keymaster@4.0-service.rc')) for n in z.namelist()),
              'software authentication services')
        check(re.search(rb'^/dev/mobicore-user +0660 +system +drmrpc$',
                        z.read('VENDOR/ueventd.rc'), re.M), 'MobiCore client access')
    system_props = z.read('SYSTEM/build.prop').splitlines()
    check(b'ro.build.product=oppo6763_17101' in system_props, 'legacy build product')
    check(b'ro.lineage.device=a83_17101' in system_props, 'Lineage device')
    check(b'persist.sys.timezone=Asia/Shanghai' in system_props, 'timezone default')
    check(b'persist.sys.a83.zram_mb=1024' in system_props, 'ZRAM default')
    check(any(n.startswith('VENDOR/overlay/') and n.endswith('/A83NetworkStackOverlay.apk')
              or n == 'VENDOR/overlay/A83NetworkStackOverlay.apk' for n in z.namelist()),
          'NetworkStack overlay')
    swap_init = z.read('SYSTEM/etc/init/init.a83.zram.rc').decode()
    check('swapon_all' not in z.read('VENDOR/etc/init/init.a83.power.rc').decode(),
          'duplicate early ZRAM setup')
    for size in (512, 1024, 1536, 2048):
        tab = 'etc/fstab.a83.zram' + ('' if size == 1024 else f'.{size}')
        check(f'property:persist.sys.a83.zram_mb={size}\n    swapon_all /vendor/{tab}' in swap_init,
              f'ZRAM init {size}')
        check(z.read('VENDOR/' + tab).strip().endswith(f'zramsize={size * 1048576}'.encode()),
              f'ZRAM size {size}')
    check(b'ro.debuggable=0' in z.read('SYSTEM/build.prop'), 'debuggable')
print('A83 release checks passed', dict(counts))
