#include <android/log.h>
#include <dlfcn.h>
#include <errno.h>
#include <hardware/camera3.h>
#include <hardware/gralloc1.h>
#include <pthread.h>
#include <stdbool.h>
#include <string.h>
#include <sync/sync.h>
#include <unistd.h>

static pthread_once_t load_once = PTHREAD_ONCE_INIT;
static const hw_module_t *volla_gralloc;
static hw_module_t camera_gralloc;
static gralloc1_function_pointer_t (*volla_get_function)(gralloc1_device_t *, int32_t);
static int (*volla_extra_query)(buffer_handle_t, int, void *);
static gralloc1_device_t *jpeg_device;

static int32_t lock_ycbcr(gralloc1_device_t *device, buffer_handle_t buffer,
                          uint64_t producer_usage, uint64_t consumer_usage,
                          const gralloc1_rect_t *rect, struct android_ycbcr *layout, int fence) {
    GRALLOC1_PFN_GET_NUM_FLEX_PLANES num_planes =
            (GRALLOC1_PFN_GET_NUM_FLEX_PLANES)volla_get_function(
                    device, GRALLOC1_FUNCTION_GET_NUM_FLEX_PLANES);
    GRALLOC1_PFN_LOCK_FLEX lock_flex =
            (GRALLOC1_PFN_LOCK_FLEX)volla_get_function(device, GRALLOC1_FUNCTION_LOCK_FLEX);
    struct android_flex_plane planes[3] = {{0}};
    struct android_flex_layout flex = { .planes = planes };
    int32_t status = num_planes(device, buffer, &flex.num_planes);
    if (status != GRALLOC1_ERROR_NONE || flex.num_planes != 3) {
        if (fence >= 0)
            close(fence);
        return status != GRALLOC1_ERROR_NONE ? status : GRALLOC1_ERROR_UNSUPPORTED;
    }

    status = lock_flex(device, buffer, producer_usage, consumer_usage, rect, &flex, fence);
    if (status != GRALLOC1_ERROR_NONE)
        return status;

    const struct android_flex_plane *y = &planes[0], *cb = &planes[1], *cr = &planes[2];
    if (flex.format != FLEX_FORMAT_YCbCr || flex.num_planes != 3 ||
        y->component != FLEX_COMPONENT_Y || cb->component != FLEX_COMPONENT_Cb ||
        cr->component != FLEX_COMPONENT_Cr || y->bits_used != 8 || cb->bits_used != 8 ||
        cr->bits_used != 8 || y->bits_per_component != 8 || cb->bits_per_component != 8 ||
        cr->bits_per_component != 8 || !y->top_left || !cb->top_left || !cr->top_left ||
        y->h_increment != 1 || y->v_increment <= 0 || cb->v_increment <= 0 ||
        cb->v_increment != cr->v_increment || cb->h_increment != cr->h_increment ||
        (cb->h_increment != 1 && cb->h_increment != 2)) {
        GRALLOC1_PFN_UNLOCK unlock =
                (GRALLOC1_PFN_UNLOCK)volla_get_function(device, GRALLOC1_FUNCTION_UNLOCK);
        int release_fence = -1;
        unlock(device, buffer, &release_fence);
        if (release_fence >= 0)
            close(release_fence);
        return GRALLOC1_ERROR_UNSUPPORTED;
    }

    *layout = (struct android_ycbcr){
        .y = y->top_left, .cb = cb->top_left, .cr = cr->top_left,
        .ystride = y->v_increment, .cstride = cb->v_increment, .chroma_step = cb->h_increment,
    };
    return GRALLOC1_ERROR_NONE;
}

static int32_t allocate_with_id(gralloc1_device_t *device, gralloc1_buffer_descriptor_t descriptor,
                                uint64_t backing_store __attribute__((unused)),
                                buffer_handle_t *buffer) {
    GRALLOC1_PFN_ALLOCATE allocate =
            (GRALLOC1_PFN_ALLOCATE)volla_get_function(device, GRALLOC1_FUNCTION_ALLOCATE);
    // Volla assigns the backing-store ID when allocating its handle.
    return allocate(device, 1, &descriptor, buffer);
}

