LOCAL_PATH := $(call my-dir)
ifeq ($(TARGET_DEVICE),a83_17101)
# The r20p0 Vulkan ICD and GLES share a single driver for each ABI.
$(foreach lib,lib lib64,\
    $(call symlink-file,$(TARGET_OUT_VENDOR)/$(lib)/egl/libGLES_mali.so,../egl/libGLES_mali.so,$(TARGET_OUT_VENDOR)/$(lib)/hw/vulkan.mt6763.so))
ALL_DEFAULT_INSTALLED_MODULES += $(foreach lib,lib lib64,$(TARGET_OUT_VENDOR)/$(lib)/hw/vulkan.mt6763.so)
endif
