/* SprigCast Camera on a Mac: a Core Media I/O camera extension (a system extension inside SprigCast.app,
 * Contents/Library/SystemExtensions). Apps that list webcams (FaceTime, Zoom, browsers, TikTok LIVE Studio) see
 * "SprigCast Camera".
 *
 * The camera has two streams. "SprigCast Camera" is the one apps watch. "SprigCast Feed" is a sink stream:
 * SprigCast's feed helper (mac_camera_feed.m) puts each frame into it, and every frame that comes in goes out to
 * the apps watching. While nothing is fed, apps see a dark picture instead of a frozen one.
 *
 * The feed stream also carries "wtch" ("1" while an app watches, else "0"), so SprigCast makes no camera frames
 * when nobody is looking. The extension runs sandboxed as its own user (_cmiodalassistants): it shares nothing with
 * SprigCast but these two streams. Built and signed by packaging/build_unix.sh and macos_sign.sh. */
#import <CoreMediaIO/CMIOExtension.h>
#import <CoreMedia/CoreMedia.h>
#import <CoreVideo/CoreVideo.h>
#import <Foundation/Foundation.h>
#import <IOKit/audio/IOAudioTypes.h>
#include <os/log.h>

/* Shared with mac_camera_feed.m: the device it looks for, and the feed stream's name and "watched" property. */
static NSString *const kDeviceID = @"5C6A2E4D-7B1F-4E38-9A0C-3D8F61B2C7E5";
static NSString *const kSourceID = @"9E2B4F71-3C5A-4D86-B0E1-7A4C2D9F5B13";
static NSString *const kSinkID = @"2D7F9A35-6E1C-4B08-8F4A-C1E35B7D9062";
static NSString *const kName = @"SprigCast Camera";
static NSString *const kFeedName = @"SprigCast Feed";
static CMIOExtensionProperty const kWatched = @"4cc_wtch_glob_0000";
static const int32_t kWidth = 1920, kHeight = 1080, kFps = 30;
static const uint64_t kIdleNs = 500ull * NSEC_PER_MSEC;  /* no frame for this long: the dark picture */

static os_log_t say;

static uint64_t now_ns(void) {
    return (uint64_t)(CMTimeGetSeconds(CMClockGetTime(CMClockGetHostTimeClock())) * NSEC_PER_SEC);
}

/* BT.709 limited range: what SprigCast's NV12 frames are (output/virtualcam.py). */
static NSDictionary *colors(void) {
    return @{(__bridge NSString *)kCMFormatDescriptionExtension_ColorPrimaries:
                 (__bridge NSString *)kCMFormatDescriptionColorPrimaries_ITU_R_709_2,
             (__bridge NSString *)kCMFormatDescriptionExtension_TransferFunction:
                 (__bridge NSString *)kCMFormatDescriptionTransferFunction_ITU_R_709_2,
             (__bridge NSString *)kCMFormatDescriptionExtension_YCbCrMatrix:
                 (__bridge NSString *)kCMFormatDescriptionYCbCrMatrix_ITU_R_709_2};
}

@class SCDevice;

/* One stream: the one apps watch (source) or the one SprigCast feeds (sink). */
@interface SCStream : NSObject <CMIOExtensionStreamSource>
@property(nonatomic, weak) SCDevice *device;
@property(nonatomic) BOOL sink;
@property(nonatomic, strong) CMIOExtensionStream *stream;
@property(nonatomic, strong) CMIOExtensionStreamFormat *format;
@end

@interface SCDevice : NSObject <CMIOExtensionDeviceSource>
@property(nonatomic, strong) CMIOExtensionDevice *device;
@property(nonatomic, strong) SCStream *source;
@property(nonatomic, strong) SCStream *sink;
- (void)sourceStarted:(BOOL)on;
- (void)sinkStarted:(BOOL)on client:(CMIOExtensionClient *)client;
@end

@implementation SCStream

- (NSArray<CMIOExtensionStreamFormat *> *)formats {
    return @[ self.format ];
}

