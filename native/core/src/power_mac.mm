// sc::power_now on a Mac (power.h): the power source IOKit says it draws from, and the thermal state macOS gives
// apps (NSProcessInfo).
#include "power.h"
#include "sprigcore.h"

#import <Foundation/Foundation.h>
#include <IOKit/ps/IOPowerSources.h>
#include <IOKit/ps/IOPSKeys.h>
#include <CoreGraphics/CoreGraphics.h>
#include <IOKit/IOKitLib.h>

#include <algorithm>
#include <cstdlib>
#include <cstring>
#include <string>

namespace sc {

int power_now() {
    int state = 0;
    @autoreleasepool {
        CFTypeRef info = IOPSCopyPowerSourcesInfo();
        if (info) {
            CFStringRef from = IOPSGetProvidingPowerSourceType(info);
            if (from && CFStringCompare(from, CFSTR(kIOPMBatteryPowerKey), 0) == kCFCompareEqualTo)
                state |= POWER_BATTERY;
            CFRelease(info);
        }
        const NSProcessInfoThermalState heat = [NSProcessInfo processInfo].thermalState;
        if (heat == NSProcessInfoThermalStateSerious || heat == NSProcessInfoThermalStateCritical) state |= POWER_HOT;
    }
    return state;
}

bool screens_asleep() {
    static const bool on = [] {
        const char *off = std::getenv("SPRIGCAST_NO_SCREEN_SLEEP_WAIT");
        return !(off && *off && *off != '0');
    }();
    if (!on) return false;
    CGDirectDisplayID shown[16];
    uint32_t count = 0;
    if (CGGetOnlineDisplayList(16, shown, &count) != kCGErrorSuccess || count == 0) return false;
    for (uint32_t i = 0; i < count; ++i)
        if (!CGDisplayIsAsleep(shown[i])) return false;
    return true;
}

}  // namespace sc

// How busy each graphics chip is, read from IOKit in this process: what `ioreg -c IOAccelerator` prints, without
// starting it. app/doctor.py started ioreg every few seconds, and each fork of SprigCast's big Python process held
// the frame thread up: 28 of 28 late frames in 60 s came right after one (Maple, build 18, 2018 MacBook Pro). Writes
// the same shape ioreg does, so doctor.py reads it as before: a "+-o <name>" line, then the figures, per chip.
extern "C" SC_API int sc_mac_gpu_cards(char *out, int size) {
    if (!out || size <= 0) return SC_ERR_ARGUMENT;
    out[0] = 0;
    std::string text;
    int count = 0;
    io_iterator_t found = 0;
    if (IOServiceGetMatchingServices(MACH_PORT_NULL, IOServiceMatching("IOAccelerator"), &found) != KERN_SUCCESS)
        return SC_ERR_DEVICE;
    for (io_object_t chip = IOIteratorNext(found); chip; chip = IOIteratorNext(found)) {
        io_name_t name = {};
        if (IORegistryEntryGetName(chip, name) != KERN_SUCCESS) std::strcpy(name, "graphics");
        CFTypeRef stats = IORegistryEntryCreateCFProperty(chip, CFSTR("PerformanceStatistics"), kCFAllocatorDefault, 0);
        if (stats && CFGetTypeID(stats) == CFDictionaryGetTypeID()) {
            std::string figures;
            for (const char *key : {"Device Utilization %", "GPU Activity(%)"}) {
                CFStringRef k = CFStringCreateWithCString(kCFAllocatorDefault, key, kCFStringEncodingUTF8);
                const void *v = k ? CFDictionaryGetValue(static_cast<CFDictionaryRef>(stats), k) : nullptr;
                long n = 0;
                if (v && CFGetTypeID(v) == CFNumberGetTypeID() &&
                    CFNumberGetValue(static_cast<CFNumberRef>(v), kCFNumberLongType, &n))
                    figures += "  \"" + std::string(key) + "\" = " + std::to_string(n) + "\n";
                if (k) CFRelease(k);
            }
            if (!figures.empty()) {
                text += "+-o " + std::string(name) + "\n" + figures;
                ++count;
            }
        }
        if (stats) CFRelease(stats);
        IOObjectRelease(chip);
    }
    IOObjectRelease(found);
    const size_t n = std::min(text.size(), static_cast<size_t>(size - 1));
    std::memcpy(out, text.data(), n);
    out[n] = 0;
    return count;
}
