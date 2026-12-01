/* SprigCastCameraMove: a plugged-in webcam's own pan, tilt and zoom on a Mac (sources/camera_control.py runs it).
 *
 *   SprigCastCameraMove "<camera name>"
 *
 * A Mac's own camera can't turn, but a USB webcam plugged into one can (user 2026-12-01: judge a Mac by what can
 * be plugged into it). macOS has no app-level call for that, so this speaks the USB Video Class's own controls
 * (the Camera Terminal's CT_PANTILT_ABSOLUTE and CT_ZOOM_ABSOLUTE) on the camera's control pipe, which works while
 * SprigCast reads the camera's picture: the requests go to the device, not to whoever opened it. Written from
 * the USB Video Class 1.1/1.5 specifications and Apple's IOKit USB documentation.
 *
 * The camera is found by its name in AVFoundation (the name SprigCast's camera list shows), then its USB device by
 * the location ID in AVFoundation's unique ID ("0x14100000046d0825"), else by vendor and product, else by name.
 *
 * Lines out, on stdout, at start:
 *   range <pan|tilt|zoom> <min> <max> <step> <default>   one per control this camera has
 *   ready                                                 then commands are read
 *   none <why>                                            instead, when the camera can't turn (then it exits)
 * Commands on stdin, one answer line each:
 *   get <control>          -> value <n>  |  error
 *   set <control> <value>  -> ok  |  error
 * It exits when stdin closes. */
#import <AVFoundation/AVFoundation.h>
#import <Foundation/Foundation.h>
#include <IOKit/IOCFPlugIn.h>
#include <IOKit/IOKitLib.h>
#include <IOKit/usb/IOUSBLib.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* UVC: class-specific requests and Camera Terminal control selectors. */
#define UVC_SET_CUR 0x01
#define UVC_GET_CUR 0x81
#define UVC_GET_MIN 0x82
#define UVC_GET_MAX 0x83
#define UVC_GET_RES 0x84
#define UVC_GET_DEF 0x87
#define CT_ZOOM_ABSOLUTE 0x0B
#define CT_PANTILT_ABSOLUTE 0x0D

enum { PAN, TILT, ZOOM, CONTROLS };
static const char *NAMES[CONTROLS] = {"pan", "tilt", "zoom"};

static IOUSBDeviceInterface **dev;
static int opened;
static uint16_t where; /* wIndex: Camera Terminal id << 8 | VideoControl interface number */

static int request(uint8_t type, uint8_t req, uint16_t value, uint16_t index, void *data, uint16_t length) {
    IOUSBDevRequest r = {type, req, value, index, length, data, 0};
    IOReturn rc = (*dev)->DeviceRequest(dev, &r);
    if (rc == kIOReturnNotOpen && !opened) {
        opened = 1; /* some macOS versions want the device opened for this; others refuse that while it's in use */
        if ((*dev)->USBDeviceOpen(dev) == kIOReturnSuccess)
            rc = (*dev)->DeviceRequest(dev, &r);
        else
            opened = 0;
    }
    return rc == kIOReturnSuccess && r.wLenDone == length ? 0 : -1;
}

static int uvc_get(uint8_t req, uint8_t selector, void *data, uint16_t length) {
    return request(0xA1, req, (uint16_t)(selector << 8), where, data, length); /* class, interface, device-to-host */
}

static int uvc_set(uint8_t selector, void *data, uint16_t length) {
    return request(0x21, UVC_SET_CUR, (uint16_t)(selector << 8), where, data, length);
}

