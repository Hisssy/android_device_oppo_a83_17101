#include <dlfcn.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

// Android 10 Bionic's private bionic_malloc.h.
enum {
    M_GET_MALLOC_LEAK_INFO = 6,
    M_FREE_MALLOC_LEAK_INFO = 7,
};

struct malloc_leak_info {
    uint8_t *buffer;
    size_t overall_size;
    size_t info_size;
    size_t total_memory;
    size_t backtrace_size;
};

typedef bool (*mallopt_func)(int, void *, size_t);

void get_malloc_leak_info(uint8_t **buffer, size_t *overall_size, size_t *info_size,
                          size_t *total_memory, size_t *backtrace_size) {
    if (!buffer || !overall_size || !info_size || !total_memory || !backtrace_size)
        return;
    struct malloc_leak_info info = {0};
    mallopt_func mallopt = (mallopt_func)dlsym(RTLD_DEFAULT, "android_mallopt");
    if (mallopt && !mallopt(M_GET_MALLOC_LEAK_INFO, &info, sizeof(info)))
        info = (struct malloc_leak_info){0};
    *buffer = info.buffer;
    *overall_size = info.overall_size;
    *info_size = info.info_size;
    *total_memory = info.total_memory;
    *backtrace_size = info.backtrace_size;
}

void free_malloc_leak_info(uint8_t *buffer) {
    mallopt_func mallopt = (mallopt_func)dlsym(RTLD_DEFAULT, "android_mallopt");
    struct malloc_leak_info info = {.buffer = buffer};
    if (buffer && mallopt)
        mallopt(M_FREE_MALLOC_LEAK_INFO, &info, sizeof(info));
}