static int32_t set_producer_usage(gralloc1_device_t *device,
                                  gralloc1_buffer_descriptor_t descriptor,
                                  uint64_t usage) {
    GRALLOC1_PFN_SET_PRODUCER_USAGE fn =
            (GRALLOC1_PFN_SET_PRODUCER_USAGE)volla_get_function(
                    device, GRALLOC1_FUNCTION_SET_PRODUCER_USAGE);
    // Strip legacy A.40 MTK private usage bits rejected by Mali r20p0 gralloc.
    return fn(device, descriptor, usage & ~0x84000000ULL);
}

static int32_t set_consumer_usage(gralloc1_device_t *device,
                                  gralloc1_buffer_descriptor_t descriptor,
                                  uint64_t usage) {
    GRALLOC1_PFN_SET_CONSUMER_USAGE fn =
            (GRALLOC1_PFN_SET_CONSUMER_USAGE)volla_get_function(
                    device, GRALLOC1_FUNCTION_SET_CONSUMER_USAGE);
    return fn(device, descriptor, usage & ~0x84000000ULL);
}

static gralloc1_function_pointer_t get_function(gralloc1_device_t *device, int32_t descriptor) {
    // These two A.40 slots predate Pie's getLayerCount and validateBufferSize.
    if (descriptor == 22)
        return (gralloc1_function_pointer_t)allocate_with_id;
    if (descriptor == 23)
        return (gralloc1_function_pointer_t)lock_ycbcr;
    if (descriptor == GRALLOC1_FUNCTION_SET_PRODUCER_USAGE)
        return (gralloc1_function_pointer_t)set_producer_usage;
    if (descriptor == GRALLOC1_FUNCTION_SET_CONSUMER_USAGE)
        return (gralloc1_function_pointer_t)set_consumer_usage;
    return volla_get_function(device, descriptor);
}

static int open_gralloc(const hw_module_t *module __attribute__((unused)), const char *id,
                        hw_device_t **device) {
    int status = volla_gralloc->methods->open(volla_gralloc, id, device);
    if (status == 0) {
        // The pinned Volla module allocates a separate device on each open.
        ((gralloc1_device_t *)*device)->getFunction = get_function;
    }
    return status;
}

static hw_module_methods_t methods = { .open = open_gralloc };

static void load_gralloc(void) {
    void *handle = dlopen("/vendor/lib64/hw/gralloc.mt6763.so", RTLD_NOW | RTLD_LOCAL);
    if (!handle) {
        __android_log_print(ANDROID_LOG_ERROR, "A83CameraGralloc", "dlopen: %s", dlerror());
        return;
    }

    hw_module_t *module = dlsym(handle, HAL_MODULE_INFO_SYM_AS_STR);
    if (!module || module->tag != HARDWARE_MODULE_TAG || !module->id ||
        strcmp(module->id, GRALLOC_HARDWARE_MODULE_ID) != 0 ||
        module->module_api_version != HARDWARE_MODULE_API_VERSION(1, 0) ||
        !module->methods || !module->methods->open) {
        __android_log_print(ANDROID_LOG_ERROR, "A83CameraGralloc", "Invalid Volla Gralloc module");
        dlclose(handle);
        return;
    }

    void *extra = dlopen("/vendor/lib64/libgralloc_extra.so", RTLD_NOW | RTLD_LOCAL);
    if (extra)
        volla_extra_query = dlsym(extra, "gralloc_extra_query");
    gralloc1_device_t *probe = NULL;
    if (!volla_extra_query || gralloc1_open(module, &probe) != 0) {
        dlclose(handle);
        return;
    }
    volla_get_function = probe->getFunction;
    bool supported = volla_get_function && volla_get_function(probe, GRALLOC1_FUNCTION_ALLOCATE) &&
            volla_get_function(probe, GRALLOC1_FUNCTION_GET_NUM_FLEX_PLANES) &&
            volla_get_function(probe, GRALLOC1_FUNCTION_LOCK_FLEX) &&
            volla_get_function(probe, GRALLOC1_FUNCTION_UNLOCK);
    if (!supported) {
        gralloc1_close(probe);
        dlclose(handle);
        return;
    }

    camera_gralloc = *module;
    camera_gralloc.methods = &methods;
    camera_gralloc.dso = handle;
    volla_gralloc = module;
    jpeg_device = probe;
}

int a83_get_alloc(const char *id, const hw_module_t **result) {
    if (!id || !result || strcmp(id, GRALLOC_HARDWARE_MODULE_ID) != 0)
        return -EINVAL;

    pthread_once(&load_once, load_gralloc);
    if (!volla_gralloc)
        return -ENODEV;
    *result = &camera_gralloc;
    return 0;
}

