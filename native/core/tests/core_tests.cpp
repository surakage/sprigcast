// Engine checks that run without Python, on Windows' software renderer (WARP), so CI and every PC can run them.
// Exit code 0 = all passed. Pixel checks against Python's reference drawing live in tests/test_sprigcore.py.
#include "sprigcore.h"
#include "../src/capture_drift.h"
#include "../src/capture_pace.h"
#include "../src/capture_pause.h"
#include "../src/packet_times.h"
#include "../src/regions.h"

#ifndef NOMINMAX
#  define NOMINMAX
#endif
#include <windows.h>
#include <d3d11.h>

#include "../src/card_upload.h"

#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <thread>
#include <vector>

static int failures = 0;

#define CHECK(cond)                                                                      \
    do {                                                                                 \
        if (!(cond)) {                                                                   \
            std::printf("FAILED %s:%d: %s (%s)\n", __FILE__, __LINE__, #cond, sc_last_error()); \
            ++failures;                                                                  \
        }                                                                                \
    } while (0)

static bool close_to(int a, int b, int tolerance = 2) { return std::abs(a - b) <= tolerance; }

struct Pixel { int b, g, r, a; };

static Pixel at(const std::vector<uint8_t> &img, int width, int x, int y) {
    const uint8_t *p = &img[(static_cast<size_t>(y) * width + x) * 4];
    return {p[0], p[1], p[2], p[3]};
}

// Polls the engine's numbers until `ok` says yes or `ms` pass.
template <typename F>
static bool wait_until(sc_engine *engine, F ok, int ms, sc_engine_stats &s) {
    for (int waited = 0;; waited += 10) {
        if (sc_engine_stats_get(engine, &s) == SC_OK && ok(s)) return true;
        if (waited >= ms) return false;
        std::this_thread::sleep_for(std::chrono::milliseconds(10));
    }
}

static void print_stats(const char *when, const sc_engine_stats &s) {
    std::printf("engine %s: ticks %llu late %llu presented %llu skips %llu render %.2f/%.2f/%.2f ms running %d "
                "faulted %d hung %d rebuilds %d canvases %d previews %d sources %d\n",
                when, static_cast<unsigned long long>(s.ticks), static_cast<unsigned long long>(s.late),
                static_cast<unsigned long long>(s.presented), static_cast<unsigned long long>(s.preview_skips),
                s.render_ms_last, s.render_ms_avg, s.render_ms_max, s.running, s.faulted, s.hung, s.rebuilds,
                s.canvases, s.previews, s.sources);
}

// card_upload.h: NV12 from memory into a texture on the card, the staging textures reused while the card is busy.
static void check_card_upload() {
    ID3D11Device *d3d = nullptr;
    ID3D11DeviceContext *context = nullptr;
    if (FAILED(D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_WARP, nullptr, 0, nullptr, 0, D3D11_SDK_VERSION, &d3d,
                                 nullptr, &context))) {
        std::printf("card upload: no WARP device here (not checked)\n");
        return;
    }
    constexpr int W = 640, H = 360, STRIDE = W + 32, PICTURES = 12;
    D3D11_TEXTURE2D_DESC td = {};
    td.Width = W;
    td.Height = H;
    td.MipLevels = td.ArraySize = 1;
    td.Format = DXGI_FORMAT_NV12;
    td.SampleDesc.Count = 1;
    td.Usage = D3D11_USAGE_DEFAULT;
    td.BindFlags = D3D11_BIND_SHADER_RESOURCE;
    std::vector<ID3D11Texture2D *> cards;
    std::vector<std::vector<uint8_t>> pictures;
    bool here = true;
    {
        sc::CardUploader uploader;
        for (int n = 0; n < PICTURES && here; ++n) {  // three times round the ring
            ID3D11Texture2D *card = nullptr;
            here = SUCCEEDED(d3d->CreateTexture2D(&td, nullptr, &card));
            if (!here) break;
            cards.push_back(card);
            std::vector<uint8_t> p(static_cast<size_t>(STRIDE) * H * 3 / 2, 255);  // 255 past each row's end
            for (int row = 0; row < H * 3 / 2; ++row)
                for (int x = 0; x < W; ++x) p[static_cast<size_t>(row) * STRIDE + x] =
                    static_cast<uint8_t>((x + row * 3 + n * 17) % 251);
            CHECK(uploader.copy(d3d, card, p.data(), STRIDE, p.data() + static_cast<size_t>(STRIDE) * H, STRIDE, W,
                                H) == sc::CardUploader::DONE);
            pictures.push_back(std::move(p));
        }
        CHECK(uploader.copy(d3d, nullptr, nullptr, 0, nullptr, 0, W, H) == sc::CardUploader::FAILED);
    }
    if (!here) std::printf("card upload: no NV12 textures here (not checked)\n");
    td.Usage = D3D11_USAGE_STAGING;
    td.BindFlags = 0;
    td.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    ID3D11Texture2D *back = nullptr;
    if (here && SUCCEEDED(d3d->CreateTexture2D(&td, nullptr, &back))) {
        int wrong = 0;
        for (size_t n = 0; n < cards.size(); ++n) {
            context->CopyResource(back, cards[n]);
            D3D11_MAPPED_SUBRESOURCE m = {};
            if (FAILED(context->Map(back, 0, D3D11_MAP_READ, 0, &m))) {
                ++wrong;
                continue;
            }
            bool same = true;
            for (int row = 0; row < H * 3 / 2 && same; ++row)
                same = std::memcmp(static_cast<const uint8_t *>(m.pData) + static_cast<size_t>(row) * m.RowPitch,
                                   pictures[n].data() + static_cast<size_t>(row) * STRIDE, W) == 0;
            if (!same) ++wrong;
            context->Unmap(back, 0);
        }
        std::printf("card upload: %d pictures, %d wrong\n", static_cast<int>(cards.size()), wrong);
        CHECK(wrong == 0);
        back->Release();
    }
    for (ID3D11Texture2D *card : cards) card->Release();
    context->Release();
    d3d->Release();
}