static int32_t le32(const uint8_t *p) { return (int32_t)((uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24); }

static void put32(uint8_t *p, int32_t v) {
    uint32_t u = (uint32_t)v;
    p[0] = u & 0xFF; p[1] = (u >> 8) & 0xFF; p[2] = (u >> 16) & 0xFF; p[3] = (u >> 24) & 0xFF;
}

/* One control's value for a request (GET_CUR, GET_MIN, ...). Pan and tilt share one 8-byte control. */
static int read_control(int control, uint8_t req, int32_t *out) {
    if (control == ZOOM) {
        uint8_t b[2];
        if (uvc_get(req, CT_ZOOM_ABSOLUTE, b, 2)) return -1;
        *out = (int32_t)(b[0] | b[1] << 8);
        return 0;
    }
    uint8_t b[8];
    if (uvc_get(req, CT_PANTILT_ABSOLUTE, b, 8)) return -1;
    *out = le32(control == PAN ? b : b + 4);
    return 0;
}

static int write_control(int control, int32_t value) {
    if (control == ZOOM) {
        uint8_t b[2] = {value & 0xFF, (value >> 8) & 0xFF};
        return uvc_set(CT_ZOOM_ABSOLUTE, b, 2);
    }
    uint8_t b[8];
    if (uvc_get(UVC_GET_CUR, CT_PANTILT_ABSOLUTE, b, 8)) return -1; /* the other half stays where it is */
    put32(control == PAN ? b : b + 4, value);
    return uvc_set(CT_PANTILT_ABSOLUTE, b, 8);
}

/* The VideoControl interface and its Camera Terminal, from the device's configuration descriptor. */
static int find_terminal(void) {
    uint8_t head[9];
    if (request(0x80, 6, 2 << 8, 0, head, 9)) return -1; /* GET_DESCRIPTOR (CONFIGURATION 0) */
    uint16_t total = (uint16_t)(head[2] | head[3] << 8);
    if (total < 9) return -1;
    uint8_t *all = malloc(total);
    if (!all) return -1;
    if (request(0x80, 6, 2 << 8, 0, all, total)) { free(all); return -1; }
    int found = -1, video_control = 0, number = 0;
    for (uint16_t at = 0; at + 2 <= total;) {
        uint8_t length = all[at], type = all[at + 1];
        if (length < 2 || at + length > total) break;
        const uint8_t *d = all + at;
        if (type == 4 && length >= 9) { /* INTERFACE */
            number = d[2];
            video_control = d[5] == 0x0E && d[6] == 0x01; /* CC_VIDEO, SC_VIDEOCONTROL */
        } else if (video_control && type == 0x24 && length >= 15 && d[2] == 0x02 &&
                   (d[4] | d[5] << 8) == 0x0201) { /* CS_INTERFACE, VC_INPUT_TERMINAL, ITT_CAMERA */
            where = (uint16_t)(d[3] << 8 | number);
            found = 0;
            break;
        }
        at += length;
    }
    free(all);
    return found;
}

static NSNumber *number_of(io_service_t service, CFStringRef key) {
    CFTypeRef value = IORegistryEntryCreateCFProperty(service, key, kCFAllocatorDefault, 0);
    if (!value) return nil;
    id out = CFBridgingRelease(value);
    return [out isKindOfClass:[NSNumber class]] ? out : nil;
}

static NSString *text_of(io_service_t service, CFStringRef key) {
    CFTypeRef value = IORegistryEntryCreateCFProperty(service, key, kCFAllocatorDefault, 0);
    if (!value) return nil;
    id out = CFBridgingRelease(value);
    return [out isKindOfClass:[NSString class]] ? out : nil;
}

/* The USB device: by location ID, else by vendor and product, else by product name. */
static io_service_t find_usb(uint32_t location, int vendor, int product, NSString *name) {
    io_service_t by_ids = 0, by_name = 0, found = 0;
    const char *classes[] = {"IOUSBHostDevice", kIOUSBDeviceClassName};
    for (int c = 0; c < 2 && !found; c++) {
        io_iterator_t list = 0;
        if (IOServiceGetMatchingServices(kIOMainPortDefault, IOServiceMatching(classes[c]), &list) != KERN_SUCCESS)
            continue;
        io_service_t service;
        while ((service = IOIteratorNext(list))) {
            NSNumber *loc = number_of(service, CFSTR(kUSBDevicePropertyLocationID));
            NSNumber *vid = number_of(service, CFSTR(kUSBVendorID));
            NSNumber *pid = number_of(service, CFSTR(kUSBProductID));
            NSString *shown = text_of(service, CFSTR(kUSBProductString));
            if (location && loc && loc.unsignedIntValue == location) { found = service; break; }
            if (!by_ids && vendor >= 0 && vid && pid && vid.intValue == vendor && pid.intValue == product) {
                by_ids = service; continue;
            }
            if (!by_name && shown && [shown isEqualToString:name]) { by_name = service; continue; }
            IOObjectRelease(service);
        }
        IOObjectRelease(list);
    }
    io_service_t pick = found ? found : by_ids ? by_ids : by_name;
    if (by_ids && by_ids != pick) IOObjectRelease(by_ids);
    if (by_name && by_name != pick) IOObjectRelease(by_name);
    return pick;
}

static int open_device(io_service_t service) {
    IOCFPlugInInterface **plugin = NULL;
    SInt32 score = 0;
    if (IOCreatePlugInInterfaceForService(service, kIOUSBDeviceUserClientTypeID, kIOCFPlugInInterfaceID, &plugin,
                                          &score) != kIOReturnSuccess || !plugin)
        return -1;
    HRESULT rc = (*plugin)->QueryInterface(plugin, CFUUIDGetUUIDBytes(kIOUSBDeviceInterfaceID), (LPVOID *)&dev);
    IODestroyPlugInInterface(plugin);
    return rc == S_OK && dev ? 0 : -1;
}

static int control_named(const char *word) {
    for (int i = 0; i < CONTROLS; i++)
        if (!strcmp(word, NAMES[i])) return i;
    return -1;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        setvbuf(stdout, NULL, _IOLBF, 0);
        if (argc != 2) {
            printf("none usage: SprigCastCameraMove <camera name>\n");
            return 1;
        }
        NSString *name = [NSString stringWithUTF8String:argv[1]];
        AVCaptureDeviceDiscoverySession *session = [AVCaptureDeviceDiscoverySession
            discoverySessionWithDeviceTypes:@[AVCaptureDeviceTypeExternal, AVCaptureDeviceTypeBuiltInWideAngleCamera]
                                  mediaType:AVMediaTypeVideo
                                   position:AVCaptureDevicePositionUnspecified];
        AVCaptureDevice *camera = nil;
        for (AVCaptureDevice *each in session.devices)
            if ([each.localizedName isEqualToString:name]) { camera = each; break; }
        uint32_t location = 0;
        int vendor = -1, product = -1;
        if (camera) {
            /* A USB camera's unique ID: "0x" + location ID (8 hex digits) + vendor (4) + product (4). */
            NSString *unique = camera.uniqueID;
            if ([unique hasPrefix:@"0x"] && unique.length >= 18) {
                location = (uint32_t)strtoul([unique substringWithRange:NSMakeRange(2, 8)].UTF8String, NULL, 16);
                vendor = (int)strtol([unique substringWithRange:NSMakeRange(10, 4)].UTF8String, NULL, 16);
                product = (int)strtol([unique substringWithRange:NSMakeRange(14, 4)].UTF8String, NULL, 16);
            }
        }
        io_service_t service = find_usb(location, vendor, product, name);
        if (!service) {
            printf("none not a USB camera\n");
            return 0;
        }
        int ok = open_device(service);
        IOObjectRelease(service);
        if (ok) {
            printf("none the USB device didn't open\n");
            return 0;
        }
        if (find_terminal()) {
            printf("none no camera controls in its USB description\n");
            return 0;
        }
        int offered = 0;
        for (int c = 0; c < CONTROLS; c++) {
            int32_t lo, hi, step = 1, def = 0;
            if (read_control(c, UVC_GET_MIN, &lo) || read_control(c, UVC_GET_MAX, &hi) || hi <= lo) continue;
            if (read_control(c, UVC_GET_RES, &step) || step <= 0) step = 1;
            if (read_control(c, UVC_GET_DEF, &def)) def = lo;
            printf("range %s %d %d %d %d\n", NAMES[c], lo, hi, step, def);
            offered++;
        }
        if (!offered) {
            printf("none this camera can't pan, tilt or zoom\n");
            return 0;
        }
        printf("ready\n");
        char line[128];
        while (fgets(line, sizeof line, stdin)) {
            char verb[8] = {0}, what[8] = {0};
            int value = 0;
            int got = sscanf(line, "%7s %7s %d", verb, what, &value);
            int control = got >= 2 ? control_named(what) : -1;
            int32_t now;
            if (control >= 0 && !strcmp(verb, "get") && !read_control(control, UVC_GET_CUR, &now))
                printf("value %d\n", now);
            else if (control >= 0 && got == 3 && !strcmp(verb, "set") && !write_control(control, value))
                printf("ok\n");
            else
                printf("error\n");
        }
        if (opened) (*dev)->USBDeviceClose(dev);
        (*dev)->Release(dev);
    }
    return 0;
}
