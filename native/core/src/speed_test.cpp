// Next-level engine item 9: how fast this PC draws (sc_speed_test_run). A typical bloom (a full-size background, a
// camera's 720p I420 picture, two see-through overlays) is drawn on a device of its own, timed by the wall clock
// with a small read back to know the card has finished; then the same with a blur on the camera, the canvas made
// NV12 for an encoder, and the CPU's row work for one NV12 picture. Optimize reads these numbers instead of
// guessing from the graphics card's name. Only the public calls are used, so both engines run the same test.
#include "base.h"
#include "compose_math.h"
#include "simd_rows.h"

#include <algorithm>
#include <chrono>
#include <cstring>
#include <vector>

namespace {

double now_ms() {
    return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

constexpr uint64_t BG = 0x5350454544000001ull, CAM = 0x5350454544000002ull, OVER_A = 0x5350454544000003ull,
                   OVER_B = 0x5350454544000004ull, PLAIN = 0x5350454544000010ull, BLURRED = 0x5350454544000011ull;

std::vector<uint8_t> rgba(int w, int h, uint8_t alpha) {
    std::vector<uint8_t> p(static_cast<size_t>(w) * h * 4);
    for (int y = 0; y < h; ++y)
        for (int x = 0; x < w; ++x) {
            uint8_t *px = p.data() + (static_cast<size_t>(y) * w + x) * 4;
            px[0] = static_cast<uint8_t>(x * 255 / std::max(1, w - 1));
            px[1] = static_cast<uint8_t>(y * 255 / std::max(1, h - 1));
            px[2] = static_cast<uint8_t>((x + y) & 255);
            px[3] = (x / 32 + y / 32) % 3 ? alpha : 255;
        }
    return p;
}

sc_item item(uint64_t source, float x, float y, float scale, int effects) {
    sc_item it = {};
    it.source = source;
    it.x = x;
    it.y = y;
    it.scale = scale;
    it.scale_y = -1.0f;
    it.align = 0;  // top left
    it.fade = 1.0f;
    it.effects = effects;
    return it;
}

}  // namespace

extern "C" SC_API int sc_speed_test_run(int width, int height, sc_speed_test *out) {
    return sc::guarded("sc_speed_test_run", [&]() -> int {
        if (!out || width < 64 || height < 64 || width > 7680 || height > 4320 || width % 2 || height % 2)
            return sc::fail(SC_ERR_ARGUMENT, "sc_speed_test_run: no answer to fill, or a size it can't use");
        std::memset(out, 0, sizeof *out);
        sc_device *dev = nullptr;
        int code = sc_device_create(-1, 0, &dev);
        if (code != SC_OK) return code;
        sc_canvas *canvas = nullptr;
        struct Done {
            sc_device *&d;
            sc_canvas *&c;
            ~Done() {
                if (c) sc_canvas_destroy(c);
                if (d) sc_device_destroy(d);
            }
        } done{dev, canvas};

        // the pictures
        const auto bg = rgba(width, height, 255);
        sc_upload how = {};
        how.format = SC_FMT_RGBA;
        how.width = width;
        how.height = height;
        how.stride = width * 4;
        if ((code = sc_source_upload(dev, BG, bg.data(), &how)) != SC_OK) return code;
        const int ow = width / 3 / 2 * 2, oh = height / 3 / 2 * 2;
        const auto over = rgba(ow, oh, 96);
        how.width = ow;
        how.height = oh;
        how.stride = ow * 4;
        if ((code = sc_source_upload(dev, OVER_A, over.data(), &how)) != SC_OK) return code;
        if ((code = sc_source_upload(dev, OVER_B, over.data(), &how)) != SC_OK) return code;
        const int cw = 1280, ch = 720;  // a camera's I420: Y rows, then U | V side by side
        std::vector<uint8_t> cam(static_cast<size_t>(cw) * (ch + ch / 2));
        for (size_t i = 0; i < cam.size(); ++i) cam[i] = static_cast<uint8_t>(i * 7);
        how = {};
        how.format = SC_FMT_I420;
        how.width = cw;
        how.height = ch + ch / 2;
        how.stride = cw;
        how.yuv[0] = 0.2126f;
        how.yuv[1] = 0.0722f;
        if ((code = sc_source_upload(dev, CAM, cam.data(), &how)) != SC_OK) return code;

        // two blooms: plain, and the camera blurred
        sc_effects fx = sc::default_effects();
        fx.blur = 6.0f;
        const float cam_scale = static_cast<float>(width) * 0.6f / cw;
        sc_item items[8] = {
            item(BG, 0, 0, 1, -1), item(CAM, width * 0.05f, height * 0.1f, cam_scale, -1),
            item(OVER_A, width * 0.6f, height * 0.05f, 1, -1), item(OVER_B, width * 0.6f, height * 0.6f, 1, -1),
            item(BG, 0, 0, 1, -1), item(CAM, width * 0.05f, height * 0.1f, cam_scale, 0),
            item(OVER_A, width * 0.6f, height * 0.05f, 1, -1), item(OVER_B, width * 0.6f, height * 0.6f, 1, -1)};
        sc_scene scenes[2] = {{PLAIN, width, height, 0, 4}, {BLURRED, width, height, 4, 4}};
        sc_snapshot snap = {scenes, 2, items, 8, &fx, 1};
        if ((code = sc_snapshot_set(dev, &snap)) != SC_OK) return code;
        if ((code = sc_canvas_create(dev, width, height, &canvas)) != SC_OK) return code;

        std::vector<uint8_t> small(64 * 36 * 3 / 2), whole(static_cast<size_t>(width) * height * 3 / 2);
        const auto settle = [&]() { return sc_canvas_read_nv12(canvas, small.data(), 64, 36, 0); };
        // Warm up (programs made, textures in place), then the read back alone, then each part.
        for (int i = 0; i < 3; ++i) {
            if ((code = sc_canvas_render(canvas, BLURRED, i)) != SC_OK) return code;
            if ((code = sc_canvas_render(canvas, PLAIN, i)) != SC_OK) return code;
            if ((code = sc_canvas_read_nv12(canvas, whole.data(), width, height, 0)) != SC_OK) return code;
        }
        constexpr int ROUNDS = 20;
        double t = now_ms();
        for (int i = 0; i < 5; ++i)
            if ((code = settle()) != SC_OK) return code;
        const double read_ms = (now_ms() - t) / 5;
        const auto timed = [&](uint64_t scene, double &ms) -> int {
            const double start = now_ms();
            for (int i = 0; i < ROUNDS; ++i) {
                int c = sc_canvas_render(canvas, scene, 1.0 + i / 60.0);
                if (c != SC_OK) return c;
            }
            int c = settle();
            ms = std::max(0.0, (now_ms() - start - read_ms) / ROUNDS);
            return c;
        };
        if ((code = timed(PLAIN, out->draw_ms)) != SC_OK) return code;
        if ((code = timed(BLURRED, out->blur_ms)) != SC_OK) return code;
        t = now_ms();
        for (int i = 0; i < 5; ++i)
            if ((code = sc_canvas_read_nv12(canvas, whole.data(), width, height, 0)) != SC_OK) return code;
        out->nv12_ms = (now_ms() - t) / 5;

        // the CPU: one 1080p NV12 picture's rows packed as the player packs them (Y copied, chroma split)
        const int pw = 1920, ph = 1080;
        std::vector<uint8_t> nv12(static_cast<size_t>(pw) * ph * 3 / 2, 128), i420(nv12.size());
        t = now_ms();
        for (int r = 0; r < 10; ++r) {
            std::memcpy(i420.data(), nv12.data(), static_cast<size_t>(pw) * ph);
            for (int row = 0; row < ph / 2; ++row) {
                uint8_t *to = i420.data() + static_cast<size_t>(pw) * ph + static_cast<size_t>(row) * pw;
                sc::split_uv(nv12.data() + static_cast<size_t>(pw) * ph + static_cast<size_t>(row) * pw, to,
                             to + pw / 2, pw / 2);
            }
        }
        out->cpu_rows_ms = (now_ms() - t) / 10;
        out->width = width;
        out->height = height;
        char line[256];
        std::snprintf(line, sizeof line,
                      "engine: speed test at %dx%d: a bloom %.2f ms, with a blur %.2f ms, made NV12 and read %.2f ms; "
                      "the CPU packs a 1080p picture in %.2f ms",
                      width, height, out->draw_ms, out->blur_ms, out->nv12_ms, out->cpu_rows_ms);
        sc::log_line(SC_LOG_INFO, line);
        return SC_OK;
    });
}
