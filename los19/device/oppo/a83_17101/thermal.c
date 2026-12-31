#include <dirent.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>

#include <hardware/thermal.h>

#define THERMAL_DIR "/sys/class/thermal"

static float read_temperature(const char *zone)
{
    char path[320];
    snprintf(path, sizeof(path), THERMAL_DIR "/%s/temp", zone);
    FILE *file = fopen(path, "re");
    if (!file)
        return UNKNOWN_TEMPERATURE;

    int milli_celsius;
    int parsed = fscanf(file, "%d", &milli_celsius);
    fclose(file);
    if (parsed != 1 || milli_celsius < -40000 || milli_celsius > 150000)
        return UNKNOWN_TEMPERATURE;
    return milli_celsius / 1000.0f;
}

static ssize_t get_temperatures(thermal_module_t *module __unused,
                                temperature_t *list, size_t size)
{
    temperature_t temperatures[] = {
        {DEVICE_TEMPERATURE_CPU, "CPU", UNKNOWN_TEMPERATURE, UNKNOWN_TEMPERATURE,
         UNKNOWN_TEMPERATURE, UNKNOWN_TEMPERATURE},
        {DEVICE_TEMPERATURE_GPU, "GPU", UNKNOWN_TEMPERATURE, UNKNOWN_TEMPERATURE,
         UNKNOWN_TEMPERATURE, UNKNOWN_TEMPERATURE},
        {DEVICE_TEMPERATURE_BATTERY, "Battery", UNKNOWN_TEMPERATURE, UNKNOWN_TEMPERATURE,
         UNKNOWN_TEMPERATURE, UNKNOWN_TEMPERATURE},
    };
    const size_t count = sizeof(temperatures) / sizeof(temperatures[0]);
    if (!list)
        return count;

    DIR *dir = opendir(THERMAL_DIR);
    if (!dir)
        return -errno;

    float aggregate = UNKNOWN_TEMPERATURE;
    struct dirent *entry;
    while ((entry = readdir(dir)) != NULL) {
        if (strncmp(entry->d_name, "thermal_zone", 12) != 0)
            continue;

        char path[320];
        char kind[32];
        snprintf(path, sizeof(path), THERMAL_DIR "/%s/type", entry->d_name);
        FILE *file = fopen(path, "re");
        if (!file)
            continue;
        int parsed = fscanf(file, "%31s", kind);
        fclose(file);
        if (parsed != 1)
            continue;

        if (strcmp(kind, "cpu-thermal") == 0)
            temperatures[0].current_value = read_temperature(entry->d_name);
        else if (strcmp(kind, "gpu-thermal") == 0)
            temperatures[1].current_value = read_temperature(entry->d_name);
        else if (strcmp(kind, "mtktsbattery") == 0)
            temperatures[2].current_value = read_temperature(entry->d_name);
        else if (strcmp(kind, "mtktscpu") == 0)
            aggregate = read_temperature(entry->d_name);
    }

    closedir(dir);
    /* Pre-split kernels expose only the SoC maximum. Never use it as GPU. */
    if (temperatures[0].current_value == UNKNOWN_TEMPERATURE)
        temperatures[0].current_value = aggregate;
    if (temperatures[0].current_value == UNKNOWN_TEMPERATURE &&
        temperatures[1].current_value == UNKNOWN_TEMPERATURE &&
        temperatures[2].current_value == UNKNOWN_TEMPERATURE)
        return -ENODATA;
    for (size_t i = 0; i < count && i < size; ++i)
        list[i] = temperatures[i];
    return count;
}

static struct hw_module_methods_t methods;

thermal_module_t HAL_MODULE_INFO_SYM = {
    .common = {
        .tag = HARDWARE_MODULE_TAG,
        .module_api_version = THERMAL_HARDWARE_MODULE_API_VERSION_0_1,
        .hal_api_version = HARDWARE_HAL_API_VERSION,
        .id = THERMAL_HARDWARE_MODULE_ID,
        .name = "A83 Thermal HAL",
        .author = "A83 device maintainers",
        .methods = &methods,
    },
    .getTemperatures = get_temperatures,
};
