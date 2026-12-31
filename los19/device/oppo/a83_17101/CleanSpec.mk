# The old duplicate wpa_supplicant rule installed these outside the product
# file list, so the normal incremental install cleanup cannot remove them.
ifeq ($(TARGET_DEVICE),a83_17101)
$(call add-clean-step, rm -f $(PRODUCT_OUT)/vendor/lib64/android.hardware.wifi.supplicant@1.4.so)
endif