- (NSSet<CMIOExtensionProperty> *)availableProperties {
    NSMutableSet *props = [NSMutableSet setWithObjects:CMIOExtensionPropertyStreamActiveFormatIndex,
                                                       CMIOExtensionPropertyStreamFrameDuration, nil];
    if (self.sink) {
        [props addObjectsFromArray:@[ CMIOExtensionPropertyStreamSinkBufferQueueSize,
                                      CMIOExtensionPropertyStreamSinkBuffersRequiredForStartup, kWatched ]];
    }
    return props;
}

- (CMIOExtensionStreamProperties *)streamPropertiesForProperties:(NSSet<CMIOExtensionProperty> *)properties
                                                           error:(NSError **)outError {
    CMIOExtensionStreamProperties *props = [CMIOExtensionStreamProperties streamPropertiesWithDictionary:@{}];
    if ([properties containsObject:CMIOExtensionPropertyStreamActiveFormatIndex]) props.activeFormatIndex = @0;
    if ([properties containsObject:CMIOExtensionPropertyStreamFrameDuration]) {
        props.frameDuration = CFBridgingRelease(CMTimeCopyAsDictionary(CMTimeMake(1, kFps), kCFAllocatorDefault));
    }
    if (self.sink) {
        if ([properties containsObject:CMIOExtensionPropertyStreamSinkBufferQueueSize]) props.sinkBufferQueueSize = @1;
        if ([properties containsObject:CMIOExtensionPropertyStreamSinkBuffersRequiredForStartup]) {
            props.sinkBuffersRequiredForStartup = @1;
        }
        if ([properties containsObject:kWatched]) {
            [props setPropertyState:[CMIOExtensionPropertyState propertyStateWithValue:[self.device watchedText]]
                        forProperty:kWatched];
        }
    }
    return props;
}

- (BOOL)setStreamProperties:(CMIOExtensionStreamProperties *)streamProperties error:(NSError **)outError {
    return YES;  /* one format at one rate: nothing to change */
}

- (BOOL)authorizedToStartStreamForClient:(CMIOExtensionClient *)client {
    if (self.sink) [self.device sinkStarted:NO client:client];  /* remembered, started below */
    return YES;
}

- (BOOL)startStreamAndReturnError:(NSError **)outError {
    if (self.sink) [self.device sinkStarted:YES client:nil];
    else [self.device sourceStarted:YES];
    return YES;
}

- (BOOL)stopStreamAndReturnError:(NSError **)outError {
    if (self.sink) [self.device sinkStarted:NO client:nil];
    else [self.device sourceStarted:NO];
    return YES;
}

@end

@interface SCDevice ()
- (NSString *)watchedText;
@end

@implementation SCDevice {
    dispatch_queue_t _queue;
    dispatch_source_t _timer;
    CMFormatDescriptionRef _description;
    CVPixelBufferRef _dark;
    int _watching;          /* apps watching the source stream */
    BOOL _feeding;          /* SprigCast's feed stream is started */
    BOOL _asking;           /* a consume request is out */
    CMIOExtensionClient *_feeder;
    uint64_t _lastFrame;
}

