// SprigCastDesktopAudio: a Mac's desktop sound (everything the Mac plays) for SprigCast, through a Core Audio
// process tap (macOS 14.2 and newer). SprigCast's own sound is left out, as on Windows, so what you listen to
// through SprigCast never comes back into the stream.
//
// With --include-pid N (one or more), it is one app's sound instead (Application Audio): only those processes.
//
// SprigCast starts it and reads its output:
//   stdout: the sound, 32-bit float, two channels side by side (L R L R ...)
//   stderr: one line "format <sample rate> <channels>" once it runs, then only problems
// A process left out that plays no sound yet has no Core Audio object, so the tap can't leave it out. The helper
// looks for it every second and ends with code 9 once it plays, so SprigCast starts it again with it left out
// (the Mac echoed: SprigCast's own listening, started after the tap, came back into the stream, Maple 0.6 build 5).
// It stops when SprigCast closes its stdin (or goes away). macOS asks the person once before any app may record
// what the Mac plays (NSAudioCaptureUsageDescription in Info.plist); until then the sound is silence.
//
// Build: clang -fobjc-arc -O2 -mmacosx-version-min=14.0 -framework Foundation -framework CoreAudio \
//        -framework AudioToolbox -o SprigCastDesktopAudio mac_desktop_audio.m
// (packaging/build_unix.sh; SprigCast's code, not OBS's: Apple's own APIs as Apple documents them.)

#import <AudioToolbox/AudioToolbox.h>
#import <CoreAudio/AudioHardware.h>
#import <CoreAudio/AudioHardwareTapping.h>
#import <CoreAudio/CATapDescription.h>
#import <Foundation/Foundation.h>
#include <errno.h>
#include <poll.h>
#include <signal.h>
#include <stdlib.h>
#include <unistd.h>

static AudioObjectID tap = kAudioObjectUnknown;
static AudioObjectID aggregate = kAudioObjectUnknown;
static AudioDeviceIOProcID proc = NULL;
static volatile sig_atomic_t done = 0;

static void say(NSString *text) {
    fprintf(stderr, "%s\n", text.UTF8String);
    fflush(stderr);
}

static void clean_up(void) {
    if (aggregate != kAudioObjectUnknown && proc != NULL) {
        AudioDeviceStop(aggregate, proc);
        AudioDeviceDestroyIOProcID(aggregate, proc);
    }
    if (aggregate != kAudioObjectUnknown) AudioHardwareDestroyAggregateDevice(aggregate);
    if (tap != kAudioObjectUnknown) AudioHardwareDestroyProcessTap(tap);
}

static void on_signal(int sig) { (void)sig; done = 1; }

// The Core Audio object for a running process, from its process id (0 when it plays no sound yet).
static AudioObjectID process_object(pid_t pid) {
    AudioObjectPropertyAddress where = {kAudioHardwarePropertyTranslatePIDToProcessObject,
                                        kAudioObjectPropertyScopeGlobal, kAudioObjectPropertyElementMain};
    AudioObjectID found = kAudioObjectUnknown;
    UInt32 size = sizeof(found);
    if (AudioObjectGetPropertyData(kAudioObjectSystemObject, &where, sizeof(pid), &pid, &size, &found) != noErr)
        return kAudioObjectUnknown;
    return found;
}

