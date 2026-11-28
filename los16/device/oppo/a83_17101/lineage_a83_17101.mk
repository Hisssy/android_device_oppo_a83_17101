$(call inherit-product, $(SRC_TARGET_DIR)/product/core_64_bit.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/full_base.mk)
$(call inherit-product, frameworks/native/build/phone-xhdpi-4096-dalvik-heap.mk)
$(call inherit-product, vendor/lineage/config/common_full.mk)
$(call inherit-product, vendor/oppo/a83_17101/graphics.mk)
$(call inherit-product-if-exists, vendor/oppo/a83_17101/camera.mk)
$(call inherit-product-if-exists, vendor/oppo/a83_17101/ims/ims.mk)

PRODUCT_NAME := lineage_a83_17101
PRODUCT_DEVICE := a83_17101
PRODUCT_BRAND := OPPO
PRODUCT_MANUFACTURER := OPPO
PRODUCT_MODEL := OPPO A83
DEVICE_PACKAGE_OVERLAYS += device/oppo/a83_17101/overlay
PRODUCT_ADB_KEYS := vendor/oppo/a83_17101/adbkey.pub
PRODUCT_DEFAULT_PROPERTY_OVERRIDES += ro.adb.secure=1 persist.sys.usb.config=adb
PRODUCT_DEFAULT_PROPERTY_OVERRIDES += service.adb.tcp.port=5555
# The A.40 Mali driver rejects Pie's HWUI damage-region update.
PRODUCT_DEFAULT_PROPERTY_OVERRIDES += debug.hwui.use_partial_updates=false
# A.40 selects the physical sensor list on the A83.
PRODUCT_DEFAULT_PROPERTY_OVERRIDES += persist.has.pseudo.sensors=0
PRODUCT_DEFAULT_PROPERTY_OVERRIDES += persist.radio.multisim.config=dsds ro.telephony.default_network=9,9
PRODUCT_PACKAGES += LatinIME Dialer CarrierConfig apns-conf.xml
PRODUCT_PACKAGES += liba83_mux_props liba83_ril_binder
PRODUCT_PACKAGES += a83_radio_ready

PRODUCT_PACKAGES += \
    android.hardware.audio.effect@4.0-impl \
    android.hardware.drm@1.1-service.clearkey \
    android.hardware.health@2.0-service \
    android.hardware.sensors@1.0-impl \
    android.hardware.sensors@1.0-service \
    android.hardware.light@2.0-impl \
    android.hardware.light@2.0-service \
    android.hardware.keymaster@4.0-service

PRODUCT_COPY_FILES += \
    device/oppo/a83_17101/audio_policy.conf:vendor/etc/audio_policy.conf

PRODUCT_COPY_FILES += $(foreach config, \
    audio_policy_configuration.xml audio_policy_volumes.xml default_volume_tables.xml \
    a2dp_audio_policy_configuration.xml usb_audio_policy_configuration.xml \
    r_submix_audio_policy_configuration.xml hearing_aid_audio_policy_configuration.xml, \
    frameworks/av/services/audiopolicy/config/$(config):vendor/etc/$(config))

PRODUCT_COPY_FILES += \
    device/oppo/a83_17101/media_codecs.xml:vendor/etc/media_codecs.xml \
    device/oppo/a83_17101/media_profiles_V1_0.xml:vendor/etc/media_profiles_V1_0.xml \
    frameworks/av/media/libstagefright/data/media_codecs_google_audio.xml:vendor/etc/media_codecs_google_audio.xml \
    frameworks/av/media/libstagefright/data/media_codecs_google_video.xml:vendor/etc/media_codecs_google_video.xml

PRODUCT_COPY_FILES += $(foreach sensor, accelerometer compass light proximity, \
    frameworks/native/data/etc/android.hardware.sensor.$(sensor).xml:vendor/etc/permissions/android.hardware.sensor.$(sensor).xml)

PRODUCT_COPY_FILES += \
    frameworks/native/data/etc/android.hardware.wifi.xml:vendor/etc/permissions/android.hardware.wifi.xml \
    frameworks/native/data/etc/android.hardware.usb.accessory.xml:vendor/etc/permissions/android.hardware.usb.accessory.xml \
    frameworks/native/data/etc/android.hardware.telephony.gsm.xml:vendor/etc/permissions/android.hardware.telephony.gsm.xml \
    device/oppo/a83_17101/init.a83.wifi.rc:vendor/etc/init/init.a83.wifi.rc \
    device/oppo/a83_17101/init.a83.audio.rc:vendor/etc/init/init.a83.audio.rc \
    device/oppo/a83_17101/init.a83.sensors.rc:vendor/etc/init/init.a83.sensors.rc \
    device/oppo/a83_17101/accstdev.txt:vendor/etc/accstdev.txt \
    device/oppo/a83_17101/init.a83.health.rc:vendor/etc/init/init.a83.health.rc \
    device/oppo/a83_17101/init.a83.ccci.rc:vendor/etc/init/init.a83.ccci.rc \
    device/oppo/a83_17101/init.a83.radio.rc:vendor/etc/init/init.a83.radio.rc \
    frameworks/native/data/etc/android.software.app_widgets.xml:vendor/etc/permissions/android.software.app_widgets.xml \
    device/oppo/a83_17101/early-features.xml:vendor/etc/permissions/a83-early-features.xml \
    device/oppo/a83_17101/init.mt6763.rc:root/init.mt6763.rc \
    device/oppo/a83_17101/ueventd.mt6763.rc:root/ueventd.mt6763.rc
