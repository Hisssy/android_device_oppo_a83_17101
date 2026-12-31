#define LOG_TAG "A83RilChannels"
#include <atomic>
#include <cstring>
#include <dlfcn.h>
#include <log/log.h>
#include <new>
#include <pthread.h>

namespace {

// The hash-pinned Pie RFX manager begins with its channel pointer array.
// It retains twelve logical IDs per SIM. A.40 handles SIM2 requests on PROXY_2.
struct SimChannel {
    int extraId;
    int originalId;
    const char* extraPath;
    void* unused = nullptr;
    void* shared = nullptr;
    std::atomic<bool> started{false};
};

SimChannel simChannels[] = {
    {10, 2, "/dev/radio/pttycmd11"},
    {22, 14, "/dev/radio/ptty2cmd11"},
};

template <typename Function>
Function findOriginal(const char* name)
{
    static void* const ril = dlopen("libmtk-ril.so", RTLD_NOW | RTLD_NOLOAD);
    LOG_ALWAYS_FATAL_IF(!ril, "RFX is unavailable: %s", dlerror());
    const auto function = reinterpret_cast<Function>(dlsym(ril, name));
    LOG_ALWAYS_FATAL_IF(!function, "RFX symbol unavailable: %s", name);
    return function;
}

}  // namespace

extern "C" void constructChannel(void* channel, int id, char* path)
    asm("_ZN10RfxChannelC1EiPc");
void constructChannel(void* channel, int id, char* path)
{
    for (auto& sim : simChannels) {
        if (id == sim.extraId && std::strcmp(path, sim.extraPath) == 0) {
            sim.unused = channel;
            return;
        }
    }
    using Constructor = void (*)(void*, int, char*);
    static const auto original = findOriginal<Constructor>("_ZN10RfxChannelC1EiPc");
    original(channel, id, path);
}

extern "C" void constructManager(void* manager) asm("_ZN17RfxChannelManagerC2Ev");
void constructManager(void* manager)
{
    using Constructor = void (*)(void*);
    static const auto original = findOriginal<Constructor>("_ZN17RfxChannelManagerC2Ev");
    original(manager);
    auto channels = static_cast<void**>(manager);

    for (auto& sim : simChannels) {
        if (!sim.unused)
            continue;
        LOG_ALWAYS_FATAL_IF(channels[sim.extraId] != sim.unused || !channels[sim.originalId],
                            "Unexpected RFX channel layout at ID %d", sim.extraId);
        sim.shared = channels[sim.originalId];
        sim.started = false;
        channels[sim.extraId] = sim.shared;
        // RmcCapabilitySwitchRequestHandler locks every channel's mReaderMutex (+40)
        // and mRestartMutex (+80) in a loop; aliasing extraId -> originalId would
        // self-deadlock on non-recursive mutexes.
        auto* context = *reinterpret_cast<char**>(static_cast<char*>(sim.shared) + 32);
        if (context) {
            pthread_mutexattr_t attr;
            pthread_mutexattr_init(&attr);
            pthread_mutexattr_settype(&attr, PTHREAD_MUTEX_RECURSIVE);
            auto* readerMutex = reinterpret_cast<pthread_mutex_t*>(context + 40);
            auto* restartMutex = reinterpret_cast<pthread_mutex_t*>(context + 80);
            pthread_mutex_destroy(readerMutex);
            pthread_mutex_init(readerMutex, &attr);
            pthread_mutex_destroy(restartMutex);
            pthread_mutex_init(restartMutex, &attr);
            pthread_mutexattr_destroy(&attr);
        }
        ::operator delete(sim.unused);
        sim.unused = nullptr;
        ALOGI("RFX channel %d uses PROXY_2 channel %d", sim.extraId, sim.originalId);
    }
}

extern "C" void runChannel(void* channel) asm("_ZN10RfxChannel3runEv");
void runChannel(void* channel)
{
    for (auto& sim : simChannels) {
        if (channel == sim.shared && sim.started.exchange(true))
            return;
    }
    using Run = void (*)(void*);
    static const auto original = findOriginal<Run>("_ZN10RfxChannel3runEv");
    original(channel);
}