- (instancetype)init {
    if (!(self = [super init])) return nil;
    _queue = dispatch_queue_create("com.slothbloom.sprigcast.camera", DISPATCH_QUEUE_SERIAL);
    CMVideoFormatDescriptionCreate(kCFAllocatorDefault, kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange, kWidth,
                                   kHeight, (__bridge CFDictionaryRef)colors(), &_description);
    NSDictionary *attrs = @{(__bridge NSString *)kCVPixelBufferIOSurfacePropertiesKey: @{}};
    CVPixelBufferCreate(kCFAllocatorDefault, kWidth, kHeight, kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange,
                        (__bridge CFDictionaryRef)attrs, &_dark);
    if (_dark) {
        /* Black in limited range: Y 16, Cb and Cr 128. */
        CVPixelBufferLockBaseAddress(_dark, 0);
        for (size_t plane = 0; plane < 2; plane++) {
            memset(CVPixelBufferGetBaseAddressOfPlane(_dark, plane), plane ? 128 : 16,
                   CVPixelBufferGetBytesPerRowOfPlane(_dark, plane) * CVPixelBufferGetHeightOfPlane(_dark, plane));
        }
        CVPixelBufferUnlockBaseAddress(_dark, 0);
        CVBufferSetAttachments(_dark, (__bridge CFDictionaryRef)colors(), kCVAttachmentMode_ShouldPropagate);
    }

    _device = [[CMIOExtensionDevice alloc] initWithLocalizedName:kName
                                                        deviceID:[[NSUUID alloc] initWithUUIDString:kDeviceID]
                                                  legacyDeviceID:kDeviceID
                                                          source:self];
    CMIOExtensionStreamFormat *format = [CMIOExtensionStreamFormat streamFormatWithFormatDescription:_description
                                                                                   maxFrameDuration:CMTimeMake(1, kFps)
                                                                                   minFrameDuration:CMTimeMake(1, kFps)
                                                                                validFrameDurations:nil];
    _source = [self stream:kName id:kSourceID sink:NO format:format];
    _sink = [self stream:kFeedName id:kSinkID sink:YES format:format];
    NSError *error = nil;
    if (![_device addStream:_source.stream error:&error] || ![_device addStream:_sink.stream error:&error]) {
        os_log_error(say, "SprigCast Camera: a stream wasn't added (%{public}@)", error.localizedDescription);
    }

    _timer = dispatch_source_create(DISPATCH_SOURCE_TYPE_TIMER, 0, 0, _queue);
    dispatch_source_set_timer(_timer, DISPATCH_TIME_NOW, NSEC_PER_SEC / kFps, NSEC_PER_SEC / 1000);
    __weak SCDevice *weakSelf = self;
    dispatch_source_set_event_handler(_timer, ^{ [weakSelf tick]; });
    dispatch_resume(_timer);
    return self;
}

- (SCStream *)stream:(NSString *)name id:(NSString *)uid sink:(BOOL)sink format:(CMIOExtensionStreamFormat *)format {
    SCStream *s = [[SCStream alloc] init];
    s.device = self;
    s.sink = sink;
    s.format = format;
    s.stream = [[CMIOExtensionStream alloc]
        initWithLocalizedName:name
                     streamID:[[NSUUID alloc] initWithUUIDString:uid]
                    direction:sink ? CMIOExtensionStreamDirectionSink : CMIOExtensionStreamDirectionSource
                    clockType:CMIOExtensionStreamClockTypeHostTime
                       source:s];
    return s;
}

- (NSString *)watchedText {
    /* Read off _queue (CMIO asks on its own queue): a plain int read, changed only on _queue. */
    return _watching > 0 ? @"1" : @"0";
}

- (void)tellWatched {
    NSString *text = _watching > 0 ? @"1" : @"0";
    [_sink.stream notifyPropertiesChanged:@{kWatched: [CMIOExtensionPropertyState propertyStateWithValue:text]}];
}

- (void)sourceStarted:(BOOL)on {
    dispatch_async(_queue, ^{
        self->_watching = on ? self->_watching + 1 : MAX(0, self->_watching - 1);
        os_log(say, "SprigCast Camera: %{public}s (%d watching)", on ? "an app started watching" : "an app stopped",
               self->_watching);
        [self tellWatched];
    });
}

- (void)sinkStarted:(BOOL)on client:(CMIOExtensionClient *)client {
    dispatch_async(_queue, ^{
        if (client) {
            self->_feeder = client;
            return;
        }
        self->_feeding = on;
        if (!on) self->_feeder = nil;
        os_log(say, "SprigCast Camera: SprigCast's feed %{public}s", on ? "started" : "stopped");
    });
}

/* On _queue, kFps times a second: take what SprigCast fed, and keep the apps' picture going. */
- (void)tick {
    if (_feeding && _feeder && !_asking) {
        _asking = YES;
        __weak SCDevice *weakSelf = self;
        [_sink.stream consumeSampleBufferFromClient:_feeder
                                  completionHandler:^(CMSampleBufferRef buffer, uint64_t sequence,
                                                      CMIOExtensionStreamDiscontinuityFlags discontinuity,
                                                      BOOL more, NSError *error) {
            SCDevice *me = weakSelf;
            if (!me) return;
            if (buffer) CFRetain(buffer);
            dispatch_async(me->_queue, ^{
                me->_asking = NO;
                if (!buffer) return;
                uint64_t t = now_ns();
                me->_lastFrame = t;
                if (me->_watching > 0) {
                    [me->_source.stream sendSampleBuffer:buffer
                                           discontinuity:CMIOExtensionStreamDiscontinuityFlagNone
                                   hostTimeInNanoseconds:t];
                }
                CMIOExtensionScheduledOutput *done =
                    [[CMIOExtensionScheduledOutput alloc] initWithSequenceNumber:sequence hostTimeInNanoseconds:t];
                [me->_sink.stream notifyScheduledOutputChanged:done];
                CFRelease(buffer);
            });
        }];
    }
    uint64_t t = now_ns();
    if (_watching > 0 && _dark && t - _lastFrame > kIdleNs) [self sendDark:t];
}

