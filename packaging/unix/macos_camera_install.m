/* SprigCast.app/Contents/MacOS/SprigCast --camera install|remove: asks macOS to turn SprigCast Camera (the system
 * extension inside the app, mac_camera_extension.m) on or off. Only the app's main program may ask, because it
 * carries the system-extension right (entitlements_camera_install.plist), so the launcher does it before it would
 * start Python. output/mac_camera.py runs it and reads what it prints, one word per line:
 *   approval        macOS waits for the person to allow it in System Settings
 *   done            the camera is on (or off, for remove)
 *   reboot          done once the Mac restarts
 *   failed <code>   macOS said no (OSSystemExtensionError code)
 *   timeout         no answer within ten minutes
 *   missing         this build has no SprigCast Camera */
#import <Foundation/Foundation.h>
#import <SystemExtensions/SystemExtensions.h>
#include <stdio.h>
#include <string.h>

static NSString *const kExtension = @"com.slothbloom.sprigcast.camera";

@interface SCAsker : NSObject <OSSystemExtensionRequestDelegate>
@property(nonatomic) BOOL finished;
@property(nonatomic) int code;
@end

@implementation SCAsker

static void say(const char *line) {
    printf("%s\n", line);
    fflush(stdout);
}

- (OSSystemExtensionReplacementAction)request:(OSSystemExtensionRequest *)request
                  actionForReplacingExtension:(OSSystemExtensionProperties *)existing
                                withExtension:(OSSystemExtensionProperties *)ext {
    return OSSystemExtensionReplacementActionReplace;  /* this app's camera replaces an older (or newer) one */
}

- (void)requestNeedsUserApproval:(OSSystemExtensionRequest *)request {
    say("approval");
}

- (void)request:(OSSystemExtensionRequest *)request didFinishWithResult:(OSSystemExtensionRequestResult)result {
    say(result == OSSystemExtensionRequestWillCompleteAfterReboot ? "reboot" : "done");
    self.code = 0;
    self.finished = YES;
}

- (void)request:(OSSystemExtensionRequest *)request didFailWithError:(NSError *)error {
    printf("failed %ld\n", (long)error.code);
    fflush(stdout);
    self.code = 1;
    self.finished = YES;
}

@end

int sprigcast_camera(const char *what) {
    @autoreleasepool {
        BOOL remove = what && strcmp(what, "remove") == 0;
        if (!remove && !(what && strcmp(what, "install") == 0)) {
            fprintf(stderr, "SprigCast: --camera install or --camera remove\n");
            return 2;
        }
        /* A build without the camera (no provisioning profiles) has no extension to ask about. */
        NSString *ext = [[NSBundle mainBundle].bundlePath
            stringByAppendingPathComponent:@"Contents/Library/SystemExtensions/com.slothbloom.sprigcast.camera.systemextension"];
        if (![[NSFileManager defaultManager] fileExistsAtPath:ext]) {
            say("missing");
            return 1;
        }
        SCAsker *asker = [[SCAsker alloc] init];
        dispatch_queue_t main = dispatch_get_main_queue();
        OSSystemExtensionRequest *request =
            remove ? [OSSystemExtensionRequest deactivationRequestForExtension:kExtension queue:main]
                   : [OSSystemExtensionRequest activationRequestForExtension:kExtension queue:main];
        request.delegate = asker;
        [[OSSystemExtensionManager sharedManager] submitRequest:request];
        NSDate *until = [NSDate dateWithTimeIntervalSinceNow:600];
        while (!asker.finished && [until timeIntervalSinceNow] > 0) {
            CFRunLoopRunInMode(kCFRunLoopDefaultMode, 1.0, true);
        }
        if (!asker.finished) {
            say("timeout");
            return 1;
        }
        return asker.code;
    }
}
