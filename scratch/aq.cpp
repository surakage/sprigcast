// What playing sound leaves behind: AudioQueue as SprigCast has it, with bigger buffers, on a run loop, and AUHAL.
#include <AudioToolbox/AudioToolbox.h>
#include <AudioUnit/AudioUnit.h>
#include <CoreFoundation/CoreFoundation.h>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <malloc/malloc.h>
#include <thread>
#include <dispatch/dispatch.h>
#include <pthread.h>
static std::atomic<long> calls{0};
static malloc_statistics_t now() { malloc_statistics_t s{}; malloc_zone_statistics(nullptr, &s); return s; }
static void wants(void *, AudioQueueRef q, AudioQueueBufferRef b) { std::memset(b->mAudioData, 0, b->mAudioDataBytesCapacity); b->mAudioDataByteSize = b->mAudioDataBytesCapacity; ++calls; AudioQueueEnqueueBuffer(q, b, 0, nullptr); }
static AudioStreamBasicDescription form() { AudioStreamBasicDescription f{}; f.mSampleRate = 48000; f.mFormatID = kAudioFormatLinearPCM; f.mFormatFlags = kLinearPCMFormatFlagIsFloat | kLinearPCMFormatFlagIsPacked; f.mBytesPerPacket = f.mBytesPerFrame = 8; f.mFramesPerPacket = 1; f.mChannelsPerFrame = 2; f.mBitsPerChannel = 32; return f; }
static OSStatus unit_wants(void *, AudioUnitRenderActionFlags *, const AudioTimeStamp *, UInt32, UInt32, AudioBufferList *l) { ++calls; for (UInt32 i = 0; i < l->mNumberBuffers; ++i) std::memset(l->mBuffers[i].mData, 0, l->mBuffers[i].mDataByteSize); return noErr; }
static void test(const char *name, int ms_tenths, int how) {
    std::thread([=] {
        AudioQueueRef q = nullptr; AudioUnit u = nullptr; auto f = form(); OSStatus st = 0; CFRunLoopRef loop = nullptr; std::thread looper; std::atomic<bool> stop{false};
        if (how == 1) { looper = std::thread([&] { loop = CFRunLoopGetCurrent(); while (!stop) CFRunLoopRunInMode(kCFRunLoopDefaultMode, .1, false); }); while (!loop) std::this_thread::yield(); std::this_thread::sleep_for(std::chrono::milliseconds(200)); }
        if (how == 3) {
            AudioComponentDescription d{kAudioUnitType_Output, kAudioUnitSubType_DefaultOutput, kAudioUnitManufacturer_Apple, 0, 0};
            st = AudioComponentInstanceNew(AudioComponentFindNext(nullptr, &d), &u); AURenderCallbackStruct cb{unit_wants, nullptr};
            AudioUnitSetProperty(u, kAudioUnitProperty_StreamFormat, kAudioUnitScope_Input, 0, &f, sizeof f); AudioUnitSetProperty(u, kAudioUnitProperty_SetRenderCallback, kAudioUnitScope_Input, 0, &cb, sizeof cb);
            if (!st) st = AudioUnitInitialize(u); if (!st) st = AudioOutputUnitStart(u);
        } else {
            if (how == 2) st = AudioQueueNewOutputWithDispatchQueue(&q, &f, 0, dispatch_queue_create("sound", DISPATCH_QUEUE_SERIAL), ^(AudioQueueRef a, AudioQueueBufferRef b) { wants(nullptr, a, b); });
            else st = AudioQueueNewOutput(&f, wants, nullptr, loop, loop ? kCFRunLoopCommonModes : nullptr, 0, &q);
            for (int i = 0; !st && i < 3; ++i) { AudioQueueBufferRef b; AudioQueueAllocateBuffer(q, 48000 * ms_tenths / 10000 * 8, &b); std::memset(b->mAudioData, 0, b->mAudioDataBytesCapacity); b->mAudioDataByteSize = b->mAudioDataBytesCapacity; AudioQueueEnqueueBuffer(q, b, 0, nullptr); }
            if (!st) st = AudioQueueStart(q, nullptr);
        }
        std::this_thread::sleep_for(std::chrono::seconds(8)); auto a = now(); long c = calls; std::this_thread::sleep_for(std::chrono::seconds(30)); auto m = now(); std::this_thread::sleep_for(std::chrono::seconds(30)); auto b = now(); long d = calls - c;
        printf("%-40s st %d  calls %ld in 60 s, blocks %+ld then %+ld, bytes %+ld then %+ld, %.2f MB an hour\n", name, (int)st, d, (long)m.blocks_in_use - (long)a.blocks_in_use, (long)b.blocks_in_use - (long)m.blocks_in_use, (long)m.size_in_use - (long)a.size_in_use, (long)b.size_in_use - (long)m.size_in_use, (double)((long)b.size_in_use - (long)a.size_in_use) * 60 / 1e6); fflush(stdout);
        if (how == 3) { AudioOutputUnitStop(u); AudioComponentInstanceDispose(u); } else { AudioQueueStop(q, true); AudioQueueDispose(q, true); }
        stop = true; if (looper.joinable()) looper.join(); auto z = now(); std::this_thread::sleep_for(std::chrono::seconds(2)); z = now(); printf("    after closing: %+ld bytes since the start of the count\n", (long)z.size_in_use - (long)a.size_in_use); fflush(stdout);
    }).join();
}
int main(int, char **v) {
    int k = atoi(v[1]); std::thread([k] {
        if (k == 0) test("AudioQueue, 10 ms (as SprigCast has it)", 100, 0);
        if (k == 1) test("AudioQueue, 20 ms", 200, 0);
        if (k == 2) test("AudioQueue, 10 ms, own run loop", 100, 1);
        if (k == 3) test("AudioQueue, 10 ms, dispatch queue", 100, 2);
        if (k == 4) test("AudioUnit (AUHAL)", 0, 3);
        _exit(0);
    }).detach();
    if (atoi(v[2])) CFRunLoopRun(); else for (;;) std::this_thread::sleep_for(std::chrono::seconds(1));
}
