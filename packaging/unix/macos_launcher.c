/* SprigCast.app/Contents/MacOS/SprigCast: starts SprigCast with the Python inside the app.
 * A small program rather than a shell script, because Apple signs and notarizes an app's main program as
 * machine code (packaging/macos_sign.sh). Built by packaging/build_unix.sh with the Mac's own clang. */
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#ifdef SPRIGCAST_CAMERA
int sprigcast_camera(const char *what);  /* macos_camera_install.m */
#endif

int main(int argc, char **argv) {
#ifdef SPRIGCAST_CAMERA
    /* SprigCast Camera's system extension: only the app's main program may turn it on or off. */
    if (argc >= 2 && strcmp(argv[1], "--camera") == 0) return sprigcast_camera(argc >= 3 ? argv[2] : NULL);
#endif
    char found[PATH_MAX], self[PATH_MAX], python[PATH_MAX];
    uint32_t size = sizeof found;
    if (_NSGetExecutablePath(found, &size) != 0 || realpath(found, self) == NULL) {
        fprintf(stderr, "SprigCast: can't find where the app is\n");
        return 1;
    }
    char *slash = strrchr(self, '/');  /* .../SprigCast.app/Contents/MacOS */
    if (slash) *slash = '\0';
    snprintf(python, sizeof python, "%s/../Resources/python/bin/python3.12", self);
    /* The app is signed and sealed: Python must not write .pyc files into it (they are all prebuilt). */
    setenv("PYTHONDONTWRITEBYTECODE", "1", 1);

    char **args = calloc((size_t)argc + 3, sizeof *args);
    if (!args) return 1;
    args[0] = python;
    args[1] = "-m";
    args[2] = "sprigcast.app.main";
    for (int i = 1; i < argc; i++) args[i + 2] = argv[i];
    execv(python, args);
    perror("SprigCast: can't start its Python");
    return 1;
}
