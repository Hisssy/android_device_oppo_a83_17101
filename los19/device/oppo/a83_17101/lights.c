#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include <hardware/lights.h>

static int set_backlight(struct light_device_t *device __unused,
                         const struct light_state_t *state)
{
    if (state->brightnessMode == BRIGHTNESS_MODE_LOW_PERSISTENCE)
        return -ENOSYS;

    const unsigned int color = state->color;
    const unsigned int red = (color >> 16) & 0xff;
    const unsigned int green = (color >> 8) & 0xff;
    const unsigned int blue = color & 0xff;
    const unsigned int level = (77 * red + 150 * green + 29 * blue) >> 8;
    char value[5];
    const int length = snprintf(value, sizeof(value), "%u\n", level);

    int fd = TEMP_FAILURE_RETRY(open("/sys/class/leds/lcd-backlight/brightness",
                                    O_WRONLY | O_CLOEXEC));
    if (fd < 0)
        return -errno;
    ssize_t written = TEMP_FAILURE_RETRY(write(fd, value, length));
    const int result = written < 0 ? -errno : (written == length ? 0 : -EIO);
    close(fd);
    return result;
}

static int close_backlight(struct hw_device_t *device)
{
    free(device);
    return 0;
}

static int open_light(const struct hw_module_t *module, const char *name,
                      struct hw_device_t **out)
{
    if (strcmp(name, LIGHT_ID_BACKLIGHT) != 0)
        return -ENODEV;

    struct light_device_t *device = calloc(1, sizeof(*device));
    if (!device)
        return -ENOMEM;

    device->common.tag = HARDWARE_DEVICE_TAG;
    device->common.version = LIGHTS_DEVICE_API_VERSION_2_0;
    device->common.module = (struct hw_module_t *)module;
    device->common.close = close_backlight;
    device->set_light = set_backlight;
    *out = &device->common;
    return 0;
}

static struct hw_module_methods_t light_methods = {
    .open = open_light,
};

struct hw_module_t HAL_MODULE_INFO_SYM = {
    .tag = HARDWARE_MODULE_TAG,
    .module_api_version = HARDWARE_MODULE_API_VERSION(1, 0),
    .hal_api_version = HARDWARE_HAL_API_VERSION,
    .id = LIGHTS_HARDWARE_MODULE_ID,
    .name = "A83 LCD backlight",
    .author = "A83 device maintainers",
    .methods = &light_methods,
};
