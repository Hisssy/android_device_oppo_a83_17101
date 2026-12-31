$(call inherit-product, $(SRC_TARGET_DIR)/product/core_64_bit.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/full_base.mk)
$(call inherit-product, frameworks/native/build/phone-xhdpi-4096-dalvik-heap.mk)
$(call inherit-product, vendor/lineage/config/common_full_phone.mk)
$(call inherit-product, vendor/oppo/a83_17101/graphics.mk)
$(call inherit-product, vendor/oppo/a83_17101/ims/ims.mk)

PRODUCT_NAME := lineage_a83_17101
PRODUCT_DEVICE := a83_17101

# A.40 loads build_device8.prop on 17101. Keep the lunch/OTA project
# separate from the retail identity and the legacy ro.build.product.
PRODUCT_SYSTEM_NAME := A83
PRODUCT_SYSTEM_DEVICE := A83
PRODUCT_BUILD_PROP_OVERRIDES += TARGET_DEVICE=oppo6763_17101

PRODUCT_BRAND := OPPO
PRODUCT_MANUFACTURER := OPPO
PRODUCT_MODEL := OPPO A83
PRODUCT_SHIPPING_API_LEVEL := 28

DEVICE_PACKAGE_OVERLAYS += device/oppo/a83_17101/overlay
PRODUCT_VENDOR_PROPERTIES += ro.vendor.wifi.sap.interface=ap0 persist.vendor.a83.radio_start=1
# Mali-G71 r20p0 exposes OpenGL ES 3.2 (0x00030002).
PRODUCT_VENDOR_PROPERTIES += ro.opengles.version=196610
# Keep CameraDeviceSession defaults without probing legacy system properties.
PRODUCT_VENDOR_PROPERTIES += ro.vendor.camera.req.fmq.size=1048576
PRODUCT_VENDOR_PROPERTIES += ro.vendor.camera.res.fmq.size=1048576

PRODUCT_SOONG_NAMESPACES += \
    hardware/google/interfaces \
    hardware/google/pixel

# Init loads product properties last, before restoring the user's stored USB setting.
ifneq ($(filter eng userdebug,$(TARGET_BUILD_VARIANT)),)
PRODUCT_PRODUCT_PROPERTIES += persist.sys.usb.config=adb
endif

PRODUCT_SYSTEM_DEFAULT_PROPERTIES += \
    ro.adb.secure=1 \
    debug.hwui.renderer=skiagl \
    ro.surface_flinger.has_wide_color_display=false \
    ro.surface_flinger.has_HDR_display=false \
    debug.sf.use_phase_offsets_as_durations=1 \
    debug.sf.late.sf.duration=12500000 \
    debug.sf.late.app.duration=20500000 \
    debug.sf.early.sf.duration=13500000 \
    debug.sf.early.app.duration=16600000 \
    debug.sf.earlyGl.sf.duration=13500000 \
    debug.sf.earlyGl.app.duration=20500000 \
    debug.sf.latch_unsignaled=1 \
    ro.lmk.use_psi=true \
    ro.lmk.use_minfree_levels=false \
    persist.has.pseudo.sensors=0 \
    persist.radio.multisim.config=dsds \
    ro.telephony.default_network=9,9 \
    ro.a83.imcb=1

PRODUCT_VENDOR_PROPERTIES += \
    ro.vendor.a83.ims_network_bridge=1 \
    ro.vendor.md_prop_ver=1 \
    ro.vendor.mtk_md_sbp_custom_value=9 \
    persist.vendor.radio.mtk_dsbp_support=1

# The prebuilt 32-bit Audio 5.0 implementation needs the unversioned helper.
PRODUCT_PACKAGES += android.hardware.audio.common-util.vendor:32 \
    android.hardware.audio.common@5.0-util.vendor:32 \
    android.hardware.audio.common@5.0.vendor:32 \
    android.hardware.bluetooth@1.0.vendor:64 \
    android.hardware.audio.effect@5.0-impl:32 \
    android.hardware.audio.effect@5.0-util.vendor:32 \
    android.hardware.audio.effect@5.0.vendor:32 \
    android.hardware.audio@5.0.vendor:32 \
    android.hardware.bluetooth.audio@2.0.vendor:32 \
    android.hardware.soundtrigger@2.2.vendor:32