static NSString *default_output_uid(void) {
    AudioObjectPropertyAddress where = {kAudioHardwarePropertyDefaultSystemOutputDevice,
                                        kAudioObjectPropertyScopeGlobal, kAudioObjectPropertyElementMain};
    AudioObjectID device = kAudioObjectUnknown;
    UInt32 size = sizeof(device);
    if (AudioObjectGetPropertyData(kAudioObjectSystemObject, &where, 0, NULL, &size, &device) != noErr) return nil;
    where.mSelector = kAudioDevicePropertyDeviceUID;
    CFStringRef uid = NULL;
    size = sizeof(uid);
    if (AudioObjectGetPropertyData(device, &where, 0, NULL, &size, &uid) != noErr || uid == NULL) return nil;
    return (__bridge_transfer NSString *)uid;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        signal(SIGPIPE, SIG_IGN);  // SprigCast gone: write() fails and the loop ends
        signal(SIGTERM, on_signal);
        signal(SIGINT, on_signal);
        if (@available(macOS 14.2, *)) {
        } else {
            say(@"error: desktop sound needs macOS 14.2 or newer");
            return 2;
        }
        // --exclude-pid N: a process whose sound is left out (SprigCast itself)
        // --include-pid N: only these processes' sound (one app and the processes it started)
        NSMutableArray<NSNumber *> *excluded = [NSMutableArray array];
        NSMutableArray<NSNumber *> *included = [NSMutableArray array];
        NSMutableArray<NSNumber *> *silent = [NSMutableArray array];  // left out, but playing no sound yet
        BOOL only = NO;
        for (int i = 1; i + 1 < argc; i++) {
            BOOL exclude = strcmp(argv[i], "--exclude-pid") == 0, include = strcmp(argv[i], "--include-pid") == 0;
            if (!exclude && !include) continue;
            pid_t pid = (pid_t)atoi(argv[++i]);
            AudioObjectID object = process_object(pid);
            only = only || include;
            if (object != kAudioObjectUnknown) [(include ? included : excluded) addObject:@(object)];
            else if (exclude) [silent addObject:@(pid)];
        }
        if (only && included.count == 0) {
            say(@"error: that app plays no sound yet");
            return 8;
        }
        CATapDescription *description =
            only ? [[CATapDescription alloc] initStereoMixdownOfProcesses:included]
                 : [[CATapDescription alloc] initStereoGlobalTapButExcludeProcesses:excluded];
        description.privateTap = YES;
        description.muteBehavior = CATapUnmuted;  // the Mac still plays everything as before
        OSStatus status = AudioHardwareCreateProcessTap(description, &tap);
        if (status != noErr) {
            say([NSString stringWithFormat:@"error: no process tap (%d)", (int)status]);
            return 3;
        }
        AudioObjectPropertyAddress where = {kAudioTapPropertyFormat, kAudioObjectPropertyScopeGlobal,
                                            kAudioObjectPropertyElementMain};
        AudioStreamBasicDescription format = {0};
        UInt32 size = sizeof(format);
        if (AudioObjectGetPropertyData(tap, &where, 0, NULL, &size, &format) != noErr || format.mSampleRate <= 0) {
            say(@"error: the tap has no format");
            clean_up();
            return 4;
        }
        NSString *output = default_output_uid();
        NSMutableDictionary *settings = [@{
            @kAudioAggregateDeviceNameKey : @"SprigCast desktop sound",
            @kAudioAggregateDeviceUIDKey : [NSUUID UUID].UUIDString,
            @kAudioAggregateDeviceIsPrivateKey : @YES,
            @kAudioAggregateDeviceIsStackedKey : @NO,
            @kAudioAggregateDeviceTapAutoStartKey : @YES,
            @kAudioAggregateDeviceTapListKey : @[ @{
                @kAudioSubTapUIDKey : description.UUID.UUIDString,
                @kAudioSubTapDriftCompensationKey : @YES,
            } ],
        } mutableCopy];
        if (output != nil) {
            settings[@kAudioAggregateDeviceMainSubDeviceKey] = output;
            settings[@kAudioAggregateDeviceSubDeviceListKey] = @[ @{@kAudioSubDeviceUIDKey : output} ];
        }
        status = AudioHardwareCreateAggregateDevice((__bridge CFDictionaryRef)settings, &aggregate);
        if (status != noErr) {
            say([NSString stringWithFormat:@"error: no aggregate device (%d)", (int)status]);
            clean_up();
            return 5;
        }
        const BOOL is_float = (format.mFormatFlags & kAudioFormatFlagIsFloat) && format.mBitsPerChannel == 32;
        if (!is_float) {
            say([NSString stringWithFormat:@"error: the tap gives %u-bit samples, not 32-bit float",
                                           (unsigned)format.mBitsPerChannel]);
            clean_up();
            return 6;
        }
        say([NSString stringWithFormat:@"format %.0f 2", format.mSampleRate]);
        status = AudioDeviceCreateIOProcIDWithBlock(
            &proc, aggregate, NULL,
            ^(const AudioTimeStamp *now, const AudioBufferList *input, const AudioTimeStamp *input_time,
              AudioBufferList *out, const AudioTimeStamp *out_time) {
              (void)now; (void)input_time; (void)out; (void)out_time;
              if (input == NULL || input->mNumberBuffers == 0 || done) return;
              const AudioBuffer *first = &input->mBuffers[0];
              UInt32 frames = first->mNumberChannels ? first->mDataByteSize / (sizeof(float) * first->mNumberChannels) : 0;
              if (frames == 0 || frames > 16384) return;
              static float stereo[16384 * 2];
              const float *a = (const float *)first->mData;
              if (input->mNumberBuffers == 1) {  // one buffer, channels side by side
                  UInt32 channels = first->mNumberChannels;
                  for (UInt32 i = 0; i < frames; i++) {
                      stereo[2 * i] = a[i * channels];
                      stereo[2 * i + 1] = a[i * channels + (channels > 1 ? 1 : 0)];
                  }
              } else {  // one buffer per channel
                  const float *b = (const float *)input->mBuffers[1].mData;
                  for (UInt32 i = 0; i < frames; i++) {
                      stereo[2 * i] = a[i];
                      stereo[2 * i + 1] = b[i];
                  }
              }
              const char *bytes = (const char *)stereo;
              size_t left = (size_t)frames * 2 * sizeof(float);
              while (left > 0) {
                  ssize_t wrote = write(STDOUT_FILENO, bytes, left);
                  if (wrote < 0) {
                      if (errno == EINTR) continue;
                      done = 1;  // SprigCast stopped reading
                      return;
                  }
                  bytes += wrote;
                  left -= (size_t)wrote;
              }
            });
        if (status != noErr || AudioDeviceStart(aggregate, proc) != noErr) {
            say([NSString stringWithFormat:@"error: the tap didn't start (%d)", (int)status]);
            clean_up();
            return 7;
        }
        // Until SprigCast closes stdin (or goes away), or a process left out starts playing sound.
        char scratch[64];
        int code = 0;
        while (!done) {
            struct pollfd input = {STDIN_FILENO, POLLIN, 0};
            int ready = poll(&input, 1, 1000);
            if (ready < 0 && errno != EINTR) break;
            if (ready > 0) {
                ssize_t got = read(STDIN_FILENO, scratch, sizeof(scratch));
                if (got == 0 || (got < 0 && errno != EINTR)) break;
            }
            BOOL plays = NO;
            for (NSNumber *pid in silent) plays = plays || process_object((pid_t)pid.intValue) != kAudioObjectUnknown;
            if (plays) {
                say(@"again: a process left out started playing sound");
                code = 9;
                break;
            }
        }
        clean_up();
        return code;
    }
}
