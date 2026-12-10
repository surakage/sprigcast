// sc::power_now on a Mac (power.h): the power source IOKit says it draws from, and the thermal state macOS gives
// apps (NSProcessInfo).
#include "power.h"

#import <Foundation/Foundation.h>
#include <IOKit/ps/IOPowerSources.h>
#include <IOKit/ps/IOPSKeys.h>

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

}  // namespace sc
