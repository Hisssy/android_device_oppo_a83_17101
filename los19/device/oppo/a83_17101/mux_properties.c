#include <cutils/properties.h>
#include <string.h>

int a83_mux_property_set(const char *name, const char *value)
{
    if (strcmp(name, "ctl.start") == 0 && strcmp(value, "ril-daemon-mtk") == 0)
        return property_set("vendor.ril.mtk", "1");

    if (strcmp(name, "ctl.stop") == 0 && strcmp(value, "ril-daemon") == 0)
        return 0;

    return property_set(name, value);
}
