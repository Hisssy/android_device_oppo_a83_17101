DEVICE_PACKAGE_OVERLAYS += vendor/oppo/a83_17101/ims/overlay
PRODUCT_PACKAGES += A83ImsService
PRODUCT_COPY_FILES += \
    vendor/oppo/a83_17101/ims/privapp-permissions-a83-ims.xml:system/etc/permissions/privapp-permissions-a83-ims.xml \
    vendor/oppo/a83_17101/ims/init.a83.ims.rc:vendor/etc/init/init.a83.ims.rc \
    vendor/oppo/a83_17101/ims/init.a83.ims-netid.rc:system/etc/init/init.a83.ims-netid.rc