int main() {
    CHECK(sc_interface_version() == SC_INTERFACE_VERSION);
    std::printf("%s\n", sc_build_info());

    int cards = sc_adapter_count();
    CHECK(cards >= 1);  // WARP's "Microsoft Basic Render Driver" is always listed
    for (int i = 0; i < cards; ++i) {
        sc_adapter_info info;
        CHECK(sc_adapter_info_get(i, &info) == SC_OK);
        std::printf("card %d: %ls vendor 0x%04X, %llu MB dedicated\n", i, info.name, info.vendor_id,
                    static_cast<unsigned long long>(info.dedicated_video_memory >> 20));
    }
    sc_adapter_info info;
    CHECK(sc_adapter_info_get(9999, &info) == SC_ERR_ARGUMENT);
    CHECK(std::string(sc_last_error()).size() > 0);

    {  // The sound mixer: two sounds into the stream track, one at half volume.
        sc_mixer *mixer = nullptr;
        CHECK(sc_mixer_create(0, &mixer) == SC_OK);
        sc_mixer_source_settings one{1.0f, 0, 0.0f, 0, 1u << SC_TRACK_STREAM, 0, 0, 0, 0.0f}, half = one;
        half.gain = 0.5f;
        int a = 0, b = 0, tap = 0, track = SC_TRACK_STREAM;
        CHECK(sc_mixer_source_add(mixer, &one, &a) == SC_OK && sc_mixer_source_add(mixer, &half, &b) == SC_OK);
        CHECK(sc_mixer_tap_add(mixer, &track, 1, &tap) == SC_OK);
        std::vector<float> block(SC_MIXER_BLOCK * 2, 0.25f), out(SC_MIXER_BLOCK * 2);
        CHECK(sc_mixer_source_push(mixer, a, block.data(), SC_MIXER_BLOCK) == SC_OK);
        CHECK(sc_mixer_source_push(mixer, b, block.data(), SC_MIXER_BLOCK) == SC_OK);
        CHECK(sc_mixer_tick(mixer, 1) == SC_OK);
        int64_t index = -1;
        CHECK(sc_mixer_tap_take(mixer, tap, out.data(), static_cast<int>(out.size()), &index, nullptr) == 1);
        CHECK(index == 0 && std::abs(out[0] - 0.375f) < 1e-5f && std::abs(out.back() - 0.375f) < 1e-5f);
        CHECK(sc_mixer_tap_take(mixer, tap, out.data(), static_cast<int>(out.size()), &index, nullptr) == 0);
        CHECK(sc_mixer_source_push(mixer, 999, block.data(), SC_MIXER_BLOCK) == SC_ERR_ARGUMENT);
        // Push to talk on sound a: silent until the key is held, then heard.
        CHECK(sc_mixer_push_set(mixer, a, SC_PUSH_TALK, 0) == SC_OK);
        CHECK(sc_mixer_push_set(mixer, a, 7, 0) == SC_ERR_ARGUMENT);
        auto mixed = [&]() {
            CHECK(sc_mixer_source_push(mixer, a, block.data(), SC_MIXER_BLOCK) == SC_OK);
            CHECK(sc_mixer_source_push(mixer, b, block.data(), SC_MIXER_BLOCK) == SC_OK);
            CHECK(sc_mixer_tick(mixer, 1) == SC_OK);
            CHECK(sc_mixer_tap_take(mixer, tap, out.data(), static_cast<int>(out.size()), &index, nullptr) == 1);
            return out.back();
        };
        CHECK(std::abs(mixed() - 0.125f) < 1e-5f);
        CHECK(sc_mixer_push_key(mixer, 1) == SC_OK);
        CHECK(std::abs(mixed() - 0.375f) < 1e-5f);
        CHECK(sc_mixer_push_key(mixer, 0) == SC_OK);
        CHECK(std::abs(mixed() - 0.125f) < 1e-5f);
        CHECK(sc_audio_windows_ducking(1) == SC_OK);
        sc_mixer_destroy(mixer);
        sc_mixer *clocked = nullptr;  // its own thread mixes, and stops cleanly
        CHECK(sc_mixer_create(1, &clocked) == SC_OK);
        int64_t now = 0;
        // Waits on the ticks themselves: it returns as soon as the third one is mixed (about 64 ms), so the long
        // limit costs nothing when all is well and only lets a slow runner (ASan on a shared CI machine missed
        // 1 s in run 44769483034) catch up. A mixer thread that never ticks still fails here.
        CHECK(sc_mixer_wait(clocked, 2, 15000, &now) == 1 && now > 2);
        sc_mixer_destroy(clocked);
    }
    {  // Built-in filters: a -6.02 dB gain then invert polarity, before the mix.
        sc_mixer *mixer = nullptr;
        CHECK(sc_mixer_create(0, &mixer) == SC_OK);
        sc_mixer_source_settings one{1.0f, 0, 0.0f, 0, 1u << SC_TRACK_STREAM, 0, 0, 0, 0.0f};
        int a = 0, tap = 0, track = SC_TRACK_STREAM;
        CHECK(sc_mixer_source_add(mixer, &one, &a) == SC_OK && sc_mixer_tap_add(mixer, &track, 1, &tap) == SC_OK);
        sc_mixer_filter filters[2]{};
        filters[0].kind = SC_FILTER_GAIN;
        filters[0].p[0] = 20.0f * std::log10(0.5f);
        filters[1].kind = SC_FILTER_INVERT;
        CHECK(sc_mixer_source_filters(mixer, a, filters, 2) == SC_OK);
        CHECK(sc_mixer_source_filters(mixer, 999, filters, 2) == SC_ERR_ARGUMENT);
        std::vector<float> block(SC_MIXER_BLOCK * 2, 0.25f), out(SC_MIXER_BLOCK * 2);
        CHECK(sc_mixer_source_push(mixer, a, block.data(), SC_MIXER_BLOCK) == SC_OK);
        CHECK(sc_mixer_tick(mixer, 1) == SC_OK);
        int64_t index = -1;
        CHECK(sc_mixer_tap_take(mixer, tap, out.data(), static_cast<int>(out.size()), &index, nullptr) == 1);
        CHECK(std::abs(out[0] + 0.125f) < 1e-5f && std::abs(out.back() + 0.125f) < 1e-5f);
        sc_mixer_destroy(mixer);
    }
    {  // Audio visualizer: its thread hears a clocked mixer's stream track and draws; it closes before the mixer.
        sc_mixer *mixer = nullptr;
        CHECK(sc_mixer_create(1, &mixer) == SC_OK);
        sc_mixer_source_settings one{1.0f, 0, 0.0f, 0, 1u << SC_TRACK_STREAM, 0, 0, 0, 0.0f};
        int sound = 0;
        CHECK(sc_mixer_source_add(mixer, &one, &sound) == SC_OK);
        sc_visual *visual = nullptr;
        CHECK(sc_visual_open(mixer, SC_TRACK_STREAM, 1, &visual) == SC_OK && visual);
        sc_visual_look look{SC_VISUAL_CIRCLE, 64, 0.5, 1.0, 1, {0.3, 0.8, 0.5, 1.0}, {0.9, 0.9, 0.8, 1.0}};
        CHECK(sc_visual_set_look(visual, &look) == SC_OK);
        std::vector<float> tone(SC_MIXER_BLOCK * 2);
        for (int i = 0; i < SC_MIXER_BLOCK; ++i) tone[2 * i] = tone[2 * i + 1] = 0.4f * std::sin(i * 0.07f);
        std::vector<uint8_t> picture(SC_VISUAL_WIDTH * SC_VISUAL_HEIGHT * 4);
        uint64_t seen = 0;
        bool drawn = false;
        for (int i = 0; i < 150 && !drawn; ++i) {
            CHECK(sc_mixer_source_push(mixer, sound, tone.data(), SC_MIXER_BLOCK) == SC_OK);
            std::this_thread::sleep_for(std::chrono::milliseconds(20));
            drawn = sc_visual_frame(visual, &seen, picture.data()) == 1 && seen > 2;
        }
        CHECK(drawn);
        CHECK(sc_visual_listen(visual, SC_MIXER_SOURCE_TAP + sound) == SC_OK);
        CHECK(sc_visual_listen(visual, -1) == SC_OK);
        look.style = 99;
        CHECK(sc_visual_set_look(visual, &look) == SC_ERR_ARGUMENT);
        sc_visual_close(visual);
        sc_mixer_destroy(mixer);
    }
    {  // Sound playback: the monitor mix plays on the test sink in real time, and closes before the mixer.
        sc_mixer *mixer = nullptr;
        CHECK(sc_mixer_create(1, &mixer) == SC_OK);
        sc_playback *playback = nullptr;
        CHECK(sc_playback_open(mixer, SC_MIXER_MONITOR, L"sprigcast-test-sink", &playback) == SC_OK && playback);
        sc_playback_stats st{};
        for (int i = 0; i < 100 && (st.frames < 4800 || st.state != SC_CAPTURE_CAPTURING); ++i) {
            std::this_thread::sleep_for(std::chrono::milliseconds(20));
            CHECK(sc_playback_stats_get(playback, &st) == SC_OK);
        }
        CHECK(st.state == SC_CAPTURE_CAPTURING && st.frames >= 4800 && st.rate == 48000 && st.channels == 2);
        sc_playback_close(playback);
        CHECK(sc_playback_open(nullptr, SC_MIXER_MONITOR, nullptr, &playback) == SC_ERR_ARGUMENT);
        sc_mixer_destroy(mixer);
    }
    {  // An encoder's decode time after its picture time (AMD's on a Radeon R2) takes the picture time instead;
       // right ones, B-frames' earlier ones and unknown times are left alone.
        int64_t dts = 2;
        CHECK(sc::even_out_dts(1, dts) && dts == 1);
        dts = 1;
        CHECK(!sc::even_out_dts(1, dts) && dts == 1);
        dts = -1;
        CHECK(!sc::even_out_dts(3, dts) && dts == -1);
        dts = 5;
        CHECK(!sc::even_out_dts(std::numeric_limits<int64_t>::min(), dts) && dts == 5);
    }
    {  // What moved, as the encoder's regions of interest (engine item 7): shares to pixels, tiny boxes grown to a
       // macroblock, out-of-picture parts clamped, NaN dropped, at most 32; most of the picture moving gives none.
        const float one[] = {0.25f, 0.5f, 0.5f, 0.75f};
        auto r = sc::region_boxes(one, 1, 1920, 1080);
        CHECK(r.size() == 1 && r[0].left == 480 && r[0].right == 960 && r[0].top == 540 && r[0].bottom == 810);
        const float all[] = {0, 0, 1, 1};
        CHECK(sc::region_boxes(all, 1, 1920, 1080).empty());
        const float odd[] = {0.5f, 0.5f, 0.5001f, 0.5001f, 1.2f, -1.f, 0.9f, 0.1f,
                             std::numeric_limits<float>::quiet_NaN(), 0, 1, 1};
        r = sc::region_boxes(odd, 3, 1920, 1080);
        CHECK(r.size() == 2 && r[0].right - r[0].left == 16 && r[0].bottom - r[0].top == 16);
        CHECK(r.size() == 2 && r[1].left == 1728 && r[1].right == 1920 && r[1].top == 0 && r[1].bottom == 108);
        CHECK(sc::region_boxes(nullptr, 3, 10, 10).empty() && sc::region_boxes(one, 0, 10, 10).empty());
        std::vector<float> many(4 * 40, 0.f);
        for (int i = 0; i < 40; ++i) {
            many[4 * i] = 0.01f * i;
            many[4 * i + 2] = 0.01f * i + 0.005f;
            many[4 * i + 3] = 0.01f;
        }
        CHECK(sc::region_boxes(many.data(), 40, 1920, 1080).size() == 32);
        CHECK(sc::regions_taken_by("libx264") && sc::regions_taken_by("h264_nvenc") && !sc::regions_taken_by("h264_amf"));
        CHECK(!sc::regions_with("libx264", "ultrafast", "") && sc::regions_with("libx264", "ultrafast", "1"));
        CHECK(sc::regions_with("libx264", "veryfast", "") && !sc::regions_with("libx264", "veryfast", "0"));
        CHECK(sc::regions_with("h264_nvenc", "p1", ""));
    }
    {  // A keyframe a player can start at (Mikedog151's smeared stream, 2026-12-04): an H.264 IDR or an HEVC
       // IDR/CRA, in Annex B or with 4-byte lengths; a P picture isn't one; another codec's bytes say nothing.
        const uint8_t idr[] = {0, 0, 0, 1, 0x67, 0x42, 0, 0, 1, 0x68, 0xCE, 0, 0, 1, 0x65, 0x88, 0x84};
        const uint8_t p_only[] = {0, 0, 0, 1, 0x41, 0x9A, 0x22};
        const uint8_t lengths[] = {0, 0, 0, 2, 0x06, 0x05, 0, 0, 0, 3, 0x65, 0x88, 0x84};
        const uint8_t hevc_cra[] = {0, 0, 1, 0x2A, 0x01, 0xAF};  // type 21
        const uint8_t junk[] = {0x12, 0x34, 0x56, 0x78, 0x9A};
        CHECK(sc::starts_fresh(idr, sizeof idr, false) == 1);
        CHECK(sc::starts_fresh(p_only, sizeof p_only, false) == 0);
        CHECK(sc::starts_fresh(lengths, sizeof lengths, false) == 1);
        CHECK(sc::starts_fresh(hevc_cra, sizeof hevc_cra, true) == 1);
        CHECK(sc::starts_fresh(hevc_cra, sizeof hevc_cra, false) == 0);
        CHECK(sc::starts_fresh(junk, sizeof junk, false) == -1);
        sc::PictureCheck check;
        CHECK(check.see(0, true, 1, 0.0) == 0);
        CHECK(check.see(1, false, -1, 0.033) == 0);
        CHECK(check.see(1, false, -1, 0.066) == 1);  // the same decode time twice
        CHECK(check.see(60, true, 0, 2.0) == 2);    // a keyframe that isn't an IDR
        CHECK(check.see(120, true, 1, 5.0) == 0);
        CHECK(check.pictures == 5 && check.keys == 3 && check.backwards == 1 && check.not_fresh == 1);
        CHECK(check.longest_gap > 2.9 && check.longest_gap < 3.1);
        // a sum says the time it is really about (a 14 minute one said "the last 5 minutes", Dew, build 17)
        CHECK(sc::last_minutes(300.4) == "in the last 5 minutes" && sc::last_minutes(840.0) == "in the last 14 minutes");
        CHECK(sc::last_minutes(1800.0) == "in the last 30 minutes" && sc::last_minutes(61.0) == "in the last minute");
    }
    {  // A device whose clock runs slow (the HD60 X: 47,450 a second of 48,000) is measured and evened out; a good
       // clock, a pause with no signal and wild bursts are left alone.
        auto run = [](double per_second, double seconds, double pause_at = -1.0) {
            sc::sound::DriftMeter meter;
            const size_t packet = 480;
            double t = 0.0;
            while (t < seconds) {
                if (pause_at >= 0.0 && t >= pause_at && t < pause_at + 1.0) {
                    t = pause_at + 1.0;  // nothing for a second, then it carries on
                    continue;
                }
                meter.feed(packet, 48000, t);
                t += static_cast<double>(packet) / per_second;
            }
            return meter.ratio;
        };
        const double slow = run(47450.0, 200.0);
        CHECK(std::fabs(slow - 47450.0 / 48000.0) < 0.0005);
        CHECK(run(48010.0, 200.0) == 1.0);           // within 0.2%: untouched
        CHECK(run(47450.0, 10.0) == 1.0);            // not judged before a whole window
        CHECK(run(30000.0, 200.0) == 1.0);           // 37% off is no clock
        CHECK(std::fabs(run(47450.0, 200.0, 60.0) - 47450.0 / 48000.0) < 0.0005);  // a pause doesn't count as slow
        std::printf("capture drift: 47,450 a second evened out with ratio %.5f\n", slow);
    }
    {  // A captured device that gives nothing for a while: whose doing it was.
        auto run = [](double late_by, int64_t skipped) {  // 10 ms packets, a look every 5 ms, 1.6 s of nothing at 1 s
            sc::sound::PauseMeter meter;
            meter.opened();
            int64_t at = 0;
            double t = 0.0;
            for (; t < 1.0; t += 0.005) {
                meter.looked(t);
                if (static_cast<int>(t * 200 + 0.5) % 2) continue;
                CHECK(!meter.came(t, 480, 48000, at));
                at += 480;
            }
            const double back = t + 1.6;
            for (t += late_by; t < back; t += 0.005) meter.looked(t);
            at += skipped;
            meter.looked(back);
            CHECK(meter.came(back, 480, 48000, at) && !meter.came(back + 0.01, 480, 48000, at + 480));
            CHECK(meter.last.count == 1 && meter.last.seconds > 1.55 && meter.last.seconds < 1.65);
            return meter.last;
        };
        const auto windows = run(0.005, 0);      // the reader looked all the while, and the device counted nothing
        CHECK(windows.late_s >= 0.0 && windows.late_s < 0.02 && windows.lost_s == 0.0);
        const auto held = run(1.6, 48000);       // the reader got no turn, and a second of sound went by
        CHECK(held.late_s > 1.5 && held.lost_s > 0.99 && held.lost_s < 1.01);
        sc::sound::PauseMeter waits;             // a reader that waits for sound (Linux, a Mac): only the length
        CHECK(!waits.came(0.0, 480, 48000) && waits.came(2.0, 480, 48000));
        CHECK(waits.last.late_s < 0.0 && waits.last.lost_s < 0.0);
    }
    {  // A captured screen's pictures, looked at every 15.6 ms (a helper's clock) as they come: 60 a second with a
       // 16 ms step are all taken, and a faster screen is still held to the step.
        auto run = [](double per_second, double step, bool as_before) {
            sc::CapturePace pace;
            pace.step = step;
            int seen = 0, taken = 0;
            for (int look = 0; look < 64 * 60; ++look) {
                const double now = look / 64.0;
                const int drawn = static_cast<int>(now * per_second);
                if (drawn > seen && pace.due(now, as_before)) ++taken;
                seen = drawn;
            }
            return taken / 60.0;
        };
        CHECK(run(60.0, 0.016, false) > 59.5);
        CHECK(run(60.0, 0.016, true) < 58.0);
        CHECK(run(144.0, 0.033, false) < 31.0);
        std::printf("capture pace: 60 a second gives %.1f (before: %.1f)\n", run(60.0, 0.016, false),
                    run(60.0, 0.016, true));
    }
    {  // Sound capture: the test tone reaches the mix; a missing device and the default open and close cleanly
       // (CI has no sound card: they only say why they aren't capturing).
        sc_mixer *mixer = nullptr;
        CHECK(sc_mixer_create(0, &mixer) == SC_OK);
        sc_mixer_source_settings one{1.0f, 0, 0.0f, 0, 1u << SC_TRACK_STREAM, 0, 0, 0, 0.0f};
        int sound = 0, tap = 0, track = SC_TRACK_STREAM;
        CHECK(sc_mixer_source_add(mixer, &one, &sound) == SC_OK && sc_mixer_tap_add(mixer, &track, 1, &tap) == SC_OK);
        sc_capture *tone = nullptr, *missing = nullptr, *usual = nullptr;
        CHECK(sc_capture_open(mixer, sound, L"sprigcast-test-tone", 0, &tone) == SC_OK);
        CHECK(sc_capture_open(mixer, sound, L"No such microphone", 0, &missing) == SC_OK);
        CHECK(sc_capture_open(mixer, sound, nullptr, 1, &usual) == SC_OK);
        sc_capture_stats st{};
        for (int i = 0; i < 200 && (sc_capture_stats_get(tone, &st) == SC_OK && st.frames < 2 * SC_MIXER_BLOCK); ++i)
            std::this_thread::sleep_for(std::chrono::milliseconds(10));
        CHECK(st.state == SC_CAPTURE_CAPTURING && st.frames >= 2 * SC_MIXER_BLOCK);
        CHECK(sc_mixer_tick(mixer, 1) == SC_OK);
        std::vector<float> out(SC_MIXER_BLOCK * 2);
        int64_t index = 0;
        CHECK(sc_mixer_tap_take(mixer, tap, out.data(), static_cast<int>(out.size()), &index, nullptr) == 1);
        float peak = 0.0f;
        for (float v : out) peak = std::fmax(peak, std::fabs(v));
        CHECK(peak > 0.2f && peak < 0.26f);
        std::this_thread::sleep_for(std::chrono::milliseconds(300));
        CHECK(sc_capture_stats_get(missing, &st) == SC_OK && st.state != SC_CAPTURE_CAPTURING && st.frames == 0);
        std::printf("capture: a missing device says \"%s\"\n", st.error);
        CHECK(sc_capture_stats_get(usual, &st) == SC_OK);
        std::printf("capture: the default desktop sound: state %d, \"%s\"\n", st.state, st.error);
        sc_capture_close(tone);
        sc_capture_close(missing);
        sc_capture_close(usual);
        sc_mixer_destroy(mixer);
    }

    sc_device *dev = nullptr;
    CHECK(sc_device_create(-1, SC_DEVICE_WARP, &dev) == SC_OK);
    if (!dev) return 1;
    int level = 0;
    CHECK(sc_device_info(dev, &info, &level) == SC_OK);
    CHECK(info.software == 1);
    CHECK(level >= 0xa000);

    sc_canvas *canvas = nullptr;
    CHECK(sc_canvas_create(dev, 0, 10, &canvas) == SC_ERR_ARGUMENT);
    CHECK(canvas == nullptr);
    const int W = 64, H = 36;
    CHECK(sc_canvas_create(dev, W, H, &canvas) == SC_OK);
    if (!canvas) return 1;
    std::vector<uint8_t> img(W * H * 4);

    // Clear: every pixel the colour asked for.
    CHECK(sc_canvas_clear(canvas, 0.0f, 0.5f, 1.0f, 1.0f) == SC_OK);
    CHECK(sc_canvas_read_bgra(canvas, img.data(), W * 4) == SC_OK);
    Pixel p = at(img, W, 10, 10);
    CHECK(p.b == 255 && close_to(p.g, 128) && p.r == 0 && p.a == 255);
    CHECK(sc_canvas_read_bgra(canvas, img.data(), W * 4 - 1) == SC_ERR_ARGUMENT);

    // A solid red 4x4 picture drawn into 16,8 .. 48,24 covers exactly that rectangle.
    std::vector<uint8_t> red(4 * 4 * 4);
    for (size_t i = 0; i < red.size(); i += 4) { red[i] = 0; red[i + 1] = 0; red[i + 2] = 255; red[i + 3] = 255; }
    CHECK(sc_canvas_clear(canvas, 0, 0, 0, 1) == SC_OK);
    CHECK(sc_canvas_draw_bgra(canvas, red.data(), 4, 4, 16, 16, 8, 32, 16, 1.0f) == SC_OK);
    CHECK(sc_canvas_read_bgra(canvas, img.data(), W * 4) == SC_OK);
    p = at(img, W, 30, 15);
    CHECK(p.r == 255 && p.g == 0 && p.b == 0);
    p = at(img, W, 15, 15);
    CHECK(p.r == 0);
    p = at(img, W, 48, 15);
    CHECK(p.r == 0);
    p = at(img, W, 16, 8);
    CHECK(p.r == 255);
    p = at(img, W, 47, 23);
    CHECK(p.r == 255);

    // Half opacity over black: half red.
    CHECK(sc_canvas_clear(canvas, 0, 0, 0, 1) == SC_OK);
    CHECK(sc_canvas_draw_bgra(canvas, red.data(), 4, 4, 16, 0, 0, W, H, 0.5f) == SC_OK);
    CHECK(sc_canvas_read_bgra(canvas, img.data(), W * 4) == SC_OK);
    p = at(img, W, 20, 20);
    CHECK(close_to(p.r, 128) && p.g == 0 && p.a == 255);

    CHECK(sc_canvas_draw_bgra(canvas, red.data(), 4, 4, 8, 0, 0, W, H, 1.0f) == SC_ERR_ARGUMENT);  // stride too small

    // The log has the device line, and draining empties it.
    char buf[4096];
    int n = sc_log_drain(buf, sizeof buf);
    CHECK(n > 0);
    CHECK(std::string(buf, n).find("device:") != std::string::npos);
    while (sc_log_drain(buf, sizeof buf) > 0) {}
    CHECK(sc_log_drain(buf, sizeof buf) == 0);

    sc_canvas_destroy(canvas);
    sc_canvas_destroy(nullptr);
    sc_device_destroy(dev);

    // The crash gate: a fault inside a call shuts that device off and the program carries on.
    for (int kind = 1; kind <= 2; ++kind) {
#ifdef SPRIGCORE_ASAN
        if (kind == 2) break;  // AddressSanitizer stops the program on an access violation, by design
#endif
        sc_device *broken = nullptr;
        CHECK(sc_device_create(-1, SC_DEVICE_WARP, &broken) == SC_OK);
        CHECK(sc_debug_fault(broken, 0) == SC_OK);
        CHECK(sc_debug_fault(broken, kind) == SC_ERR_INTERNAL);
        sc_canvas *after = nullptr;
        CHECK(sc_canvas_create(broken, 8, 8, &after) == SC_ERR_FAULTED);
        CHECK(after == nullptr);
        sc_device_destroy(broken);
    }

    // The compositor: an 8x8 picture of four colours laid out at its own size (texel centres land on pixel
    // centres, so the colours are exact), then the same drawn inside a sprig placed beside it.
    sc_device *d2 = nullptr;
    CHECK(sc_device_create(-1, SC_DEVICE_WARP, &d2) == SC_OK);
    if (!d2) return 1;
    std::vector<uint8_t> quad(8 * 8 * 4);
    for (int y = 0; y < 8; ++y) {
        for (int x = 0; x < 8; ++x) {
            uint8_t *px = &quad[(static_cast<size_t>(y) * 8 + x) * 4];  // RGBA
            const bool right = x >= 4, low = y >= 4;
            px[0] = (!right && !low) || (right && low) ? 255 : 0;
            px[1] = (right != low) && right ? 255 : (right && low ? 255 : 0);
            px[2] = (low && !right) || (right && low) ? 255 : 0;
            px[3] = 255;
        }
    }
    sc_upload how = {};
    how.format = SC_FMT_RGBA;
    how.width = how.height = 8;
    how.stride = 32;
    CHECK(sc_source_upload(d2, 11, quad.data(), &how) == SC_OK);
    sc_item items[2] = {};
    items[0].source = 11;
    items[0].scale = 1;
    items[0].scale_y = -1;
    items[0].fade = 1;
    items[0].effects = -1;
    items[1] = items[0];
    items[1].source = 99;
    items[1].part = 500;  // the sprig below
    items[1].x = 16;
    items[0].align = items[1].align = 0;  // top left
    sc_scene scenes[2] = {{500, 8, 8, 0, 1}, {1, 32, 16, 0, 2}};
    sc_snapshot snap = {scenes, 2, items, 2, nullptr, 0};
    CHECK(sc_snapshot_set(d2, &snap) == SC_OK);
    sc_canvas *c2 = nullptr;
    CHECK(sc_canvas_create(d2, 32, 16, &c2) == SC_OK);
    if (!c2) return 1;
    CHECK(sc_canvas_render(c2, 1, 0.0) == SC_OK);
    std::vector<uint8_t> out(32 * 16 * 4);
    CHECK(sc_canvas_read_bgra(c2, out.data(), 32 * 4) == SC_OK);
    Pixel tl = at(out, 32, 1, 1), br = at(out, 32, 6, 6), sprig = at(out, 32, 17, 1), empty = at(out, 32, 30, 14);
    std::printf("compositor pixels: tl %d,%d,%d,%d br %d,%d,%d,%d sprig %d,%d,%d,%d\n", tl.r, tl.g, tl.b, tl.a,
                br.r, br.g, br.b, br.a, sprig.r, sprig.g, sprig.b, sprig.a);
    CHECK(tl.r == 255 && tl.g == 0 && tl.a == 255);
    CHECK(br.r == 255 && br.g == 255 && br.b == 255);
    CHECK(sprig.r == 255 && sprig.g == 0 && sprig.a == 255);
    CHECK(empty.a == 0);
    sc_scene bad = {2, 8, 8, 1, 5};
    sc_snapshot bad_snap = {&bad, 1, items, 2, nullptr, 0};
    CHECK(sc_snapshot_set(d2, &bad_snap) == SC_ERR_ARGUMENT);
    CHECK(sc_canvas_render(c2, 12345, 0.0) == SC_OK);  // an unknown scene: see-through
    {  // An item's own shader (the Prism plugin): its picture goes through the shader, then is drawn as ever.
        static const char FLIP[] =
            "cbuffer Numbers : register(b0) {\n"
            "    float elapsed_time : packoffset(c0.x);\n"
            "    float2 uv_size : packoffset(c1.x);\n"
            "    float4 add : packoffset(c5);\n"
            "};\n"
            "Texture2D image : register(t0);\n"
            "SamplerState sc_sampler : register(s0);\n"
            "struct VertData { float4 pos : SV_Position; float2 uv : TEXCOORD0; };\n"
            "float4 sc_main(VertData v) : SV_Target {\n"
            "    float4 c = image.Sample(sc_sampler, v.uv);\n"
            "    float right_size = uv_size.x == 8.0 && uv_size.y == 8.0 ? 1.0 : 0.0;\n"
            "    return float4(saturate(1.0 - c.rgb + add.rgb), c.a) * right_size;\n"
            "}\n";
        CHECK(sc_shader_set(d2, 77, FLIP, static_cast<int>(sizeof FLIP - 1)) == SC_OK);
        static const char BROKEN[] = "float4 sc_main() : SV_Target { return nothing_here; }";
        CHECK(sc_shader_set(d2, 78, BROKEN, static_cast<int>(sizeof BROKEN - 1)) == SC_ERR_SHADER);
        CHECK(std::string(sc_last_error()).find("error") != std::string::npos);
        sc_effects fx = {};
        fx.key_color[1] = 1.0f;
        fx.similarity = 0.4f;
        fx.smoothness = 0.08f;
        fx.spill = 0.1f;
        fx.luma[1] = 1.0f;
        fx.gamma = fx.contrast = fx.saturation = fx.opacity = fx.lut_amount = 1.0f;
        fx.tint[0] = fx.tint[1] = fx.tint[2] = 1.0f;
        fx.shader = 77;
        const float add[4] = {0.0f, 0.0f, -1.0f, 0.0f};  // the file's first own number: blue taken out again
        std::memcpy(fx.shader_numbers, add, sizeof add);
        sc_item shown = items[0];
        shown.effects = 0;
        sc_scene one = {7, 32, 16, 0, 1};
        sc_snapshot shaded = {&one, 1, &shown, 1, &fx, 1};
        CHECK(sc_snapshot_set(d2, &shaded) == SC_OK);
        CHECK(sc_canvas_render(c2, 7, 0.0) == SC_OK);
        std::vector<uint8_t> got(32 * 16 * 4);
        CHECK(sc_canvas_read_bgra(c2, got.data(), 32 * 4) == SC_OK);
        Pixel was_red = at(got, 32, 1, 1), was_white = at(got, 32, 6, 6), outside = at(got, 32, 30, 14);
        std::printf("shader pixels: red -> %d,%d,%d,%d white -> %d,%d,%d,%d\n", was_red.r, was_red.g, was_red.b,
                    was_red.a, was_white.r, was_white.g, was_white.b, was_white.a);
        CHECK(close_to(was_red.r, 0) && close_to(was_red.g, 255) && close_to(was_red.b, 0) && was_red.a == 255);
        CHECK(close_to(was_white.r, 0) && close_to(was_white.g, 0) && close_to(was_white.b, 0) && was_white.a == 255);
        CHECK(outside.a == 0);
        fx.shader = 78;  // a shader that never compiled: the picture is drawn as it is
        CHECK(sc_snapshot_set(d2, &shaded) == SC_OK);
        CHECK(sc_canvas_render(c2, 7, 0.0) == SC_OK);
        CHECK(sc_canvas_read_bgra(c2, got.data(), 32 * 4) == SC_OK);
        CHECK(at(got, 32, 1, 1).r == 255 && at(got, 32, 1, 1).g == 0);
        fx.shader = 77;
        CHECK(sc_shader_set(d2, 77, nullptr, 0) == SC_OK);  // forgotten: as it is again
        CHECK(sc_snapshot_set(d2, &shaded) == SC_OK);
        CHECK(sc_canvas_render(c2, 7, 0.0) == SC_OK);
        CHECK(sc_canvas_read_bgra(c2, got.data(), 32 * 4) == SC_OK);
        CHECK(at(got, 32, 1, 1).r == 255 && at(got, 32, 1, 1).g == 0);
        CHECK(sc_snapshot_set(d2, &snap) == SC_OK);
    }
    // Transitions: at the start a fade shows the outgoing scene exactly; at the end, the incoming one.
    sc_transition fade = {};
    fade.mode = SC_TRANSITION_FADE;
    fade.seconds = 0.3f;
    std::vector<uint8_t> mixed(32 * 16 * 4);
    CHECK(sc_canvas_render_transition(c2, 1, 12345, 0.0, &fade, 0.0f) == SC_OK);
    CHECK(sc_canvas_read_bgra(c2, mixed.data(), 32 * 4) == SC_OK);
    CHECK(mixed == out);
    CHECK(sc_canvas_render_transition(c2, 1, 12345, 0.0, &fade, 1.0f) == SC_OK);
    CHECK(sc_canvas_read_bgra(c2, mixed.data(), 32 * 4) == SC_OK);
    CHECK(at(mixed, 32, 1, 1).a == 0);
    for (int mode = SC_TRANSITION_FADE; mode <= SC_TRANSITION_BLOOM; ++mode) {
        sc_transition t = fade;
        t.mode = mode;
        t.softness = 0.2f;
        CHECK(sc_canvas_render_transition(c2, 1, 12345, 0.0, &t, 0.5f) == SC_OK);
    }
    // Stinger: with no clip yet it just cuts at the cut point; a solid clip covers the canvas (centred, cropped).
    {
        sc_transition sting = fade;
        sting.mode = SC_TRANSITION_STINGER;
        sting.cut_seconds = 0.15f;
        CHECK(sc_canvas_render_transition(c2, 1, 12345, 0.0, &sting, 0.1f) == SC_OK);
        CHECK(sc_canvas_read_bgra(c2, mixed.data(), 32 * 4) == SC_OK);
        CHECK(mixed == out);  // before the cut: the old scene
        CHECK(sc_canvas_render_transition(c2, 1, 12345, 0.0, &sting, 0.6f) == SC_OK);
        CHECK(sc_canvas_read_bgra(c2, mixed.data(), 32 * 4) == SC_OK);
        CHECK(at(mixed, 32, 1, 1).a == 0);  // after it: the new one (see-through)
        sting.overlay = 11;  // the 8 x 8 picture: red top left
        CHECK(sc_canvas_render_transition(c2, 1, 12345, 0.0, &sting, 0.6f) == SC_OK);
        CHECK(sc_canvas_read_bgra(c2, mixed.data(), 32 * 4) == SC_OK);
        Pixel clip = at(mixed, 32, 1, 1);
        std::printf("stinger pixel: %d,%d,%d,%d\n", clip.r, clip.g, clip.b, clip.a);
        CHECK(clip.r > 200 && clip.g < 40 && clip.a == 255);
    }
    fade.mode = 99;
    CHECK(sc_canvas_render_transition(c2, 1, 12345, 0.0, &fade, 0.5f) == SC_ERR_ARGUMENT);

    // Move: the picture glides from the top left to the bottom right; the sprig, only in the old bloom, fades away.
    // At the start it is the old bloom exactly, and at the end the new one.
    {
        auto place = [](sc_move_piece &p, uint64_t source, uint64_t part, float x, float y) {
            p = sc_move_piece{};
            p.source = source;
            p.part = part;
            const float corners[4][4] = {{x, y, 0, 0}, {x + 8, y, 1, 0}, {x, y + 8, 0, 1}, {x + 8, y + 8, 1, 1}};
            std::memcpy(p.quad, corners, sizeof corners);
            p.opacity = 1;
            p.effects = -1;
            p.paired = -1;
        };
        sc_move_piece pieces[3];
        place(pieces[0], 11, 0, 0, 0);
        place(pieces[1], 99, 500, 16, 0);
        place(pieces[2], 11, 0, 24, 8);
        pieces[2].paired = 0;
        sc_move mv = {pieces, 2, 1, nullptr, 0, SC_MOVE_SMOOTH, SC_MOVE_FADE};
        std::vector<uint8_t> moved(32 * 16 * 4);
        CHECK(sc_canvas_render_move(c2, &mv, 0.0, 0.0f) == SC_OK);
        CHECK(sc_canvas_read_bgra(c2, moved.data(), 32 * 4) == SC_OK);
        CHECK(moved == out);
        CHECK(sc_canvas_render_move(c2, &mv, 0.0, 1.0f) == SC_OK);
        CHECK(sc_canvas_read_bgra(c2, moved.data(), 32 * 4) == SC_OK);
        Pixel there = at(moved, 32, 25, 9), left = at(moved, 32, 1, 1), gone = at(moved, 32, 17, 1);
        CHECK(there.r == 255 && there.g == 0 && there.a == 255);
        CHECK(left.a == 0 && gone.a == 0);
        CHECK(sc_canvas_render_move(c2, &mv, 0.0, 0.5f) == SC_OK);
        sc_move_piece drawn[4];
        CHECK(sc_move_frame(&mv, 0.5f, 32, 16, drawn, 4) == 2);  // the sprig half gone, the picture half way
        CHECK(drawn[0].source == 11 && std::abs(drawn[0].quad[0][0] - 12.0f) < 1e-3f);
        CHECK(drawn[1].part == 500 && drawn[1].opacity > 0.99f);
        CHECK(sc_move_frame(&mv, 0.5f, 32, 16, drawn, 1) == SC_ERR_ARGUMENT);  // too little room
        mv.easing = 42;
        CHECK(sc_canvas_render_move(c2, &mv, 0.0, 0.5f) == SC_ERR_ARGUMENT);
    }

    // NV12 for encoders, BT.709 limited range: red is Y 63, Cb 102, Cr 240; white Y 235; see-through is black.
    CHECK(sc_canvas_render(c2, 1, 0.0) == SC_OK);
    std::vector<uint8_t> nv12(32 * 16 * 3 / 2);
    CHECK(sc_canvas_read_nv12(c2, nv12.data(), 32, 16, SC_SCALE_BILINEAR) == SC_OK);
    const uint8_t *cbcr = nv12.data() + 32 * 16;
    std::printf("nv12: red Y %d Cb %d Cr %d, white Y %d, empty Y %d Cb %d Cr %d\n", nv12[1 * 32 + 1], cbcr[0], cbcr[1],
                nv12[6 * 32 + 6], nv12[14 * 32 + 30], cbcr[7 * 32 + 30], cbcr[7 * 32 + 31]);
    CHECK(close_to(nv12[1 * 32 + 1], 63, 1) && close_to(cbcr[0], 102, 1) && close_to(cbcr[1], 240, 1));
    CHECK(close_to(nv12[6 * 32 + 6], 235, 1));
    CHECK(nv12[14 * 32 + 30] == 16 && cbcr[7 * 32 + 30] == 128 && cbcr[7 * 32 + 31] == 128);
    for (int mode = SC_SCALE_BILINEAR; mode <= SC_SCALE_LANCZOS; ++mode) {  // half size: the corners stay
        std::vector<uint8_t> half(16 * 8 * 3 / 2);
        CHECK(sc_canvas_read_nv12(c2, half.data(), 16, 8, mode) == SC_OK);
        if (!close_to(half[0], 63, 1) || half[7 * 16 + 15] != 16) {
            std::printf("FAILED NV12 scaled with mode %d: Y %d and %d\n", mode, half[0], half[7 * 16 + 15]);
            ++failures;
        }
    }
    CHECK(sc_canvas_read_nv12(c2, nv12.data(), 31, 16, SC_SCALE_BILINEAR) == SC_ERR_ARGUMENT);  // odd
    sc_canvas_destroy(c2);
    sc_device_destroy(d2);
    sc_device_destroy(nullptr);

    // ---- The engine: its own frame thread draws the same picture, shows it in a window, and survives faults.
    sc_engine *eng = nullptr;
    CHECK(sc_engine_create(-1, SC_DEVICE_WARP, &eng) == SC_OK);
    if (!eng) return 1;
    sc_engine_stats st;
    CHECK(sc_engine_set_rate(eng, 30, 1) == SC_OK);
    CHECK(sc_engine_set_rate(eng, 0, 1) == SC_ERR_ARGUMENT);
    CHECK(sc_engine_canvas_set(eng, SC_ENGINE_CANVASES, 32, 16) == SC_ERR_ARGUMENT);
    CHECK(sc_engine_canvas_set(eng, 0, 32, 16) == SC_OK);
    CHECK(sc_engine_source_upload(eng, 11, quad.data(), &how, SC_UPLOAD_KEEP) == SC_OK);
    CHECK(sc_engine_snapshot_set(eng, &snap) == SC_OK);
    CHECK(sc_engine_snapshot_set(eng, &bad_snap) == SC_ERR_ARGUMENT);
    CHECK(sc_engine_canvas_show(eng, 0, 1) == SC_OK);
    std::vector<uint8_t> got(32 * 16 * 4);
    CHECK(sc_engine_canvas_read(eng, 0, got.data(), 16, 32) == SC_ERR_ARGUMENT);  // not its size
    auto engine_draws_it = [&](const char *when) {
        std::fill(got.begin(), got.end(), uint8_t(7));
        int code = sc_engine_canvas_read(eng, 0, got.data(), 32, 16);
        CHECK(code == SC_OK);
        if (code == SC_OK && got != out) {
            std::printf("FAILED the engine's drawing %s differs from the device's\n", when);
            ++failures;
        }
    };
    engine_draws_it("at first");
    {   // A transition run by the engine's own clock: from an unknown scene it ends at once (the canvas as is).
        sc_transition t = {};
        t.mode = SC_TRANSITION_FADE;
        t.seconds = 0.2f;
        CHECK(sc_engine_canvas_transition(eng, 0, 777, &t) == SC_OK);
        engine_draws_it("with a transition from a scene that isn't there");
        t.seconds = 0;
        CHECK(sc_engine_canvas_transition(eng, 0, 1, &t) == SC_ERR_ARGUMENT);
        CHECK(sc_engine_canvas_transition(eng, 0, 0, nullptr) == SC_OK);
    }
    // Watched pictures come back without waiting: RGBA at the size asked, the same picture at full size.
    CHECK(sc_engine_canvas_watch(eng, 0, 32, 16, 0) == SC_OK);
    {
        std::vector<uint8_t> rgba(32 * 16 * 4);
        uint64_t seq = 0;
        int fresh = 0;
        double drawn = -1;
        for (int waited = 0; waited < 2000 && !fresh; waited += 10) {
            CHECK(sc_engine_canvas_take(eng, 0, rgba.data(), 32, 16, &seq, &fresh, &drawn) == SC_OK);
            if (!fresh) std::this_thread::sleep_for(std::chrono::milliseconds(10));
        }
        CHECK(fresh == 1 && seq >= 1 && drawn >= 0);
        bool same = fresh == 1;
        for (size_t i = 0; same && i < rgba.size(); i += 4)
            same = rgba[i] == out[i + 2] && rgba[i + 1] == out[i + 1] && rgba[i + 2] == out[i] && rgba[i + 3] == out[i + 3];
        if (!same) {
            std::printf("FAILED the watched picture differs from the canvas\n");
            ++failures;
        }
        int again = 1;
        const uint64_t had = seq;
        CHECK(sc_engine_canvas_take(eng, 0, rgba.data(), 8, 8, &seq, &again, &drawn) == SC_OK);
        CHECK(again == 0 && seq == had);  // not that size
        CHECK(sc_engine_canvas_watch(eng, 0, 8, 4, 30) == SC_OK);
        fresh = 0;
        for (int waited = 0; waited < 2000 && !fresh; waited += 10) {
            CHECK(sc_engine_canvas_take(eng, 0, rgba.data(), 8, 4, &seq, &fresh, &drawn) == SC_OK);
            if (!fresh) std::this_thread::sleep_for(std::chrono::milliseconds(10));
        }
        CHECK(fresh == 1);
        CHECK(sc_engine_canvas_watch(eng, 0, 0, 0, 0) == SC_OK);
    }
    // Outputs: NV12 frames queue up without waiting on the card, the same as the device's, timed by the
    // performance counter; past the queue's length the oldest are dropped and counted.
    {
        CHECK(sc_engine_output_set(eng, 0, 0, 31, 16, SC_SCALE_BILINEAR, 0) == SC_ERR_ARGUMENT);
        CHECK(sc_engine_output_set(eng, 0, SC_ENGINE_OUTPUTS, 32, 16, SC_SCALE_BILINEAR, 0) == SC_ERR_ARGUMENT);
        CHECK(sc_engine_output_set(eng, 0, 0, 32, 16, 9, 0) == SC_ERR_ARGUMENT);
        CHECK(sc_engine_output_set(eng, 0, 1, 32, 16, SC_SCALE_BILINEAR, 0) == SC_OK);
        std::vector<uint8_t> frame(32 * 16 * 3 / 2);
        int fresh = 0;
        double drawn = -1;
        uint64_t dropped = 99;
        CHECK(sc_engine_output_take(eng, 0, 1, frame.data(), frame.size() - 1, &fresh, &drawn, &dropped) ==
              SC_ERR_ARGUMENT);
        for (int waited = 0; waited < 2000 && !fresh; waited += 10) {
            CHECK(sc_engine_output_take(eng, 0, 1, frame.data(), frame.size(), &fresh, &drawn, &dropped) == SC_OK);
            if (!fresh) std::this_thread::sleep_for(std::chrono::milliseconds(10));
        }
        LARGE_INTEGER now, freq;
        QueryPerformanceCounter(&now);
        QueryPerformanceFrequency(&freq);
        const double clock = static_cast<double>(now.QuadPart) / static_cast<double>(freq.QuadPart);
        CHECK(fresh == 1 && drawn > clock - 5 && drawn <= clock);
        if (fresh && frame != nv12) {
            std::printf("FAILED the engine's NV12 frame differs from the device's\n");
            ++failures;
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(500));  // 15 frames at 30 a second, none taken
        int queued = 0;
        do {
            CHECK(sc_engine_output_take(eng, 0, 1, frame.data(), frame.size(), &fresh, &drawn, &dropped) == SC_OK);
            queued += fresh;
        } while (fresh && queued < 100);
        std::printf("output queue: %d waiting, %llu dropped\n", queued, static_cast<unsigned long long>(dropped));
        CHECK(queued >= 1 && queued <= SC_ENGINE_OUTPUT_QUEUE && dropped >= 1);
        CHECK(sc_engine_output_set(eng, 0, 1, 0, 0, SC_SCALE_BILINEAR, 0) == SC_OK);
        CHECK(sc_engine_output_take(eng, 0, 1, frame.data(), 0, &fresh, &drawn, &dropped) == SC_OK);
        CHECK(fresh == 0 && dropped == 0);
    }
    // Shared outputs: frames stay on the card as NV12 textures of a small pool, for an encoder on the engine's
    // device. A texture is the taker's until given back; with all of them out, frames are missed, not overwritten.
    {
        void *device = nullptr;
        int rebuilds = -1;
        CHECK(sc_engine_device(eng, &device, &rebuilds) == SC_OK && device != nullptr && rebuilds == 0);
        CHECK(sc_engine_output_set(eng, 0, 2, 32, 16, SC_SCALE_BILINEAR, SC_OUTPUT_SHARE) == SC_OK);
        struct Held {
            void *texture;
            uint64_t pool;
            int entry;
        };
        std::vector<Held> held;
        int state = 0;
        double drawn = 0;
        uint64_t dropped = 0;
        auto take = [&](int ms) {
            Held h = {nullptr, 0, -1};
            state = 0;
            for (int waited = 0; waited <= ms && state == 0; waited += 10) {
                CHECK(sc_engine_output_take_texture(eng, 0, 2, &h.texture, &h.pool, &h.entry, &drawn, &state,
                                                    &dropped) == SC_OK);
                if (state == 0) std::this_thread::sleep_for(std::chrono::milliseconds(10));
            }
            if (state == 1) held.push_back(h);
            return state == 1;
        };
        take(2000);
        if (state == -1) {
            std::printf("shared outputs: this device can't draw NV12 textures (not checked here)\n");
        } else {
            CHECK(state == 1 && !held.empty() && held[0].texture && held[0].pool >= 1 && drawn > 0);
            if (!held.empty()) {  // the texture holds the same NV12 as the read-back path gives
                auto *d3d = static_cast<ID3D11Device *>(device);
                auto *texture = static_cast<ID3D11Texture2D *>(held[0].texture);
                ID3D11DeviceContext *context = nullptr;
                d3d->GetImmediateContext(&context);
                D3D11_TEXTURE2D_DESC td;
                texture->GetDesc(&td);
                CHECK(td.Format == DXGI_FORMAT_NV12 && td.Width == 32 && td.Height == 16);
                td.Usage = D3D11_USAGE_STAGING;
                td.BindFlags = 0;
                td.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
                ID3D11Texture2D *copy = nullptr;
                D3D11_MAPPED_SUBRESOURCE m;
                if (SUCCEEDED(d3d->CreateTexture2D(&td, nullptr, &copy))) {
                    context->CopyResource(copy, texture);
                    if (SUCCEEDED(context->Map(copy, 0, D3D11_MAP_READ, 0, &m))) {
                        const auto *rows = static_cast<const uint8_t *>(m.pData);
                        bool same = true;
                        for (int row = 0; row < 24 && same; ++row)  // 16 rows of Y, then 8 of CbCr
                            same = std::memcmp(rows + static_cast<size_t>(row) * m.RowPitch, nv12.data() + row * 32, 32) == 0;
                        if (!same) {
                            std::printf("FAILED the shared NV12 texture differs from the read-back frame\n");
                            ++failures;
                        }
                        context->Unmap(copy, 0);
                    } else {
                        std::printf("shared outputs: the NV12 copy can't be read here (pixels not checked)\n");
                    }
                    copy->Release();
                } else {
                    std::printf("shared outputs: no NV12 copy here (pixels not checked)\n");
                }
                context->Release();
            }
            while (take(300)) {}  // keep every texture: the pool runs dry
            std::printf("shared outputs: %d textures out, %llu frames missed\n", static_cast<int>(held.size()),
                        static_cast<unsigned long long>(dropped));
            CHECK(static_cast<int>(held.size()) == SC_ENGINE_SHARE_POOL);
            for (size_t a = 0; a < held.size(); ++a)
                for (size_t b = a + 1; b < held.size(); ++b) CHECK(held[a].entry != held[b].entry);
            CHECK(!take(200) && dropped >= 1);
            const Held back = held[0];
            CHECK(sc_engine_output_give_back(eng, 0, 2, back.pool, back.entry) == SC_OK);
            CHECK(take(2000) && held.back().entry == back.entry && held.back().texture == back.texture);
            CHECK(sc_engine_output_give_back(eng, 0, 2, back.pool, 99) == SC_ERR_ARGUMENT);
        }
        CHECK(sc_engine_output_set(eng, 0, 2, 0, 0, SC_SCALE_BILINEAR, 0) == SC_OK);
        for (const Held &h : held) {
            CHECK(sc_engine_output_give_back(eng, 0, 2, h.pool, h.entry) == SC_OK);  // a pool that's gone: forgotten
            sc_com_release(h.texture);
        }
        sc_com_release(device);
    }
    CHECK(wait_until(eng, [](const sc_engine_stats &s) { return s.ticks >= 3; }, 2000, st));
    print_stats("running", st);
    CHECK(st.running == 1 && st.faulted == 0 && st.canvases == 1 && st.sources == 1);

    // A preview window (hidden; Windows still takes the frames).
    HWND window = CreateWindowExW(0, L"STATIC", L"sprigcore preview check", WS_OVERLAPPEDWINDOW, 0, 0, 200, 120,
                                  nullptr, nullptr, GetModuleHandleW(nullptr), nullptr);
    CHECK(window != nullptr);
    int preview = 0;
    CHECK(sc_engine_preview_attach(eng, 0, nullptr, 0, 0x101820, &preview) == SC_ERR_ARGUMENT);
    if (window) {
        CHECK(sc_engine_preview_attach(eng, 0, window, 0, 0x101820, &preview) == SC_OK);
        int again = 0;
        CHECK(sc_engine_preview_attach(eng, 0, window, 0, 0, &again) == SC_ERR_ARGUMENT);  // one per window
        CHECK(wait_until(eng, [](const sc_engine_stats &s) { return s.presented + s.preview_skips >= 3; }, 3000, st));
        print_stats("previewing", st);
        CHECK(st.previews == 1 && st.faulted == 0);
        CHECK(sc_engine_preview_detach(eng, preview) == SC_OK);
        CHECK(sc_engine_preview_detach(eng, preview) == SC_ERR_ARGUMENT);
        DestroyWindow(window);
    }

    // Crash gates: a C++ exception, a lost card and an access violation inside a frame each rebuild the device,
    // and the kept picture and snapshot come back by themselves.
    int expected = 0;
    for (int kind : {1, 3, 2}) {
#ifdef SPRIGCORE_ASAN
        if (kind == 2) continue;
#endif
#ifndef _MSC_VER
        if (kind == 2) continue;  // only MSVC's /EHa turns the fault into an exception
#endif
        ++expected;
        CHECK(sc_engine_debug_fault(eng, kind) == SC_OK);
        const bool rebuilt = wait_until(eng, [&](const sc_engine_stats &s) { return s.rebuilds >= expected; }, 3000, st);
        CHECK(rebuilt);
        print_stats("after a fault", st);
        CHECK(st.faulted == 0 && st.running == 1);
        engine_draws_it("after a rebuild");
    }
    // Screen capture in the engine: a display captured on the engine's device and read back, a window whose capture
    // ends when it closes. CI may have no desktop to capture: then the capture says it couldn't, and nothing breaks.
    {
        CHECK(sc_engine_source_capture(eng, 21, 0, 1, 64, 0) == SC_ERR_ARGUMENT);  // unknown flags
        int state = -1, w = 0, h = 0;
        uint64_t frames = 0;
        CHECK(sc_engine_capture_state(eng, 21, &state, &w, &h, &frames) == SC_OK && state == SC_SCREEN_NONE);
        auto settle = [&](uint64_t id) {
            for (int waited = 0; waited < 3000; waited += 20) {
                sc_engine_capture_state(eng, id, &state, &w, &h, &frames);
                if (state != SC_SCREEN_STARTING) break;
                std::this_thread::sleep_for(std::chrono::milliseconds(20));
            }
        };
        const POINT origin = {0, 0};
        HMONITOR monitor = MonitorFromPoint(origin, MONITOR_DEFAULTTOPRIMARY);
        CHECK(sc_engine_source_capture(eng, 21, 0, reinterpret_cast<uint64_t>(monitor), SC_SCREEN_CURSOR, 16) ==
              SC_OK);
        settle(21);
        std::printf("display capture: state %d, %dx%d, %llu pictures\n", state, w, h,
                    static_cast<unsigned long long>(frames));
        CHECK(state == SC_SCREEN_RUNNING || state == SC_SCREEN_ENDED || state == SC_SCREEN_REFUSED);
        if (state == SC_SCREEN_RUNNING) {
            CHECK(w > 0 && h > 0 && frames > 0);
            int rw = 0, rh = 0;
            CHECK(sc_engine_capture_read(eng, 21, nullptr, 0, 0, 0, &rw, &rh) == SC_OK);  // its size only
            CHECK(rw == w && rh == h);
            std::vector<uint8_t> screen(static_cast<size_t>(rw) * rh * 4);
            CHECK(sc_engine_capture_read(eng, 21, screen.data(), rw * 4, rw, rh, &rw, &rh) == SC_OK);
            CHECK(sc_engine_source_capture_hold(eng, 21, 1) == SC_OK);
            CHECK(sc_engine_source_capture_hold(eng, 21, 0) == SC_OK);
        }
        engine_draws_it("while a display is captured");
        CHECK(sc_engine_source_capture(eng, 21, 0, 0, 0, 0) == SC_OK);  // stopped: the source keeps its picture
        CHECK(sc_engine_capture_state(eng, 21, &state, nullptr, nullptr, nullptr) == SC_OK && state == SC_SCREEN_NONE);

        {  // The capture helper's way: captured on a device of its own, shared with the engine on the card.
            void *engine_device = nullptr;
            int engine_rebuilds = 0;
            uint32_t low = 0;
            int32_t high = 0;
            CHECK(sc_engine_device(eng, &engine_device, &engine_rebuilds) == SC_OK && engine_device);
            CHECK(sc_d3d_device_luid(engine_device, &low, &high) == SC_OK);
            sc_capture_feed *feed = nullptr;
            CHECK(sc_capture_feed_create(low, high, 0, 0, 0, 0, L"sprigcore-feed-check", &feed) == SC_ERR_ARGUMENT);
            CHECK(sc_capture_feed_create(low, high, 0, reinterpret_cast<uint64_t>(monitor), SC_SCREEN_CURSOR, 16,
                                         L"sprigcore-feed-check", &feed) == SC_OK && feed);
            sc_capture_feed *twice = nullptr;  // a block of that name is there already
            CHECK(sc_capture_feed_create(low, high, 0, reinterpret_cast<uint64_t>(monitor), 0, 16,
                                         L"sprigcore-feed-check", &twice) == SC_ERR_DEVICE && !twice);
            CHECK(sc_engine_source_shared(eng, 23, L"sprigcore-feed-check") == SC_OK);
            int fstate = SC_SCREEN_STARTING, fw = 0, fh = 0;
            uint64_t fframes = 0;
            for (int waited = 0; waited < 7000 && fstate == SC_SCREEN_STARTING; waited += 20) {
                std::this_thread::sleep_for(std::chrono::milliseconds(20));
                CHECK(sc_capture_feed_state(feed, &fstate, &fw, &fh, &fframes) == SC_OK);
            }
            std::printf("capture feed: state %d, %dx%d, %llu pictures\n", fstate, fw, fh,
                        static_cast<unsigned long long>(fframes));
            CHECK(fstate == SC_SCREEN_RUNNING || fstate == SC_SCREEN_ENDED || fstate == SC_SCREEN_REFUSED);
            if (fstate == SC_SCREEN_RUNNING) CHECK(fw > 0 && fh > 0 && fframes > 0);
            engine_draws_it("while the helper's capture is shown");
            CHECK(sc_engine_source_shared(eng, 23, nullptr) == SC_OK);
            sc_capture_feed_destroy(feed);
            sc_capture_feed_destroy(nullptr);
            engine_draws_it("after the helper's capture ended");
        }

        HWND window = CreateWindowExW(0, L"STATIC", L"sprigcore capture check", WS_OVERLAPPEDWINDOW | WS_VISIBLE, 40,
                                      40, 200, 120, nullptr, nullptr, GetModuleHandleW(nullptr), nullptr);
        if (window) {
            CHECK(sc_engine_source_capture(eng, 22, reinterpret_cast<uint64_t>(window), 0, 0, 0) == SC_OK);
            for (int i = 0; i < 50; ++i) {  // a window only draws while its messages are read
                MSG msg;
                while (PeekMessageW(&msg, nullptr, 0, 0, PM_REMOVE)) DispatchMessageW(&msg);
                std::this_thread::sleep_for(std::chrono::milliseconds(20));
                sc_engine_capture_state(eng, 22, &state, &w, &h, &frames);
                if (state != SC_SCREEN_STARTING) break;
            }
            std::printf("window capture: state %d, %dx%d\n", state, w, h);
            const bool ran = state == SC_SCREEN_RUNNING;
            DestroyWindow(window);
            if (ran) {
                for (int waited = 0; waited < 3000 && state == SC_SCREEN_RUNNING; waited += 20) {
                    std::this_thread::sleep_for(std::chrono::milliseconds(20));
                    sc_engine_capture_state(eng, 22, &state, nullptr, nullptr, nullptr);
                }
                CHECK(state == SC_SCREEN_ENDED);  // closed: SprigCast looks for it again
            }
            CHECK(sc_engine_source_forget(eng, 22) == SC_OK);
        }
        // A window with its pop-ups: the display, cut to where the window is, so the picture is the window's size.
        HWND framed = CreateWindowExW(0, L"STATIC", L"sprigcore pop-up check", WS_POPUP | WS_VISIBLE, 60, 60, 240, 160,
                                      nullptr, nullptr, GetModuleHandleW(nullptr), nullptr);
        if (framed) {
            HMONITOR on = MonitorFromWindow(framed, MONITOR_DEFAULTTOPRIMARY);
            CHECK(sc_engine_source_capture(eng, 24, reinterpret_cast<uint64_t>(framed), reinterpret_cast<uint64_t>(on),
                                           0, 0) == SC_OK);
            for (int i = 0; i < 100; ++i) {
                MSG msg;
                while (PeekMessageW(&msg, nullptr, 0, 0, PM_REMOVE)) DispatchMessageW(&msg);
                std::this_thread::sleep_for(std::chrono::milliseconds(20));
                sc_engine_capture_state(eng, 24, &state, &w, &h, &frames);
                if (state != SC_SCREEN_STARTING && (state != SC_SCREEN_RUNNING || frames > 0)) break;
            }
            std::printf("window with pop-ups: state %d, %dx%d, %llu pictures\n", state, w, h,
                        static_cast<unsigned long long>(frames));
            CHECK(state == SC_SCREEN_RUNNING || state == SC_SCREEN_ENDED || state == SC_SCREEN_REFUSED);
            if (state == SC_SCREEN_RUNNING && frames > 0) CHECK(w <= 240 * 3 && h <= 160 * 3 && w >= 2 && h >= 2);
            DestroyWindow(framed);
            CHECK(sc_engine_source_forget(eng, 24) == SC_OK);
        }
        CHECK(sc_engine_source_forget(eng, 21) == SC_OK);
    }
    // A stuck frame: the watchdog says so, and the engine goes on afterwards.
    CHECK(sc_engine_debug_fault(eng, 4) == SC_OK);
    CHECK(wait_until(eng, [](const sc_engine_stats &s) { return s.hung == 1; }, 3000, st));
    // (the frames missed are counted just after the stuck one ends, so wait for both)
    CHECK(wait_until(eng, [](const sc_engine_stats &s) { return s.hung == 0 && s.late > 0; }, 5000, st));
    print_stats("after a stuck frame", st);
    CHECK(st.late > 0 && st.faulted == 0);
    engine_draws_it("after a stuck frame");
    // Faulting over and over: the engine gives up (render/native_again.py starts another) and says so.
    for (int i = 0; i < 10 && !st.faulted; ++i) {
        const int before = st.rebuilds;
        sc_engine_debug_fault(eng, 3);
        wait_until(eng, [&](const sc_engine_stats &s) { return s.rebuilds > before || s.faulted; }, 3000, st);
    }
    print_stats("after many faults", st);
    CHECK(st.faulted == 1);
    CHECK(sc_engine_source_upload(eng, 11, quad.data(), &how, 0) == SC_ERR_FAULTED);
    CHECK(sc_engine_canvas_read(eng, 0, got.data(), 32, 16) == SC_ERR_FAULTED);
    sc_engine_destroy(eng);
    sc_engine_destroy(nullptr);
    check_card_upload();
    for (int lines; (lines = sc_log_drain(buf, sizeof buf)) > 0;) std::printf("%.*s", lines, buf);

    if (failures) {
        std::printf("%d check(s) failed\n", failures);
        return 1;
    }
    std::printf("all engine checks passed\n");
    return 0;
}
