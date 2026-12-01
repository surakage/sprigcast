// SprigCastPipeWire: one PipeWire video stream (a screen or a window the desktop's screen-sharing portal handed
// SprigCast on Wayland) as pictures for SprigCast's Display Capture and Window Capture.
//
//   SprigCastPipeWire --check   prints "ok" and exits 0 when it and libpipewire load here (SprigCast asks once)
//   SprigCastPipeWire --fd N --node ID [--max-height H]
//       --fd: the PipeWire connection the portal opened (OpenPipeWireRemote), inherited from SprigCast.
//       --node: the stream's node id from the portal's Start answer.
//       Pictures as 32-bit BGRx/BGRA in a shared file (three slots), so they don't cross a pipe:
//       stdout: "shm <path> <slot bytes> <slots>" once the size is known (again if it changes), then
//               "frame <slot> <width> <height> <stride>" per picture.
//       stderr: problems only. Exit codes: 4 failed. It stops when SprigCast closes its stdin.
//
// Only pictures in memory are asked for (MemPtr / MemFd), never DMA-BUF, so no graphics driver is needed here.
//
// Build: cc -O2 -Wall $(pkg-config --cflags libpipewire-0.3) -o SprigCastPipeWire linux_pipewire_screen.c
//        $(pkg-config --libs libpipewire-0.3)   (one line)
// (packaging/build_unix.sh; SprigCast's own code on PipeWire's documented API, not OBS's.)

#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

#include <pipewire/pipewire.h>
#include <spa/debug/types.h>
#include <spa/param/video/format-utils.h>
#include <spa/param/video/type-info.h>

#define SLOTS 3

struct state {
    struct pw_thread_loop *loop;
    struct pw_context *context;
    struct pw_core *core;
    struct pw_stream *stream;
    struct spa_hook stream_listener;
    struct pw_registry *registry;
    struct spa_hook registry_listener;
    uint32_t node;
    struct spa_video_info_raw format;
    int has_format;
    int max_height;
    uint8_t *shared;
    size_t slot_bytes;
    char path[256];
    int next;
    volatile int failed;
    volatile int stopping;  // SprigCast closed our stdin: the stream closing now is no news
};

static void say(const char *text) {
    fprintf(stderr, "%s\n", text);
    fflush(stderr);
}

static void drop_shared(struct state *s) {
    if (s->shared != NULL) munmap(s->shared, s->slot_bytes * SLOTS);
    if (s->path[0]) unlink(s->path);
    s->shared = NULL;
    s->path[0] = 0;
}