- (void)sendDark:(uint64_t)t {
    CMSampleTimingInfo timing = {CMTimeMake(1, kFps), CMTimeMake((int64_t)t, NSEC_PER_SEC), kCMTimeInvalid};
    CMSampleBufferRef buffer = NULL;
    if (CMSampleBufferCreateReadyWithImageBuffer(kCFAllocatorDefault, _dark, _description, &timing, &buffer) == noErr) {
        [_source.stream sendSampleBuffer:buffer
                           discontinuity:CMIOExtensionStreamDiscontinuityFlagNone
                   hostTimeInNanoseconds:t];
        CFRelease(buffer);
    }
}

- (NSSet<CMIOExtensionProperty> *)availableProperties {
    return [NSSet setWithObjects:CMIOExtensionPropertyDeviceTransportType, CMIOExtensionPropertyDeviceModel, nil];
}

- (CMIOExtensionDeviceProperties *)devicePropertiesForProperties:(NSSet<CMIOExtensionProperty> *)properties
                                                           error:(NSError **)outError {
    CMIOExtensionDeviceProperties *props = [CMIOExtensionDeviceProperties devicePropertiesWithDictionary:@{}];
    if ([properties containsObject:CMIOExtensionPropertyDeviceTransportType]) {
        props.transportType = @(kIOAudioDeviceTransportTypeVirtual);
    }
    if ([properties containsObject:CMIOExtensionPropertyDeviceModel]) props.model = kName;
    return props;
}

- (BOOL)setDeviceProperties:(CMIOExtensionDeviceProperties *)deviceProperties error:(NSError **)outError {
    return YES;
}

@end

@interface SCProvider : NSObject <CMIOExtensionProviderSource>
@property(nonatomic, strong) CMIOExtensionProvider *provider;
@property(nonatomic, strong) SCDevice *device;
@end

@implementation SCProvider

- (instancetype)init {
    if (!(self = [super init])) return nil;
    _provider = [CMIOExtensionProvider providerWithSource:self clientQueue:nil];
    _device = [[SCDevice alloc] init];
    NSError *error = nil;
    if (![_provider addDevice:_device.device error:&error]) {
        os_log_error(say, "SprigCast Camera: the device wasn't added (%{public}@)", error.localizedDescription);
    }
    return self;
}

- (BOOL)connectClient:(CMIOExtensionClient *)client error:(NSError **)outError {
    return YES;
}

- (void)disconnectClient:(CMIOExtensionClient *)client {
}

- (NSSet<CMIOExtensionProperty> *)availableProperties {
    return [NSSet setWithObjects:CMIOExtensionPropertyProviderName, CMIOExtensionPropertyProviderManufacturer, nil];
}

- (CMIOExtensionProviderProperties *)providerPropertiesForProperties:(NSSet<CMIOExtensionProperty> *)properties
                                                               error:(NSError **)outError {
    CMIOExtensionProviderProperties *props = [CMIOExtensionProviderProperties providerPropertiesWithDictionary:@{}];
    if ([properties containsObject:CMIOExtensionPropertyProviderName]) props.name = kName;
    if ([properties containsObject:CMIOExtensionPropertyProviderManufacturer]) props.manufacturer = @"SlothBloom";
    return props;
}

- (BOOL)setProviderProperties:(CMIOExtensionProviderProperties *)providerProperties error:(NSError **)outError {
    return YES;
}

@end

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        say = os_log_create("com.slothbloom.sprigcast.camera", "camera");
        SCProvider *provider = [[SCProvider alloc] init];
        [CMIOExtensionProvider startServiceWithProvider:provider.provider];
        os_log(say, "SprigCast Camera: ready");
        CFRunLoopRun();
    }
    return 0;
}