PRODUCT_PACKAGES += \
    vendor.lineage.livedisplay@2.0-service-sysfs \
    android.hardware.gnss@1.0-service \
    android.hardware.gnss@1.0-impl \
    android.hardware.camera.provider@2.4-service_64 \
    android.hardware.camera.provider@2.4-impl \
    liba83alloc \
    liba83camera_heap \
    liba83camera_sensor \
    LatinIME \
    Dialer \
    CarrierConfig \
    apns-conf.xml \
    liba83_mux_props \
    liba83_ril_binder \
    liba83_ims_netd \
    liba83_vndk28_shim \
    a83_radio_ready \
    libhidltransport.vendor \
    libhwbinder.vendor \
    android.hardware.graphics.allocator@2.0-service \
    android.hardware.graphics.allocator@2.0-impl \
    android.hardware.graphics.mapper@2.0-impl-2.1 \
    android.hardware.graphics.composer@2.1-service \
    android.hardware.graphics.composer@2.1.vendor:64 \
    android.hardware.power@1.0.vendor:32 \
    android.hardware.power@1.1.vendor:32 \
    android.hardware.power@1.2.vendor:32 \
    android.hardware.power-service.pixel-libperfmgr \
    hostapd \
    android.hardware.wifi@1.0.vendor:64 \
    android.hardware.wifi@1.1.vendor:64 \
    android.hardware.wifi@1.2.vendor:64 \
    android.hardware.wifi@1.3.vendor:64 \
    android.hardware.wifi@1.4.vendor:64 \
    android.hardware.wifi@1.5.vendor:64 \
    libkeystore-wifi-hidl:64 \
    libkeystore-engine-wifi-hidl:64 \
    android.hardware.wifi.supplicant@1.0.vendor:64 \
    android.hardware.wifi.supplicant@1.1.vendor:64 \
    android.hardware.wifi.supplicant@1.2.vendor:64 \
    android.hardware.wifi.supplicant@1.3.vendor:64 \
    android.system.wifi.keystore@1.0.vendor:64 \
    android.hardware.radio@1.2.vendor:64 \
    android.hardware.bluetooth.a2dp@1.0.vendor:32 \
    android.hardware.broadcastradio@1.0.vendor:32 \
    android.hardware.broadcastradio@1.1.vendor:32 \
    android.hardware.soundtrigger@2.1.vendor:32 \
    android.hardware.drm@1.1-service.clearkey \
    android.hardware.health@2.0-service \
    android.hardware.vibrator@1.0-service \
    android.hardware.vibrator@1.0-impl \
    vibrator.default \
    android.hardware.thermal@1.0-service \
    android.hardware.thermal@1.0-impl \
    thermal.mt6763 \
    android.hardware.usb.gadget@1.2-service-a83 \
    a83-usb-port-service \
    android.hardware.memtrack-service-a83 \
    android.hardware.sensors@1.0-impl \
    android.hardware.sensors@1.0-service \
    android.hardware.light@2.0-impl \
    android.hardware.light@2.0-service \
    lights.mt6763

PRODUCT_COPY_FILES += \
    device/oppo/a83_17101/audio_policy_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/audio_policy_configuration.xml

PRODUCT_COPY_FILES += $(foreach config, \
    audio_policy_volumes.xml default_volume_tables.xml \
    a2dp_audio_policy_configuration.xml usb_audio_policy_configuration.xml \
    r_submix_audio_policy_configuration.xml hearing_aid_audio_policy_configuration.xml, \
    frameworks/av/services/audiopolicy/config/$(config):$(TARGET_COPY_OUT_VENDOR)/etc/$(config))

PRODUCT_COPY_FILES += \
    device/oppo/a83_17101/media_codecs.xml:$(TARGET_COPY_OUT_VENDOR)/etc/media_codecs.xml \
    device/oppo/a83_17101/media_codecs_mtk_hevc.xml:$(TARGET_COPY_OUT_VENDOR)/etc/media_codecs_mtk_hevc.xml \
    device/oppo/a83_17101/mtk_omx_core_hevc.cfg:$(TARGET_COPY_OUT_VENDOR)/etc/mtk_omx_core.cfg \
    device/oppo/a83_17101/media_profiles_V1_0.xml:$(TARGET_COPY_OUT_VENDOR)/etc/media_profiles_V1_0.xml \
    frameworks/av/media/libstagefright/data/media_codecs_google_audio.xml:$(TARGET_COPY_OUT_VENDOR)/etc/media_codecs_google_audio.xml \
    frameworks/av/media/libstagefright/data/media_codecs_google_video.xml:$(TARGET_COPY_OUT_VENDOR)/etc/media_codecs_google_video.xml

PRODUCT_COPY_FILES += $(foreach sensor, accelerometer compass light proximity, \
    frameworks/native/data/etc/android.hardware.sensor.$(sensor).xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.sensor.$(sensor).xml)