// A.40 libui_ext references this singleton in addition to the C extra functions.
_Static_assert(sizeof(pthread_mutex_t) == 40, "A.40 GraphicBufferExtra lock layout");
pthread_mutex_t extra_lock
    __asm__("_ZN7android9SingletonINS_18GraphicBufferExtraEE5sLockE") = PTHREAD_MUTEX_INITIALIZER;
void *extra_instance __asm__("_ZN7android9SingletonINS_18GraphicBufferExtraEE9sInstanceE");

void extra_init(void *) __asm__("_ZN7android18GraphicBufferExtraC1Ev");
void extra_init(void *self __attribute__((unused))) {}

int extra_query(void *, buffer_handle_t, int, void *)
    __asm__("_ZN7android18GraphicBufferExtra5queryEPK13native_handle29GRALLOC_EXTRA_ATTRIBUTE_QUERYPv");
int extra_query(void *self __attribute__((unused)), buffer_handle_t buffer, int attribute,
                void *value) {
    pthread_once(&load_once, load_gralloc);
    return volla_extra_query ? volla_extra_query(buffer, attribute, value) : -ENODEV;
}

// A.40 sometimes counts up to seven trailing bytes in its prefixed
// JPEG size. Only inspect the bounded tail of a confirmed prefixed BLOB.
static size_t normalize_prefixed_jpeg(uint8_t *bytes, size_t size) {
    const size_t prefix = 8;
    if (size < prefix + 4 || (bytes[0] == 0xff && bytes[1] == 0xd8) ||
            bytes[prefix] != 0xff || bytes[prefix + 1] != 0xd8)
        return size;

    for (size_t end = size; end >= prefix + 4 && size - end < 8; --end) {
        if (bytes[end - 2] != 0xff || bytes[end - 1] != 0xd9)
            continue;
        size_t payload = end - prefix;
        memmove(bytes, bytes + prefix, payload);
        memset(bytes + payload, 0, size - payload);
        return payload;
    }
    return size;
}

void a83_normalize_jpeg(buffer_handle_t buffer, int *release_fence) {
    pthread_once(&load_once, load_gralloc);
    if (!jpeg_device)
        return;
    GRALLOC1_PFN_GET_DIMENSIONS dimensions = (GRALLOC1_PFN_GET_DIMENSIONS)
            volla_get_function(jpeg_device, GRALLOC1_FUNCTION_GET_DIMENSIONS);
    GRALLOC1_PFN_LOCK lock = (GRALLOC1_PFN_LOCK)
            volla_get_function(jpeg_device, GRALLOC1_FUNCTION_LOCK);
    GRALLOC1_PFN_UNLOCK unlock = (GRALLOC1_PFN_UNLOCK)
            volla_get_function(jpeg_device, GRALLOC1_FUNCTION_UNLOCK);
    uint32_t width = 0, height = 0;
    if (!dimensions || !lock || !unlock || dimensions(jpeg_device, buffer, &width, &height) != 0 ||
            height != 1 || width < sizeof(camera3_jpeg_blob_t) + 12 || width > INT32_MAX)
        return;
    if (*release_fence >= 0 && sync_wait(*release_fence, 1000) != 0)
        return;

    const gralloc1_rect_t rect = { .width = width, .height = 1 };
    void *mapped = NULL;
    if (lock(jpeg_device, buffer, GRALLOC1_PRODUCER_USAGE_CPU_READ_OFTEN |
             GRALLOC1_PRODUCER_USAGE_CPU_WRITE_OFTEN, 0, &rect, &mapped, -1) != 0)
        return;
    if (mapped) {
        uint8_t *bytes = mapped;
        size_t footer_offset = width - sizeof(camera3_jpeg_blob_t);
        camera3_jpeg_blob_t footer;
        memcpy(&footer, bytes + footer_offset, sizeof(footer));
        size_t size = footer.jpeg_size;
        if (footer.jpeg_blob_id == CAMERA3_JPEG_BLOB_ID && size <= footer_offset) {
            size_t payload = normalize_prefixed_jpeg(bytes, size);
            if (payload != size) {
                footer.jpeg_size = payload;
                memcpy(bytes + footer_offset, &footer, sizeof(footer));
            }
        }
    }
    int cpu_fence = -1;
    unlock(jpeg_device, buffer, &cpu_fence);
    if (cpu_fence >= 0) {
        if (*release_fence >= 0)
            close(*release_fence);
        *release_fence = cpu_fence;
    }
}
