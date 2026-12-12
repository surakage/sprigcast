// sc::power_now on a Mac (power.h): the power source IOKit says it draws from, and the thermal state macOS gives
// apps (NSProcessInfo).
#include "power.h"

#import <Foundation/Foundation.h>
#include <IOKit/ps/IOPowerSources.h>
#include <IOKit/ps/IOPSKeys.h>
#include <CoreGraphics/CoreGraphics.h>

#include <cstdlib>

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