PRODUCT_COPY_FILES += \
    frameworks/native/data/etc/android.hardware.location.gps.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.location.gps.xml \
    device/oppo/a83_17101/init.a83.gnss.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/init.a83.gnss.rc \
    frameworks/native/data/etc/android.hardware.camera.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.camera.xml \
    frameworks/native/data/etc/android.hardware.camera.front.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.camera.front.xml \
    device/oppo/a83_17101/init.a83.camera.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/init.a83.camera.rc \
    frameworks/native/data/etc/android.hardware.wifi.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.wifi.xml \
    frameworks/native/data/etc/android.hardware.usb.accessory.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.usb.accessory.xml \
    frameworks/native/data/etc/android.hardware.telephony.gsm.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.telephony.gsm.xml \
    frameworks/native/data/etc/android.hardware.telephony.ims.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.telephony.ims.xml \
    frameworks/native/data/etc/android.software.app_widgets.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.software.app_widgets.xml \
    device/oppo/a83_17101/early-features.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/a83-early-features.xml \
    device/oppo/a83_17101/init.a83.wifi.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/init.a83.wifi.rc \
    device/oppo/a83_17101/init.a83.wifi-calibration.rc:$(TARGET_COPY_OUT_SYSTEM)/etc/init/init.a83.wifi-calibration.rc \
    device/oppo/a83_17101/init.a83.audio.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/init.a83.audio.rc \
    device/oppo/a83_17101/fstab.a83.zram:$(TARGET_COPY_OUT_VENDOR)/etc/fstab.a83.zram \
    device/oppo/a83_17101/init.a83.power.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/init.a83.power.rc \
    device/oppo/a83_17101/powerhint.json:$(TARGET_COPY_OUT_VENDOR)/etc/powerhint.json \
    device/oppo/a83_17101/powerhint-schedutil.json:$(TARGET_COPY_OUT_VENDOR)/etc/powerhint-schedutil.json \
    device/oppo/a83_17101/init.a83.sensors.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/init.a83.sensors.rc \
    device/oppo/a83_17101/accstdev.txt:$(TARGET_COPY_OUT_VENDOR)/etc/accstdev.txt \
    device/oppo/a83_17101/init.a83.health.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/init.a83.health.rc \
    device/oppo/a83_17101/init.a83.ccci.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/init.a83.ccci.rc \
    device/oppo/a83_17101/init.a83.radio.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/init.a83.radio.rc \
    device/oppo/a83_17101/init.mt6763.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/hw/init.mt6763.rc \
    device/oppo/a83_17101/ueventd.mt6763.rc:$(TARGET_COPY_OUT_VENDOR)/ueventd.rc

PRODUCT_PACKAGES += A83AutoBrightnessOverlay A83TetheringOverlay A83WifiOverlay



PRODUCT_COPY_FILES += \
    frameworks/native/data/etc/android.hardware.opengles.aep.xml:vendor/etc/permissions/android.hardware.opengles.aep.xml \
    frameworks/native/data/etc/android.hardware.vulkan.compute-0.xml:vendor/etc/permissions/android.hardware.vulkan.compute.xml \
    frameworks/native/data/etc/android.hardware.vulkan.level-1.xml:vendor/etc/permissions/android.hardware.vulkan.level.xml \
    frameworks/native/data/etc/android.hardware.vulkan.version-1_1.xml:vendor/etc/permissions/android.hardware.vulkan.version.xml

ifneq ($(filter eng userdebug,$(TARGET_BUILD_VARIANT)),)
PRODUCT_COPY_FILES += \
    device/oppo/a83_17101/init.a83.battery-log.rc:$(TARGET_COPY_OUT_SYSTEM)/etc/init/init.a83.battery-log.rc \
    device/oppo/a83_17101/battery-log.sh:$(TARGET_COPY_OUT_SYSTEM)/etc/a83-battery-log.sh
endif

include device/oppo/a83_17101/A83Storage.mk
ifeq ($(A83_USE_TEE),1)
PRODUCT_COPY_FILES += frameworks/native/data/etc/android.software.secure_lock_screen.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.software.secure_lock_screen.xml
PRODUCT_PACKAGES += android.hardware.gatekeeper@1.0-impl android.hardware.gatekeeper@1.0-service
PRODUCT_PACKAGES += android.hardware.keymaster@3.0-impl android.hardware.keymaster@3.0-service
else
PRODUCT_PACKAGES += android.hardware.gatekeeper@1.0-service.software android.hardware.keymaster@4.0-service
endif

ifeq ($(A83_IMAGE_STORAGE),emmc)
PRODUCT_PACKAGES += a83_calibration
endif

PRODUCT_SYSTEM_PROPERTIES += persist.sys.timezone=Asia/Shanghai persist.sys.a83.zram_mb=1024
PRODUCT_PACKAGES += A83NetworkStackOverlay
PRODUCT_COPY_FILES += \
    device/oppo/a83_17101/init.a83.zram.rc:$(TARGET_COPY_OUT_SYSTEM)/etc/init/init.a83.zram.rc \
    device/oppo/a83_17101/fstab.a83.zram.512:$(TARGET_COPY_OUT_VENDOR)/etc/fstab.a83.zram.512 \
    device/oppo/a83_17101/fstab.a83.zram.1536:$(TARGET_COPY_OUT_VENDOR)/etc/fstab.a83.zram.1536 \
    device/oppo/a83_17101/fstab.a83.zram.2048:$(TARGET_COPY_OUT_VENDOR)/etc/fstab.a83.zram.2048