// A shared file with room for three pictures with rows of `stride` bytes.
static int make_shared(struct state *s, size_t stride, size_t height) {
    drop_shared(s);
    const char *tmp = getenv("XDG_RUNTIME_DIR");
    if (tmp == NULL || !*tmp) tmp = "/tmp";
    snprintf(s->path, sizeof s->path, "%s/sprigcast-screen-XXXXXX", tmp);
    int fd = mkstemp(s->path);
    if (fd < 0) return -1;
    s->slot_bytes = stride * height;
    if (ftruncate(fd, (off_t)(s->slot_bytes * SLOTS)) != 0) {
        close(fd);
        return -1;
    }
    s->shared = mmap(NULL, s->slot_bytes * SLOTS, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    close(fd);
    if (s->shared == MAP_FAILED) {
        s->shared = NULL;
        return -1;
    }
    printf("shm %s %zu %d\n", s->path, s->slot_bytes, SLOTS);
    fflush(stdout);
    return 0;
}

static void on_process(void *data) {
    struct state *s = data;
    struct pw_buffer *b = pw_stream_dequeue_buffer(s->stream);
    if (b == NULL) return;
    struct spa_buffer *buf = b->buffer;
    struct spa_data *d = &buf->datas[0];
    if (s->has_format && d->data != NULL && d->chunk != NULL && d->chunk->size > 0) {
        size_t width = s->format.size.width, height = s->format.size.height;
        size_t stride = d->chunk->stride > 0 ? (size_t)d->chunk->stride : width * 4;
        const uint8_t *base = (const uint8_t *)d->data + d->chunk->offset;
        if (s->shared == NULL || stride * height > s->slot_bytes) {
            if (make_shared(s, stride, height) != 0) {
                say("no room for the shared pictures");
                s->failed = 1;
            }
        }
        if (s->shared != NULL && stride * height <= s->slot_bytes &&
            (size_t)d->chunk->size + d->chunk->offset <= d->maxsize) {
            int slot = s->next;
            s->next = (slot + 1) % SLOTS;
            memcpy(s->shared + (size_t)slot * s->slot_bytes, base, stride * height);
            printf("frame %d %zu %zu %zu\n", slot, width, height, stride);
            fflush(stdout);
        }
    }
    pw_stream_queue_buffer(s->stream, b);
}

static void on_param_changed(void *data, uint32_t id, const struct spa_pod *param) {
    struct state *s = data;
    if (param == NULL || id != SPA_PARAM_Format) return;
    uint32_t media_type, media_subtype;
    if (spa_format_parse(param, &media_type, &media_subtype) < 0) return;
    if (media_type != SPA_MEDIA_TYPE_video || media_subtype != SPA_MEDIA_SUBTYPE_raw) return;
    if (spa_format_video_raw_parse(param, &s->format) < 0) return;
    s->has_format = 1;
    fprintf(stderr, "format %s %ux%u\n", spa_debug_type_find_name(spa_type_video_format, s->format.format),
            s->format.size.width, s->format.size.height);
    fflush(stderr);

    // Pictures in memory only: SprigCast copies them out, so no DMA-BUF (that needs the graphics driver here).
    uint8_t buffer[1024];
    struct spa_pod_builder b = SPA_POD_BUILDER_INIT(buffer, sizeof(buffer));
    const struct spa_pod *params[1];
    params[0] = spa_pod_builder_add_object(&b, SPA_TYPE_OBJECT_ParamBuffers, SPA_PARAM_Buffers,
        SPA_PARAM_BUFFERS_buffers, SPA_POD_CHOICE_RANGE_Int(4, 2, 8),
        SPA_PARAM_BUFFERS_dataType, SPA_POD_CHOICE_FLAGS_Int((1 << SPA_DATA_MemPtr) | (1 << SPA_DATA_MemFd)));
    pw_stream_update_params(s->stream, params, 1);
}

static void on_state_changed(void *data, enum pw_stream_state old, enum pw_stream_state state, const char *error) {
    struct state *s = data;
    (void)old;
    if (s->stopping) return;
    if (state == PW_STREAM_STATE_ERROR) {
        fprintf(stderr, "stream error: %s\n", error ? error : "no reason given");
        fflush(stderr);
        s->failed = 1;
    } else if (state == PW_STREAM_STATE_UNCONNECTED) {
        say("the screen was taken away");
        s->failed = 1;
    }
}

// The shared screen or window going away (sharing stopped, the window closed) only unlinks the stream, which then
// waits: watching for the node's removal is what says it ended.
static void on_global_remove(void *data, uint32_t id) {
    struct state *s = data;
    if (id == s->node && !s->stopping) {
        say("the screen was taken away");
        s->failed = 1;
    }
}

static const struct pw_registry_events registry_events = {
    PW_VERSION_REGISTRY_EVENTS,
    .global_remove = on_global_remove,
};

static const struct pw_stream_events stream_events = {
    PW_VERSION_STREAM_EVENTS,
    .state_changed = on_state_changed,
    .param_changed = on_param_changed,
    .process = on_process,
};

static long arg_long(int argc, char **argv, const char *name, long fallback) {
    for (int i = 1; i + 1 < argc; ++i)
        if (strcmp(argv[i], name) == 0) return strtol(argv[i + 1], NULL, 10);
    return fallback;
}

int main(int argc, char **argv) {
    if (argc == 2 && strcmp(argv[1], "--check") == 0) {
        pw_init(&argc, &argv);
        printf("ok %s\n", pw_get_library_version());
        pw_deinit();
        return 0;
    }
    long fd = arg_long(argc, argv, "--fd", -1), node = arg_long(argc, argv, "--node", -1);
    if (fd < 0 || node < 0) {
        say("usage: SprigCastPipeWire --fd N --node ID [--max-height H]");
        return 1;
    }
    signal(SIGPIPE, SIG_IGN);
    struct state s;
    memset(&s, 0, sizeof s);
    s.max_height = (int)arg_long(argc, argv, "--max-height", 0);
    pw_init(&argc, &argv);
    s.loop = pw_thread_loop_new("sprigcast-pipewire", NULL);
    s.context = pw_context_new(pw_thread_loop_get_loop(s.loop), NULL, 0);
    if (s.loop == NULL || s.context == NULL || pw_thread_loop_start(s.loop) < 0) {
        say("PipeWire couldn't start");
        return 4;
    }
    pw_thread_loop_lock(s.loop);
    s.core = pw_context_connect_fd(s.context, fcntl((int)fd, F_DUPFD_CLOEXEC, 3), NULL, 0);
    if (s.core == NULL) {
        pw_thread_loop_unlock(s.loop);
        say("the portal's PipeWire connection couldn't be used");
        return 4;
    }
    s.stream = pw_stream_new(s.core, "SprigCast screen",
                             pw_properties_new(PW_KEY_MEDIA_TYPE, "Video", PW_KEY_MEDIA_CATEGORY, "Capture",
                                               PW_KEY_MEDIA_ROLE, "Screen", NULL));
    pw_stream_add_listener(s.stream, &s.stream_listener, &stream_events, &s);
    s.node = (uint32_t)node;
    s.registry = pw_core_get_registry(s.core, PW_VERSION_REGISTRY, 0);
    if (s.registry != NULL) pw_registry_add_listener(s.registry, &s.registry_listener, &registry_events, &s);

    uint8_t buffer[1024];
    struct spa_pod_builder b = SPA_POD_BUILDER_INIT(buffer, sizeof(buffer));
    const struct spa_pod *params[1];
    struct spa_rectangle def = SPA_RECTANGLE(1920, 1080), min = SPA_RECTANGLE(1, 1), max = SPA_RECTANGLE(8192, 8192);
    if (s.max_height > 0) max = SPA_RECTANGLE(8192, (uint32_t)s.max_height);
    struct spa_fraction rate = SPA_FRACTION(60, 1), rmin = SPA_FRACTION(0, 1), rmax = SPA_FRACTION(1000, 1);
    params[0] = spa_pod_builder_add_object(&b, SPA_TYPE_OBJECT_Format, SPA_PARAM_EnumFormat,
        SPA_FORMAT_mediaType, SPA_POD_Id(SPA_MEDIA_TYPE_video),
        SPA_FORMAT_mediaSubtype, SPA_POD_Id(SPA_MEDIA_SUBTYPE_raw),
        SPA_FORMAT_VIDEO_format, SPA_POD_CHOICE_ENUM_Id(4, SPA_VIDEO_FORMAT_BGRx, SPA_VIDEO_FORMAT_BGRx,
                                                        SPA_VIDEO_FORMAT_BGRA, SPA_VIDEO_FORMAT_BGRx),
        SPA_FORMAT_VIDEO_size, SPA_POD_CHOICE_RANGE_Rectangle(&def, &min, &max),
        SPA_FORMAT_VIDEO_framerate, SPA_POD_CHOICE_RANGE_Fraction(&rate, &rmin, &rmax));
    if (pw_stream_connect(s.stream, PW_DIRECTION_INPUT, (uint32_t)node,
                          PW_STREAM_FLAG_AUTOCONNECT | PW_STREAM_FLAG_MAP_BUFFERS, params, 1) < 0) {
        pw_thread_loop_unlock(s.loop);
        say("the screen's stream couldn't be opened");
        return 4;
    }
    pw_thread_loop_unlock(s.loop);

    // Until SprigCast closes our stdin (or goes away), or the stream fails.
    struct pollfd in = {.fd = STDIN_FILENO, .events = POLLIN};
    char sink[256];
    while (!s.failed) {
        int ready = poll(&in, 1, 200);
        if (ready > 0 && read(STDIN_FILENO, sink, sizeof sink) <= 0) break;
    }
    int failed = s.failed;
    s.stopping = 1;  // (closing the stream below says "unconnected" too: that isn't a failure)
    pw_thread_loop_lock(s.loop);
    pw_stream_destroy(s.stream);
    if (s.registry != NULL) {
        spa_hook_remove(&s.registry_listener);
        pw_proxy_destroy((struct pw_proxy *)s.registry);
    }
    pw_core_disconnect(s.core);
    pw_thread_loop_unlock(s.loop);
    pw_thread_loop_stop(s.loop);
    pw_context_destroy(s.context);
    pw_thread_loop_destroy(s.loop);
    drop_shared(&s);
    pw_deinit();
    return failed ? 4 : 0;
}
