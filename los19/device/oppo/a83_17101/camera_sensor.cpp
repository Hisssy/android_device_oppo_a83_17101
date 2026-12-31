#include <android/sensor.h>
#include <stdint.h>

class SensorListener {
public:
    enum SensorTypeEnum {
        SensorType_Acc,
        SensorType_Mag,
        SensorType_Gyro,
        SensorType_Light,
        SensorType_Proxi,
    };

    static SensorListener* createInstance(char const* userName);

    virtual ~SensorListener() = default;
    virtual void destroyInstance() = 0;
    virtual bool setListener(void (*func)(ASensorEvent)) = 0;
    virtual bool enableSensor(SensorTypeEnum sensorType, uint32_t periodInMs) = 0;
    virtual bool disableSensor(SensorTypeEnum sensorType) = 0;
};

namespace {

// A.40's Nougat libgui/libbinder cannot talk to Android 12 servicemanager (missing
// SYST RPC header), causing SensorManager::getInstanceForPackage() to loop forever
// and deadlock FDNode on frame 0. Provide a non-blocking SensorListener shim inside
// the isolated a83_camera linker namespace.
class A83SensorListener final : public SensorListener {
public:
    void destroyInstance() override { delete this; }
    bool setListener(void (*)(ASensorEvent)) override { return true; }
    bool enableSensor(SensorTypeEnum, uint32_t) override { return false; }
    bool disableSensor(SensorTypeEnum) override { return true; }
};

}  // namespace

SensorListener* SensorListener::createInstance(char const*) {
    return new A83SensorListener();
}
