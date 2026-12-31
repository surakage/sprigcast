// The sound mixer (sc_mixer_*, docs/native-engine.md "Sound"): one 48 kHz stereo mix of every sound, a block of
// SC_MIXER_BLOCK samples (about 21 ms) at a time, on a thread of its own paced by the clock. It never waits on
// Python: sounds Python still makes are pushed into a short queue each, sounds the engine plays (sc_media) are read
// straight from their player, and outputs take finished blocks from queues of their own.
//
// Per sound mono, balance, delay (sync offset), the fade of a sound per
// bloom, volume; ducking of everything else while a voice talks; named tracks (stream, recording, VOD-safe, voice,
// clips, track 4, track 5, and Source record's clean track); and the monitor mix for your speakers.
#include "base.h"
#include "media.h"
#include "ffmpeg.h"
#include "voice_shift.h"

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <map>
#include <memory>
#include <mutex>
#include <set>
#include <string>
#include <thread>
#include <vector>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

namespace {

constexpr int BLOCK = SC_MIXER_BLOCK;
constexpr int RATE = 48000;
constexpr float FLOOR_DB = -60.0f;
constexpr double BLOOM_FADE_S = 0.25;
constexpr int MAX_DELAY_MS = 2000;
// libavfilter's major version the declarations in ffmpeg.h follow (FFmpeg 7 and 8: 10 and 11; the calls used have
// stayed the same): the one PyAV's libavcodec goes with.
constexpr unsigned FILTERS_MAJOR = LIBAVCODEC_VERSION_MAJOR - 51;
constexpr size_t MAX_QUEUED = RATE / 5;                 // a pushed sound keeps at most 200 ms queued
constexpr size_t INBOX_MOST = RATE;                       // ... and at most a second waits to be taken in
constexpr size_t LEAD = BLOCK;                            // ... and plays once it has a block ahead
// A sound that delivers in uneven bursts (a capture card's sound while it also sends 1440p60 video, a busy Python)
// ran dry about once a second (PC 2026-11-21: the Elgato HD60 X, 30 gaps every 30 s). Each time it runs dry it keeps
// half a block more ahead, up to four blocks (85 ms); after a calm minute it gives a quarter block back. One that
// stays well ahead of that for two seconds (a capture whose clock runs fast) drops the extra, so the delay can't build.
constexpr int DECLICK = RATE / 200;  // 5 ms: a pushed sound eases down where it runs dry, and up where it's back
constexpr size_t CUSHION_STEP = BLOCK / 2;
constexpr size_t MAX_CUSHION = BLOCK * 4;
// A little extra (a sound card's clock a hair fast: 10 ms every 6 minutes on the PC, 0.7 build 13) is played off at
// 0.2% faster, which nobody hears; it was cut out in one piece, a small jolt in every desktop sound and mic, for good.
// More than EASE_MOST is a stall's backlog and still goes at once.
constexpr size_t EASE_STEP = 2;                           // frames a block
constexpr size_t EASE_MOST = BLOCK * 2;
constexpr int EASE_TAPS = 16;
// What a sound may ask to keep ahead (sc_mixer_source_cushion): a phone's sound, which shows a quarter second late
// with its pictures anyway, keeps that quarter second here, so Python held up for a moment on a slow PC isn't a gap
// (a tester's 4 GB PC, 2026-11-27: it ran dry up to 40 times in 30 s with four blocks).
constexpr size_t MAX_ASKED = BLOCK * 16;
constexpr int CUSHION_WINDOW = 94;  // blocks: about 2 s
constexpr int CALM_WINDOWS = 30;    // windows without running dry: about a minute
constexpr size_t TAP_QUEUE = 64;                          // blocks an output keeps until taken (about 1.4 s)
constexpr int MONITOR = SC_MIXER_MONITOR;                 // a tap entry: the monitor mix
constexpr int SOURCE_TAP = SC_MIXER_SOURCE_TAP;           // a tap entry: one sound after its volume
constexpr int RAW_TAP = SC_MIXER_SOURCE_RAW_TAP;          // a tap entry: one sound before its filters
// Next-level item 19: a sound's filters rest while nobody can hear it (muted, its blooms off air and faded out, push
// to talk closed: what they'd make is silenced after them anyway), and after this many blocks of exact silence
// going in (about 2 s: their tails are done, and silence in gives silence out). Off: SPRIGCAST_NO_FILTER_REST=1.
constexpr int SILENT_REST_BLOCKS = 94;

bool filter_rest_on() {
    static const bool on = [] {
#ifdef _MSC_VER  // getenv is a C4996 warning there (an error in our build)
        char *off = nullptr;
        size_t n = 0;
        const bool said = _dupenv_s(&off, &n, "SPRIGCAST_NO_FILTER_REST") == 0 && off && *off && *off != '0';
        std::free(off);
        return !said;
#else
        const char *off = std::getenv("SPRIGCAST_NO_FILTER_REST");
        return !(off && *off && *off != '0');
#endif
    }();
    return on;
}

// SPRIGCAST_MIXER_HOLD_MS (tests): the clocked mixer's thread stops that long once, after its 20th block, as a busy
// PC holds it. SPRIGCAST_MIXER_LOST_MS: its clock goes on by that much there, as when the computer slept.
int for_tests_ms(const char *name) {  // read each time (once a mixer): a test sets it after others made theirs
#ifdef _WIN32  // the process's own block: a C runtime's copy doesn't see what Python set after it loaded
    char text[16] = {};
    const DWORD n = GetEnvironmentVariableA(name, text, sizeof text);
    return n > 0 && n < sizeof text ? std::atoi(text) : 0;
#else
    const char *text = std::getenv(name);
    return text ? std::atoi(text) : 0;
#endif
}

// SPRIGCAST_CUT_EXTRA_SOUND=1: a sound a little ahead is cut back at once, as before (EASE_STEP).
bool cut_extra() {
    static const bool on = [] {
#ifdef _MSC_VER
        char *text = nullptr;
        size_t n = 0;
        const bool said = _dupenv_s(&text, &n, "SPRIGCAST_CUT_EXTRA_SOUND") == 0 && text && *text && *text != '0';
        std::free(text);
        return said;
#else
        const char *text = std::getenv("SPRIGCAST_CUT_EXTRA_SOUND");
        return text && *text && *text != '0';
#endif
    }();
    return on;
}

using Block = std::vector<float>;  // BLOCK * 2 interleaved floats

float to_db(float value) {
    if (value <= std::pow(10.0f, FLOOR_DB / 20.0f)) return FLOOR_DB;
    return std::max(FLOOR_DB, 20.0f * std::log10(value));
}

void measure(const float *b, float gain, float &peak_db, float &rms_db) {
    float peak = 0.0f;
    double sum = 0.0;
    for (int i = 0; i < BLOCK * 2; ++i) {
        peak = std::max(peak, std::fabs(b[i]));
        sum += static_cast<double>(b[i]) * b[i];
    }
    peak_db = to_db(peak * gain);
    rms_db = to_db(static_cast<float>(std::sqrt(sum / (BLOCK * 2))) * gain);
}

// A sound's built-in filters (core/filters.py, the same numbers): gain, noise gate, compressor, limiter, invert
// polarity and ducking under another sound. Each keeps its state between blocks; new settings of the same filters
// keep it (as AudioChain.update does).
// The numbers are worked in double, as Python does, and each gain is rounded to float only when applied.
double db_gain(double db) { return std::pow(10.0, db / 20.0); }

double smoothing(double ms) { return std::exp(-1.0 / std::max(1.0, ms / 1000.0 * RATE)); }  // filters.py _coeff

double chunk_peak(const float *b, int from, int count) {
    float peak = 0.0f;
    for (int i = from * 2; i < (from + count) * 2; ++i) peak = std::max(peak, std::fabs(b[i]));
    return peak;
}

void scale(float *b, int from, int count, double gain) {
    const float g = static_cast<float>(gain);
    for (int i = from * 2; i < (from + count) * 2; ++i) b[i] *= g;
}

void ramp(float *b, int from, int count, double start, double end) {  // numpy linspace(start, end, count)
    for (int i = 0; i < count; ++i) {
        const double step = count > 1 ? (end - start) / (count - 1) : 0.0;
        const float g = static_cast<float>(i == count - 1 && count > 1 ? end : start + step * i);
        b[2 * (from + i)] *= g;
        b[2 * (from + i) + 1] *= g;
    }
}

bool both_sides_asked() {
#ifdef _MSC_VER
    char *text = nullptr;
    size_t n = 0;
    const bool said = _dupenv_s(&text, &n, "SPRIGCAST_BOTH_SIDES") == 0 && text && *text && *text != '0';
    std::free(text);
    return said;
#else
    const char *text = std::getenv("SPRIGCAST_BOTH_SIDES");
    return text && *text && *text != '0';
#endif
}

// One of FFmpeg's audio filter chains (core/filters.py FFmpegAudioFilter: equalizer, RNNoise, low cut, ...), run
// here on the mixer's thread instead of in Python a block at a time: a mic with one of these was pulled through
// Python every 21 ms, and on a busy PC its sound ran dry (PC 2026-11-21). The same chain as Python's: abuffer, the
// filters, aformat back to 48 kHz stereo float, abuffersink; a filter that holds sound back is padded with silence
// at the start, so each block comes out the size it went in.
//
// Most microphones are one channel, handed on as two alike sides, and FFmpeg worked both out: RNNoise 1.5% of a core
// for two, 0.6% for one. While a sound's sides have been the same in every sample, a chain of filters that treat the
// sides alike (one_side_does) runs on one of them and the other is a copy: the same samples out, bit for bit. The
// first block whose sides differ makes the chain again for both, fed with what it last heard so its filters know the
// sound; it stays so from then on. SPRIGCAST_BOTH_SIDES=1: always both, as before.
struct Stage {
    static constexpr int KEPT = 12;  // blocks (about a quarter second) a chain is fed again when its sides part
    AVFilterGraph *graph = nullptr;
    AVFilterContext *src = nullptr, *sink = nullptr;
    AVFrame *in = nullptr, *out = nullptr;
    int64_t pts = 0;
    std::deque<float> pending;  // filtered, interleaved, not handed out yet
    size_t held = 0;            // samples (of each side) of silence put in so far: how late the chain is
    bool one_side = false;      // the left side stands for both
    std::string made_from;      // the chain, to make it again for both sides
    std::deque<std::vector<float>> heard;  // one_side: the last KEPT blocks as they came in (one side)

    Stage() = default;
    Stage(const Stage &) = delete;
    Stage &operator=(const Stage &) = delete;
    ~Stage() { drop(); }

    void drop() {
        if (graph) sc::ffm::fg.avfilter_graph_free(&graph);
        if (in) sc::ffm::ff.av_frame_free(&in);
        if (out) sc::ffm::ff.av_frame_free(&out);
        src = sink = nullptr;
    }

    // Every filter in the chain gives two alike sides the same samples as one alone (tests/test_native_filters.py).
    static bool one_side_does(const std::string &spec) {
        static const std::set<std::string> known{"acompressor", "afftdn", "agate", "arnndn", "bass", "deesser",
                                                 "equalizer", "highpass", "treble"};
        static const bool both = both_sides_asked();
        bool any = false;
        for (size_t at = 0; at < spec.size();) {
            const size_t end = std::min(spec.find('\n', at), spec.size());
            const std::string line = spec.substr(at, end - at);
            at = end + 1;
            if (line.empty()) continue;
            if (!known.count(line.substr(0, line.find('\t')))) return false;
            any = true;
        }
        return any && !both;
    }

    static bool alike(const float *b) {
        for (int i = 0; i < BLOCK; ++i)
            if (b[2 * i] != b[2 * i + 1]) return false;
        return true;
    }

    void make(const std::string &spec, std::string &why, bool single) {
        using sc::ffm::fg;
        using sc::ffm::ff;
        one_side = single;
        made_from = spec;
        if (!sc::ffm::fg_ready.load() || !sc::ffm::ff_ready.load()) {
            why = "FFmpeg's filters aren't loaded";
            return;
        }
        graph = fg.avfilter_graph_alloc();
        in = ff.av_frame_alloc();
        out = ff.av_frame_alloc();
        if (!graph || !in || !out) {
            why = "out of memory";
            return;
        }
        // One thread: left to choose, FFmpeg starts a pool per graph (as filters.py found: 15 on the user's PC).
        fg.av_opt_set_int(graph, "threads", 1, 0);
        auto add = [&](const char *name, const std::string &args, AVFilterContext **made) -> bool {
            const AVFilter *filter = fg.avfilter_get_by_name(name);
            if (!filter) {
                why = std::string("FFmpeg has no ") + name + " filter";
                return false;
            }
            const int e = fg.avfilter_graph_create_filter(made, filter, nullptr, args.empty() ? nullptr : args.c_str(),
                                                          nullptr, graph);
            if (e < 0) {
                why = std::string(name) + ": " + sc::ffm::av_text(e);
                return false;
            }
            return true;
        };
        const std::string sides = one_side ? "mono" : "stereo";
        if (!add("abuffer", "time_base=1/48000:sample_rate=48000:sample_fmt=fltp:channel_layout=" + sides, &src)) return;
        AVFilterContext *last = src;
        size_t at = 0;
        while (at < spec.size()) {
            size_t end = spec.find('\n', at);
            if (end == std::string::npos) end = spec.size();
            const std::string line = spec.substr(at, end - at);
            at = end + 1;
            if (line.empty()) continue;
            const size_t tab = line.find('\t');
            const std::string name = line.substr(0, tab);
            AVFilterContext *made = nullptr;
            if (!add(name.c_str(), tab == std::string::npos ? std::string() : line.substr(tab + 1), &made)) return;
            if (fg.avfilter_link(last, 0, made, 0) < 0) {
                why = "couldn't link " + name;
                return;
            }
            last = made;
        }
        AVFilterContext *shape = nullptr;
        if (!add("aformat", "sample_fmts=fltp:sample_rates=48000:channel_layouts=" + sides, &shape)) return;
        if (!add("abuffersink", "", &sink)) return;
        if (fg.avfilter_link(last, 0, shape, 0) < 0 || fg.avfilter_link(shape, 0, sink, 0) < 0) {
            why = "couldn't link the chain";
            return;
        }
        const int e = fg.avfilter_graph_config(graph, nullptr);
        if (e < 0) why = "the chain couldn't be set up: " + sc::ffm::av_text(e);
    }

    // The sides came apart: the chain for both, fed the last blocks it heard (what comes out of those is dropped).
    bool widen() {
        auto wide = std::make_unique<Stage>();
        std::string why;
        wide->make(made_from, why, false);
        if (!why.empty()) return false;
        std::array<float, static_cast<size_t>(BLOCK) * 2> block{};
        for (const auto &one : heard) {
            for (int i = 0; i < BLOCK; ++i) block[2 * i] = block[2 * i + 1] = one[i];
            if (!wide->run(block.data())) return false;
        }
        std::swap(graph, wide->graph);
        std::swap(src, wide->src);
        std::swap(sink, wide->sink);
        std::swap(in, wide->in);
        std::swap(out, wide->out);
        std::swap(pending, wide->pending);
        pts = wide->pts;
        held = wide->held;
        one_side = false;
        heard.clear();
        return true;
    }

    bool run(float *b) {
        using sc::ffm::fg;
        using sc::ffm::ff;
        if (one_side) {
            if (!alike(b)) {
                if (!widen()) return false;
            } else {
                std::vector<float> one;
                if (heard.size() >= KEPT) {  // (the oldest one's memory again)
                    one = std::move(heard.front());
                    heard.pop_front();
                }
                one.resize(static_cast<size_t>(BLOCK));
                for (int i = 0; i < BLOCK; ++i) one[i] = b[2 * i];
                heard.push_back(std::move(one));
            }
        }
        in->format = AV_SAMPLE_FMT_FLTP;
        in->sample_rate = RATE;
        in->nb_samples = BLOCK;
        ff.av_channel_layout_default(&in->ch_layout, one_side ? 1 : 2);
        if (ff.av_frame_get_buffer(in, 0) < 0) return false;
        auto *l = reinterpret_cast<float *>(in->data[0]);
        for (int i = 0; i < BLOCK; ++i) l[i] = b[2 * i];
        if (!one_side) {
            auto *r = reinterpret_cast<float *>(in->data[1]);
            for (int i = 0; i < BLOCK; ++i) r[i] = b[2 * i + 1];
        }
        in->pts = pts;
        pts += BLOCK;
        if (fg.av_buffersrc_add_frame_flags(src, in, 0) < 0) {  // takes the frame's buffers either way
            ff.av_frame_unref(in);
            return false;
        }
        while (fg.av_buffersink_get_frame(sink, out) >= 0) {
            const auto *ol = reinterpret_cast<const float *>(out->data[0]);
            const auto *orr = reinterpret_cast<const float *>(out->ch_layout.nb_channels > 1 ? out->data[1]
                                                                                              : out->data[0]);
            for (int i = 0; i < out->nb_samples; ++i) {
                pending.push_back(ol[i]);
                pending.push_back(orr[i]);
            }
            ff.av_frame_unref(out);
        }
        const size_t want = static_cast<size_t>(BLOCK) * 2;
        if (pending.size() < want) {  // held back
            held += (want - pending.size()) / 2;
            pending.insert(pending.begin(), want - pending.size(), 0.0f);
        }
        std::copy(pending.begin(), pending.begin() + static_cast<std::ptrdiff_t>(want), b);
        pending.erase(pending.begin(), pending.begin() + static_cast<std::ptrdiff_t>(want));
        return true;
    }
};

// A chain, as one or more Stages one after the other. FFmpeg's vibrato never clears the 5 ms of memory it reads its
// first sound from: a voice with one started with a burst of whatever was there, a tick at best and now and then a
// sample that isn't a number, which every filter after it kept for good (PC 2026-12-27: "mic inf dB", ten voices
// "spiked my mic"). So a vibrato is a Stage of its own, given a block of silence before it is used: what it had in
// memory comes out there and goes nowhere, not into the echoes after it.
struct Graph {
    size_t held = 0;  // samples (of each side) the chain is late: its Stages' together

    // spec: a filter a line, "name\targs". Empty `why` when it was made.
    void build(const std::string &spec, std::string &why) {
        made_from = spec;
        stages.clear();
        std::string part;
        const auto close = [&](bool rinse) {
            if (part.empty() || !why.empty()) return;
            auto stage = std::make_unique<Stage>();
            stage->make(part, why, Stage::one_side_does(part));
            part.clear();
            if (!why.empty()) return;
            if (rinse) {
                std::array<float, static_cast<size_t>(BLOCK) * 2> quiet{};
                stage->run(quiet.data());
            }
            stages.push_back(std::move(stage));
        };
        size_t at = 0;
        while (at < spec.size()) {
            size_t end = spec.find('\n', at);
            if (end == std::string::npos) end = spec.size();
            const std::string line = spec.substr(at, end - at);
            at = end + 1;
            if (line.empty()) continue;
            const bool alone = line.substr(0, line.find('\t')) == "vibrato";
            if (alone) close(false);
            part += line + "\n";
            if (alone) close(true);
        }
        close(false);
        if (stages.empty() && why.empty()) {  // (nothing in it: FFmpeg's own copy, as before)
            auto stage = std::make_unique<Stage>();
            stage->make(spec, why, false);
            if (why.empty()) stages.push_back(std::move(stage));
        }
        if (!why.empty()) stages.clear();
        late();
    }

    // One block through the chain, in place. False if FFmpeg failed (the block is left as it came).
    bool process(float *b) {
        constexpr std::ptrdiff_t N = static_cast<std::ptrdiff_t>(BLOCK) * 2;
        if (stages.empty()) return false;
        for (std::ptrdiff_t i = 0; i < N; ++i)
            if (!std::isfinite(b[i])) b[i] = 0.0f;  // (a filter's memory would keep it)
        for (auto &stage : stages)
            if (!stage->run(b)) return false;
        late();
        if (std::all_of(b, b + N, [](float v) { return std::isfinite(v); })) return true;
        // A sample that isn't a number stays in a filter's memory: silence for this block and the chain made again.
        std::fill(b, b + N, 0.0f);
        if (restarts++ == 0)
            sc::log_line(SC_LOG_WARNING, "sound filter: a chain gave a sample that isn't a number; it starts again (" +
                                             made_from.substr(0, made_from.find('\t')) + "...)");
        const size_t was = held;
        std::string why;
        if (restarts <= 8) build(std::string(made_from), why);  // (not for ever: a chain that can't help it rests)
        else stages.clear();
        held = was;
        return true;
    }

private:
    std::vector<std::unique_ptr<Stage>> stages;
    std::string made_from;  // its spec, to make it again
    int restarts = 0;

    void late() {
        size_t sum = 0;
        for (const auto &stage : stages) sum += stage->held;
        held = std::max(held, sum);
    }
};

// A voice changer (SC_FILTER_VOICE): the pitch and formants moved, then a chain, then some of the original mixed back
// in, held back as long as the changed voice is. A change of any of it glides from the old sound over one block.
struct Voice {
    struct How {
        float pitch = 0.0f, formant = 0.0f, original = 0.0f;
        std::shared_ptr<Graph> chain;
        bool shifts() const { return pitch != 0.0f || formant != 0.0f; }
        bool operator==(const How &) const = default;
    };
    How now, next;  // next: from sc_mixer_source_filters_text, taken up by the mixer's next block

    // One block in place.
    void process(float *b) {
        constexpr size_t N = BLOCK * 2;
        const bool changed = now != next, was_shifting = shifting;
        std::vector<float> &before = scratch[0], &moved = scratch[1], &made = scratch[2];
        if (next.shifts()) shift.set(next.pitch, next.formant);
        if (next.shifts() && !was_shifting) {
            before.assign(past.end() - WARM * 2, past.end());
            shift.start(before);
        }
        shifting = next.shifts();
        past.insert(past.end(), b, b + N);
        if (past.size() > KEPT * 2) past.erase(past.begin(), past.end() - static_cast<std::ptrdiff_t>(KEEP * 2));
        moved.assign(b, b + N);
        if (shifting || was_shifting) shift.process(moved.data(), BLOCK);
        const float *into = shifting ? moved.data() : b, *was = was_shifting ? moved.data() : b;
        made.assign(into, into + N);
        if (changed) {
            before.assign(was, was + N);
            if (now.chain == next.chain) {  // one chain can't take this block twice: what goes into it glides
                glide(before, made);
                if (next.chain) next.chain->process(made.data());
                before = made;
            } else {
                if (now.chain) now.chain->process(before.data());
                if (next.chain) next.chain->process(made.data());
            }
            mix(now, before);
            mix(next, made);
            glide(before, made);
            now = next;
        } else {
            if (next.chain) next.chain->process(made.data());
            mix(next, made);
        }
        if (now.shifts() || now.chain || changed) ceiling(made);
        std::copy(made.begin(), made.end(), b);
    }

    size_t late(const How &how) const {
        return (how.shifts() ? sc::VoiceShift::LATENCY : 0) + (how.chain ? how.chain->held : 0);
    }

private:
    static constexpr size_t KEEP = RATE / 2, KEPT = RATE;  // the original is held back half a second at most
    static constexpr std::ptrdiff_t WARM = BLOCK * 4;          // what the shift hears before it starts
    sc::VoiceShift shift;
    bool shifting = false;
    std::vector<float> past = std::vector<float>(KEEP * 2, 0.0f);  // the sound as it came, the newest last
    std::vector<float> scratch[3];

    // From one block's sound to another's, over it (into `to`).
    static void glide(const std::vector<float> &from, std::vector<float> &to) {
        for (int i = 0; i < BLOCK; ++i) {
            const float g = static_cast<float>(i) / static_cast<float>(BLOCK - 1);
            for (int c = 0; c < 2; ++c) to[2 * i + c] = from[2 * i + c] * (1.0f - g) + to[2 * i + c] * g;
        }
    }

    // A voice's loudest moments rounded off under full scale. A recipe can come out louder than the voice went in (a
    // tone turned up, echoes on top of each other), after the mic's own limiter: the mix then cut the tops flat,
    // which crackles (PC 2026-12-27: +4 dB after a limiter at -3 dB). Below KNEE nothing changes.
    static void ceiling(std::vector<float> &out) {
        constexpr float KNEE = 0.6f, TOP = 0.95f;
        for (float &v : out) {
            const float size = std::fabs(v);
            if (size > KNEE) v = std::copysign(KNEE + (TOP - KNEE) * std::tanh((size - KNEE) / (TOP - KNEE)), v);
        }
    }

    // Some of the original into one setting's sound.
    void mix(const How &how, std::vector<float> &out) const {
        const float original = how.original;
        if (original <= 0.0f) return;
        const size_t back = std::min(late(how), KEEP - BLOCK);
        const float *dry = past.data() + past.size() - (back + BLOCK) * 2;
        for (size_t i = 0; i < static_cast<size_t>(BLOCK) * 2; ++i)
            out[i] = out[i] * (1.0f - original) + dry[i] * original;
    }
};

struct Filter {
    sc_mixer_filter settings{};
    std::string text;              // SC_FILTER_GRAPH, SC_FILTER_VOICE: its chain (Graph::build)
    std::shared_ptr<Graph> graph;  // the chain, made by sc_mixer_source_filters_text
    std::shared_ptr<Voice> voice;  // SC_FILTER_VOICE
    bool open = false;
    double held = 0.0, level = 0.0, env = 0.0, gain = 1.0;

    // other_level: the followed sound's last peak (ducking)
    void process(float *b, double other_level) {
        double p[6];
        for (int i = 0; i < 6; ++i) p[i] = settings.p[i];
        constexpr int STEP = 32;
        switch (settings.kind) {
        case SC_FILTER_GAIN:
            scale(b, 0, BLOCK, db_gain(p[0]));
            break;
        case SC_FILTER_NOISE_GATE: {  // p: close_db, open_db, attack_ms, hold_ms, release_ms
            const double open_at = db_gain(p[1]), close_at = db_gain(p[0]);
            const double step_s = static_cast<double>(STEP) / RATE;
            const double attack = step_s / std::max(0.001, p[2] / 1000.0);
            const double release = step_s / std::max(0.001, p[4] / 1000.0);
            const double hold = p[3] / 1000.0;
            for (int i = 0; i < BLOCK; i += STEP) {
                const int count = std::min(STEP, BLOCK - i);
                const double peak = chunk_peak(b, i, count);
                if (peak >= open_at) {
                    open = true;
                    held = hold;
                } else if (open && peak < close_at) {
                    held -= step_s;
                    if (held <= 0.0) open = false;
                }
                const double start = level;
                level = open ? std::min(1.0, level + attack) : std::max(0.0, level - release);
                ramp(b, i, count, start, level);
            }
            break;
        }
        case SC_FILTER_COMPRESSOR:  // p: ratio, threshold_db, attack_ms, release_ms, output_db
        case SC_FILTER_LIMITER: {   // p: threshold_db, release_ms
            const bool limiter = settings.kind == SC_FILTER_LIMITER;
            const double ratio = limiter ? 1000.0 : std::max(1.0, p[0]);
            const double threshold = limiter ? p[0] : p[1];
            const double attack = smoothing((limiter ? 0.0 : p[2]) / STEP);
            const double release = smoothing((limiter ? p[1] : p[3]) / STEP);
            const double makeup = db_gain(limiter ? 0.0 : p[4]);
            for (int i = 0; i < BLOCK; i += STEP) {
                const int count = std::min(STEP, BLOCK - i);
                const double x = chunk_peak(b, i, count);
                const double c = x > env ? attack : release;
                env = c * env + (1.0 - c) * x;
                // Python works the gain out in float32 (numpy, from _envelope's float32 out array)
                const float env_db = 20.0f * std::log10(std::max(static_cast<float>(env), 1e-6f));
                const float over = std::max(0.0f, env_db - static_cast<float>(threshold));
                const float g = std::pow(10.0f, -over * static_cast<float>(1.0 - 1.0 / ratio) / 20.0f) *
                                static_cast<float>(makeup);
                scale(b, i, count, g);
            }
            if (limiter) {
                const float ceiling = static_cast<float>(db_gain(threshold));
                for (int i = 0; i < BLOCK * 2; ++i) b[i] = std::clamp(b[i], -ceiling, ceiling);
            }
            break;
        }
        case SC_FILTER_INVERT:
            for (int i = 0; i < BLOCK * 2; ++i) b[i] = -b[i];
            break;
        case SC_FILTER_GRAPH:
            if (graph) graph->process(b);
            break;
        case SC_FILTER_VOICE:
            if (voice) voice->process(b);
            break;
        case SC_FILTER_DUCKING: {  // follow: the sound; p: amount_db, threshold_db, attack_ms, hold_ms, release_ms
            const double block_s = static_cast<double>(BLOCK) / RATE;
            if (settings.follow > 0 && other_level > db_gain(p[1]))
                held = p[3] / 1000.0;
            else
                held = std::max(0.0, held - block_s);
            const double target = held > 0.0 ? db_gain(p[0]) : 1.0;
            const double start = gain;
            if (std::fabs(target - start) < 1e-4) {
                gain = target;
                if (target != 1.0) scale(b, 0, BLOCK, target);
                break;
            }
            const double tau = (target < start ? p[2] : p[4]) / 1000.0;
            gain = start + (target - start) * (1.0 - std::exp(-block_s / std::max(tau, 1e-3)));
            ramp(b, 0, BLOCK, start, gain);
            break;
        }
        default:
            break;
        }
    }
};

struct Source {
    sc_mixer_source_settings settings{};
    std::deque<float> queued;  // pushed samples, interleaved
    bool primed = false;       // a block ahead was queued: plays from it
    bool quiet = false;        // its maker says it is silent for now: the mixer queues the silence itself
    bool eased = false;        // it ran dry: the next pushed block eases up from silence (declick)
    float last[2] = {0.0f, 0.0f};  // the last pushed frame played, eased down from when it runs dry
    sc_media *media = nullptr; // read straight from the engine's player instead
    int media_asleep = 0;
    std::vector<float> held;   // the delay's samples between blocks
    float gate = 1.0f;         // sound per bloom: its fade now
    float talk = 1.0f;         // push to talk: its gain now (1 heard, 0 not)
    float peak_db = FLOOR_DB, rms_db = FLOOR_DB, level = 0.0f;
    bool measured = false;
    uint64_t underruns = 0;
    size_t cushion = 0;                  // frames kept ahead beyond the block being played (grows when it runs dry)
    size_t floor_cushion = 0;            // ... never less than this (sc_mixer_source_cushion)
    size_t lowest = SIZE_MAX;            // the fewest frames left after a read in this window
    int window = 0, calm = 0;
    size_t ease_off = 0;                 // frames too many, being played off a few a block (ease_ahead)
    std::array<float, EASE_TAPS> before{};  // the last frames played (EASE_TAPS / 2, stereo): ease_ahead reads across them
    Block block = Block(BLOCK * 2);  // this tick's, after shaping, the fade and ducking (volume not applied)
    std::vector<Filter> filters;     // its built-in filters, in order (before mono, balance and delay)
    bool peeked = false;             // a tap wants it before its filters (the Filters window)
    int zero_blocks = 0;             // blocks in a row of exact silence going into its filters
    bool resting = false;            // its filters skipped this block (filter_rest_on)
    bool rested_unheard = false;     // ... because nobody could hear it: eased back in when they run again
    Block raw = Block(BLOCK * 2);    // this tick's before its filters, when peeked
};

struct Tap {
    std::vector<int> what;  // tracks (0..), MONITOR, or SOURCE_TAP + id
    std::deque<std::pair<int64_t, std::vector<float>>> blocks;
    uint64_t dropped = 0;
    // Straight into a writer (sc_mixer_tap_writer), with no thread of Python's between: `held` until the caller
    // has written what it took before (sc_mixer_tap_go), so no block changes places.
    sc::WriterSound sink;
    int sink_tracks = 0;
    bool held = false, paused = false, over = false;

    void silence(int64_t long_for) {  // in blocks
        for (int t = 0; !paused && !over && t < sink_tracks; ++t) {
            if (what.size() != 1 && t >= static_cast<int>(what.size())) break;
            over = sink(t, nullptr, static_cast<int>(long_for * BLOCK)) != SC_OK;
        }
    }

    void send(const std::vector<float> &out) {
        if (paused || over) return;
        const int entries = static_cast<int>(what.size());
        for (int t = 0; t < sink_tracks; ++t) {
            const int from = entries == 1 ? 0 : t;  // one mix for every track of the writer, or one each
            if (from >= entries) break;
            if (sink(t, out.data() + static_cast<size_t>(from) * BLOCK * 2, BLOCK) != SC_OK) {
                over = true;  // the writer is finishing or failed: nothing more goes to it
                return;
            }
        }
    }
};

}  // namespace

struct sc_mixer {
    std::mutex lock;
    // Pushed sound waits here, under its own lock, until the next block takes it in: a capture thread never waits
    // for a mix, a level reading or a tap. On a 2-core PC at 100% the mixer fell behind and mixed block after block
    // under `lock`; both fifine captures, stuck in push, read their Windows buffers too late and delivered half
    // their sound for ten minutes ("lost by Windows", Mikedog151 build 39, 2026-12-03).
    std::mutex inbox_lock;
    std::map<int, std::vector<float>> inbox;  // source id -> samples pushed since the last block, interleaved
    std::set<int> known;                      // the sources that can be pushed to (under inbox_lock)
    std::condition_variable ticked;  // a block was mixed (sc_mixer_wait)
    std::condition_variable wake;    // the thread: stop
    std::map<int, Source> sources;
    std::map<int, Tap> taps;
    int next_source = 1, next_tap = 1;
    sc_mixer_ducking ducking{};
    int push_source = 0, push_mode = SC_PUSH_OFF;  // push to talk: the sound it holds, and how
    int push_release_blocks = 0;                   // blocks a let-go waits before it counts
    bool push_down = false;                        // the key is held
    int push_hold = 0;                             // blocks left before a let-go counts
    float duck_gain = 1.0f, hold_left = 0.0f;
    float master_peak = FLOOR_DB, master_rms = FLOOR_DB;
    bool master_measured = false;
    int64_t tick = 0;  // blocks mixed so far
    bool stop = false;
    bool faulted = false;
    std::string last_problem;
    std::chrono::steady_clock::time_point said_at{};
    std::thread thread;
    std::vector<float> scratch = std::vector<float>(BLOCK * 2);
    bool rest_said = false;  // the log said filters rest (once)

    void problem(const std::string &what) {  // logged once, again only if it changes or a minute passed
        const auto now = std::chrono::steady_clock::now();
        if (what != last_problem || now - said_at > std::chrono::seconds(60)) {
            last_problem = what;
            said_at = now;
            sc::log_line(SC_LOG_ERROR, "sound mixer: " + what);
        }
    }

    // A pushed sound that plays on: drop what has stayed well ahead for two seconds (the cushion and a block more
    // stay), and give back some of the cushion after a calm minute.
    // The next block out of BLOCK + EASE_STEP queued frames (windowed sinc, both ends on a frame of the queue, so the
    // blocks around it join on). False: not needed, or too little waits.
    static bool ease_ahead(Source &s, float *b) {
        constexpr int half = EASE_TAPS / 2;
        const size_t take = BLOCK + EASE_STEP;
        if (s.ease_off < EASE_STEP || s.queued.size() < (take + half) * 2) return false;
        std::vector<float> in(s.before.begin(), s.before.end());
        in.insert(in.end(), s.queued.begin(), s.queued.begin() + static_cast<std::ptrdiff_t>((take + half) * 2));
        const double pi = 3.14159265358979323846;
        for (int i = 0; i < BLOCK; ++i) {
            const double at = static_cast<double>(i) * static_cast<double>(take) / BLOCK;
            const int whole = static_cast<int>(at);
            const double part = at - whole;
            double left = 0, right = 0, sum = 0;
            for (int k = 1 - half; k <= half; ++k) {
                const double x = k - part;
                const double w = std::abs(x) < 1e-9 ? 1.0
                                                    : std::sin(pi * x) / (pi * x) * (0.5 + 0.5 * std::cos(pi * x / half));
                const size_t f = static_cast<size_t>(half + whole + k) * 2;
                left += w * in[f];
                right += w * in[f + 1];
                sum += w;
            }
            b[2 * i] = static_cast<float>(left / sum);
            b[2 * i + 1] = static_cast<float>(right / sum);
        }
        s.queued.erase(s.queued.begin(), s.queued.begin() + static_cast<std::ptrdiff_t>((take - BLOCK) * 2));
        s.ease_off -= EASE_STEP;
        return true;
    }

    static void keep_even(Source &s) {
        s.lowest = std::min(s.lowest, s.queued.size() / 2);
        if (++s.window < CUSHION_WINDOW) return;
        const size_t keep = s.cushion + LEAD;
        if (s.lowest != SIZE_MAX && s.lowest > keep + LEAD / 2) {
            const size_t extra = s.lowest - keep;
            if (extra <= EASE_MOST && !cut_extra()) {
                s.ease_off = extra;
            } else {
                s.queued.erase(s.queued.begin(), s.queued.begin() + static_cast<std::ptrdiff_t>(extra * 2));
                s.ease_off = 0;
            }
        } else if (s.lowest <= keep) {
            s.ease_off = 0;
        }
        s.window = 0;
        s.lowest = SIZE_MAX;
        if (++s.calm >= CALM_WINDOWS) {
            s.calm = 0;
            s.cushion = std::max(s.floor_cushion, s.cushion - std::min(s.cushion, CUSHION_STEP / 2));
        }
    }

    // A pushed sound that runs dry eases down from its last frame over DECLICK frames, and eases up when it comes
    // back, instead of jumping to silence and back: a phone turned while a game played popped each time (Mac
    // build 32, row 188), and a capture card's gaps clicked the same way.
    static void declick(Source &s, float *b, int filled) {
        if (filled > 0 && s.eased) {
            const int k = std::min(DECLICK, filled);
            for (int i = 0; i < k; ++i) {
                const float g = static_cast<float>(i) / DECLICK;
                b[2 * i] *= g;
                b[2 * i + 1] *= g;
            }
        }
        if (filled > 0) {
            s.last[0] = b[2 * (filled - 1)];
            s.last[1] = b[2 * (filled - 1) + 1];
            s.eased = false;
        }
        if (filled < BLOCK) {
            const int k = std::min(DECLICK, BLOCK - filled);
            for (int i = 0; i < k; ++i) {
                const float g = 1.0f - static_cast<float>(i) / DECLICK;
                b[2 * (filled + i)] = s.last[0] * g;
                b[2 * (filled + i) + 1] = s.last[1] * g;
            }
            s.last[0] = s.last[1] = 0.0f;
            s.eased = true;
        }
    }

    // One sound's next block into s.block: pushed samples or the player's, then mono, balance and delay. unheard:
    // nothing of this block reaches any mix, tap after its volume or level (filter_rest_on).
    void read(Source &s, bool unheard) {
        float *b = s.block.data();
        std::fill(s.block.begin(), s.block.end(), 0.0f);
        if (s.media) {
            if (sc_media_read_audio(s.media, b, BLOCK, s.media_asleep) != SC_OK) {
                problem("a sound file's player failed; it is silent this block");
                std::fill(s.block.begin(), s.block.end(), 0.0f);
            }
        } else {
            if (!s.primed && s.queued.size() >= (LEAD + s.cushion) * 2) s.primed = true;
            if (s.primed) {
                const size_t have = std::min(s.queued.size(), static_cast<size_t>(BLOCK * 2));
                if (!ease_ahead(s, b))  // (it takes the few frames too many out; the block itself goes below)
                    std::copy(s.queued.begin(), s.queued.begin() + static_cast<std::ptrdiff_t>(have), b);
                if (have >= s.before.size())
                    std::copy_n(s.queued.begin() + static_cast<std::ptrdiff_t>(have - s.before.size()), s.before.size(),
                                s.before.begin());
                s.queued.erase(s.queued.begin(), s.queued.begin() + static_cast<std::ptrdiff_t>(have));
                declick(s, b, static_cast<int>(have / 2));
                if (have < static_cast<size_t>(BLOCK * 2)) {  // ran dry: waits for a block (and its cushion) again
                    s.primed = false;
                    ++s.underruns;
                    s.cushion = std::max(s.floor_cushion, std::min(MAX_CUSHION, s.cushion + CUSHION_STEP));
                    s.calm = 0;
                } else {
                    keep_even(s);
                }
            }
        }
        if (s.peeked) std::copy(s.block.begin(), s.block.end(), s.raw.begin());
        const bool zero = std::all_of(s.block.begin(), s.block.end(), [](float v) { return v == 0.0f; });
        s.zero_blocks = zero ? std::min(s.zero_blocks + 1, 1 << 20) : 0;
        const bool rest = !s.filters.empty() && filter_rest_on() && (unheard || s.zero_blocks > SILENT_REST_BLOCKS);
        if (rest && !rest_said) {
            rest_said = true;
            sc::log_line(SC_LOG_INFO, "sound: a sound's filters rest while nobody can hear it or it is silent "
                                      "(SPRIGCAST_NO_FILTER_REST=1 runs them always)");
        }
        const bool ease_in = !rest && s.resting && s.rested_unheard;
        s.resting = rest;
        s.rested_unheard = rest && unheard;
        for (Filter &f : s.filters) {
            if (rest) break;
            double other = 0.0;
            if (f.settings.kind == SC_FILTER_DUCKING) {
                auto found = sources.find(f.settings.follow);
                if (found != sources.end()) other = found->second.level;
            }
            f.process(b, other);
        }
        if (ease_in) {  // heard again: what the filters held from before (a delay line, a chain's few ms) eases in
            for (int i = 0; i < BLOCK; ++i) {
                const float g = static_cast<float>(i) / static_cast<float>(BLOCK - 1);
                b[2 * i] *= g;
                b[2 * i + 1] *= g;
            }
        }
        const sc_mixer_source_settings &o = s.settings;
        if (o.mono) {
            for (int i = 0; i < BLOCK; ++i) b[2 * i] = b[2 * i + 1] = 0.5f * (b[2 * i] + b[2 * i + 1]);
        }
        const float balance = std::clamp(o.balance, -1.0f, 1.0f);
        if (balance != 0.0f) {
            const float l = std::min(1.0f, 1.0f - balance), r = std::min(1.0f, 1.0f + balance);
            for (int i = 0; i < BLOCK; ++i) {
                b[2 * i] *= l;
                b[2 * i + 1] *= r;
            }
        }
        const size_t delay = static_cast<size_t>(std::clamp(o.delay_ms, 0, MAX_DELAY_MS)) * RATE / 1000 * 2;
        if (delay) {
            if (s.held.size() != delay) s.held.assign(delay, 0.0f);  // a new delay starts with silence
            std::vector<float> joined(s.held);
            joined.insert(joined.end(), b, b + BLOCK * 2);
            std::copy(joined.begin(), joined.begin() + BLOCK * 2, b);
            s.held.assign(joined.begin() + BLOCK * 2, joined.end());
        } else if (!s.held.empty()) {
            s.held.clear();
        }
    }

    // Sound per bloom: a fade toward quiet while its blooms are off air, back up when one goes on.
    void fade(Source &s) {
        const float target = s.settings.bloom_out ? 0.0f : 1.0f;
        const float start = s.gate;
        if (start == target) {
            if (target == 0.0f) std::fill(s.block.begin(), s.block.end(), 0.0f);
            return;
        }
        const float step = static_cast<float>(BLOCK / static_cast<double>(RATE) / BLOOM_FADE_S);
        const float end = target > start ? std::min(target, start + step) : std::max(target, start - step);
        s.gate = end;
        for (int i = 0; i < BLOCK; ++i) {
            const float g = start + (end - start) * static_cast<float>(i) / static_cast<float>(BLOCK - 1);
            s.block[2 * i] *= g;
            s.block[2 * i + 1] *= g;
        }
    }

    // Push to talk: whether the held sound is heard now (the key, or a let-go still waiting out its delay).
    float push_target() const {
        const bool held = push_down || push_hold > 0;
        return (push_mode == SC_PUSH_TALK) == held ? 1.0f : 0.0f;
    }

    // ... and its gain on the sound this block, gliding over the block when it changes.
    void push_gate(int id, Source &s) {
        if (id != push_source || push_mode == SC_PUSH_OFF) return;
        const float target = push_target();
        const float start = s.talk;
        s.talk = target;
        if (start == target) {
            if (target == 0.0f) std::fill(s.block.begin(), s.block.end(), 0.0f);
            return;
        }
        for (int i = 0; i < BLOCK; ++i) {
            const float g = start + (target - start) * static_cast<float>(i) / static_cast<float>(BLOCK - 1);
            s.block[2 * i] *= g;
            s.block[2 * i + 1] *= g;
        }
    }

    // Ducking: the gain on every sound that isn't a voice this block, gliding from the last one (start, end).
    std::pair<float, float> duck(float voice_db) {
        const sc_mixer_ducking &d = ducking;
        const float block_s = static_cast<float>(BLOCK) / RATE;
        if (d.enabled && voice_db > d.threshold_db) {
            hold_left = d.hold_ms / 1000.0f;
        } else {
            hold_left = std::max(0.0f, hold_left - block_s);
        }
        const bool talking = d.enabled && hold_left > 0.0f;
        const float target = talking ? std::pow(10.0f, d.amount_db / 20.0f) : 1.0f;
        const float start = duck_gain;
        if (std::fabs(target - start) < 1e-4f) {
            duck_gain = target;
            return {target, target};
        }
        const float tau = std::max((target < start ? d.attack_ms : d.release_ms) / 1000.0f, 1e-3f);
        duck_gain = start + (target - start) * (1.0f - std::exp(-block_s / tau));
        return {start, duck_gain};
    }

    // A pushed sound keeps at most this much queued (the oldest goes), so the delay can't build up. (A sound that
    // asked for a deep cushion keeps that, the block it plays from and room for a burst.)
    static void trim(Source &s) {
        const size_t most = std::max(MAX_QUEUED, s.floor_cushion + LEAD + static_cast<size_t>(BLOCK) * 6);
        if (s.queued.size() > most * 2) {
            s.queued.erase(s.queued.begin(),
                           s.queued.begin() + static_cast<std::ptrdiff_t>(s.queued.size() - most * 2));
        }
    }

    // A quiet sound plays again. Its maker may have come late, with the mixer's own silence queued for those blocks:
    // what is more than the usual lead goes, so the sound isn't late by it.
    static void woken(Source &s) {
        s.quiet = false;
        const size_t keep = (LEAD + s.cushion) * 2;
        size_t more = s.queued.size() > keep ? s.queued.size() - keep : 0;
        size_t silent = 0;
        while (silent < more && s.queued[silent] == 0.0f) ++silent;
        s.queued.erase(s.queued.begin(), s.queued.begin() + static_cast<std::ptrdiff_t>(silent / 2 * 2));
    }

    // What was pushed since the last block, into each sound's queue (under `lock`; inbox_lock only for the swap).
    void take_pushed() {
        std::map<int, std::vector<float>> came;
        {
            std::lock_guard<std::mutex> hold(inbox_lock);
            came.swap(inbox);
        }
        for (auto &[id, samples] : came) {
            auto found = sources.find(id);
            if (found == sources.end() || found->second.media || samples.empty()) continue;
            Source &s = found->second;
            if (s.quiet) woken(s);
            s.queued.insert(s.queued.end(), samples.begin(), samples.end());
            trim(s);
        }
        for (auto &[id, s] : sources) {  // as if its maker had pushed this block's silence
            (void)id;
            if (s.quiet && !s.media) {
                s.queued.insert(s.queued.end(), static_cast<size_t>(BLOCK * 2), 0.0f);
                trim(s);
            }
        }
    }

    // A sound's level (or the stream mix's) since it was last asked, under `lock`. False: no such sound (silence).
    bool level_of(int id, sc_mixer_level &out) {
        out = sc_mixer_level{FLOOR_DB, FLOOR_DB, 0.0f, 0};
        if (id == SC_MIXER_MASTER) {
            out.peak_db = master_peak;
            out.rms_db = master_rms;
            out.level = duck_gain;  // for the master: the ducking gain now
            master_measured = false;
            return true;
        }
        auto found = sources.find(id);
        if (found == sources.end()) return false;
        Source &s = found->second;
        out.peak_db = s.peak_db;
        out.rms_db = s.rms_db;
        out.level = s.level;
        out.underruns = s.underruns;
        s.measured = false;
        return true;
    }

    // One sound's pushed samples into its queue now (under `lock`).
    void take_waiting(int id, Source &s) {
        std::vector<float> samples;
        {
            std::lock_guard<std::mutex> hold(inbox_lock);
            auto found = inbox.find(id);
            if (found == inbox.end()) return;
            samples.swap(found->second);
            inbox.erase(found);
        }
        if (s.media) return;
        s.queued.insert(s.queued.end(), samples.begin(), samples.end());
        trim(s);
    }

    void mix_one() {
        take_pushed();
        float voice_db = FLOOR_DB;
        for (auto &[id, s] : sources) {  // kept before its filters only while a tap asks
            s.peeked = false;
            (void)id;
        }
        for (auto &[tap_id, tap] : taps) {
            for (int what : tap.what) {
                if (what < RAW_TAP) continue;
                auto found = sources.find(what - RAW_TAP);
                if (found != sources.end()) found->second.peeked = true;
            }
            (void)tap_id;
        }
        if (!push_down && push_hold > 0) --push_hold;  // a let-go waits out its delay block by block
        for (auto &[id, s] : sources) {
            // Nobody hears this block of it: muted, faded out with its blooms off air, or push to talk closed (each
            // silences the block after the filters, so they'd change nothing).
            const bool unheard = s.settings.gain <= 0.0f || (s.settings.bloom_out && s.gate == 0.0f) ||
                                 (id == push_source && push_mode != SC_PUSH_OFF && push_target() == 0.0f &&
                                  s.talk == 0.0f);
            read(s, unheard);
            fade(s);
            push_gate(id, s);
            const float gain = std::max(0.0f, s.settings.gain);
            float peak = FLOOR_DB, rms = FLOOR_DB;
            if (gain > 0.0f) measure(s.block.data(), gain, peak, rms);
            if (s.settings.voice == 1 && gain > 0.0f) voice_db = std::max(voice_db, rms);
            s.level = peak > FLOOR_DB ? std::pow(10.0f, peak / 20.0f) : 0.0f;  // after volume, before ducking
            (void)id;
        }
        const auto [d0, d1] = duck(voice_db);
        const bool ducked = !(d0 == 1.0f && d1 == 1.0f);
        std::vector<Block> tracks(SC_MIXER_TRACKS, Block(BLOCK * 2, 0.0f));
        Block monitor(BLOCK * 2, 0.0f);
        for (auto &[id, s] : sources) {
            if (!s.settings.voice && ducked) {  // 1 a voice, 2 left alone (duck_keep): neither is turned down
                for (int i = 0; i < BLOCK; ++i) {
                    const float g = d0 + (d1 - d0) * static_cast<float>(i) / static_cast<float>(BLOCK - 1);
                    s.block[2 * i] *= g;
                    s.block[2 * i + 1] *= g;
                }
            }
            const float gain = std::max(0.0f, s.settings.gain);
            float peak = FLOOR_DB, rms = FLOOR_DB;
            if (gain > 0.0f) measure(s.block.data(), gain, peak, rms);
            s.peak_db = s.measured ? std::max(s.peak_db, peak) : peak;  // the loudest since the levels were read
            s.rms_db = rms;
            s.measured = true;
            if (gain <= 0.0f) continue;
            for (int t = 0; t < SC_MIXER_TRACKS; ++t) {
                if (!(s.settings.tracks & (1u << t))) continue;
                float *out = tracks[t].data();
                for (int i = 0; i < BLOCK * 2; ++i) out[i] += s.block[i] * gain;
            }
            if (s.settings.monitor) {  // headphone volume (Audio Split): its own dB on top of the stream volume
                const float db = std::clamp(s.settings.monitor_db, -60.0f, 12.0f);
                const float heard = db <= -60.0f ? 0.0f : gain * (db == 0.0f ? 1.0f : std::pow(10.0f, db / 20.0f));
                for (int i = 0; i < BLOCK * 2; ++i) monitor[i] += s.block[i] * heard;
            }
            (void)id;
        }
        for (auto &t : tracks) {
            for (float &v : t) v = std::clamp(v, -1.0f, 1.0f);
        }
        for (float &v : monitor) v = std::clamp(v, -1.0f, 1.0f);
        float peak = FLOOR_DB, rms = FLOOR_DB;
        measure(tracks[SC_TRACK_STREAM].data(), 1.0f, peak, rms);
        master_peak = master_measured ? std::max(master_peak, peak) : peak;
        master_rms = rms;
        master_measured = true;
        for (auto &[tap_id, tap] : taps) {
            std::vector<float> out;
            out.reserve(tap.what.size() * BLOCK * 2);
            for (int what : tap.what) {
                if (what >= 0 && what < SC_MIXER_TRACKS) {
                    out.insert(out.end(), tracks[static_cast<size_t>(what)].begin(),
                               tracks[static_cast<size_t>(what)].end());
                } else if (what == MONITOR) {
                    out.insert(out.end(), monitor.begin(), monitor.end());
                } else if (what >= RAW_TAP) {  // before its filters (the Filters window)
                    auto found = sources.find(what - RAW_TAP);
                    const size_t at = out.size();
                    out.resize(at + BLOCK * 2, 0.0f);
                    if (found != sources.end() && found->second.peeked) {
                        const Block &from = found->second.raw;
                        std::copy(from.begin(), from.end(), out.begin() + static_cast<std::ptrdiff_t>(at));
                    }
                } else {
                    auto found = sources.find(what - SOURCE_TAP);
                    const size_t at = out.size();
                    out.resize(at + BLOCK * 2, 0.0f);
                    if (found != sources.end()) {
                        const float gain = std::max(0.0f, found->second.settings.gain);
                        for (int i = 0; i < BLOCK * 2; ++i) out[at + i] = found->second.block[i] * gain;
                    }
                }
            }
            if (tap.sink && !tap.held) {
                tap.send(out);
                continue;
            }
            if (tap.blocks.size() >= TAP_QUEUE) {  // nobody took them: the oldest goes
                tap.blocks.pop_front();
                ++tap.dropped;
            }
            tap.blocks.emplace_back(tick, std::move(out));
            (void)tap_id;
        }
        ++tick;
    }

    void run() {
        sc::name_thread(L"sprigcore sound mixer");
        sc::sound_thread_priority();
        using clock = std::chrono::steady_clock;
        const auto period = std::chrono::duration_cast<clock::duration>(std::chrono::duration<double>(
            static_cast<double>(BLOCK) / RATE));
        auto next = clock::now() + period;
        std::unique_lock<std::mutex> hold(lock);
        while (!stop) {
            if (wake.wait_until(hold, next, [this] { return stop; })) break;
            sc::mix_behind_s = std::max(0.0, std::chrono::duration<double>(clock::now() - next).count());
            try {
                mix_one();
            } catch (const std::exception &e) {
                problem(std::string("mixing failed: ") + e.what());
            } catch (...) {
                problem("mixing faulted");
            }
            ticked.notify_all();
            if (tick == 20) {
                const int hold_ms = for_tests_ms("SPRIGCAST_MIXER_HOLD_MS");
                if (hold_ms > 0) std::this_thread::sleep_for(std::chrono::milliseconds(hold_ms));
                next -= std::chrono::milliseconds(std::max(0, for_tests_ms("SPRIGCAST_MIXER_LOST_MS")));
            }
            next += period;
            const auto now = clock::now();
            if (now - next > std::chrono::milliseconds(500)) {
                // Held back more than half a second (the PC slept, or was too busy to run this thread). Pictures are
                // numbered by the clock, so skipping those blocks moved all the sound after them earlier than its
                // picture for the rest of the stream (Mikedog151's VOD, build 19, E2-7110 at 100% CPU: "the sound is
                // ahead of the video ... most noticeable at the end"). That time goes to outputs as silence instead.
                const double missed_s = std::chrono::duration<double>(now - next).count();
                const int64_t blocks = static_cast<int64_t>(missed_s * RATE / BLOCK);
                const int64_t filled = std::min<int64_t>(blocks, static_cast<int64_t>(MAX_FILL_S * RATE / BLOCK));
                fill_silence(filled);
                silence_said(static_cast<double>(filled) * BLOCK / RATE, filled);
                next += period * filled;
                if (clock::now() - next > std::chrono::milliseconds(500)) next = clock::now() + period;
            }
        }
    }

    // Blocks of silence into every tap, numbered on (tick), as if they had been mixed: outputs keep their sound as
    // long as their pictures. Taps for Python are capped as ever (TAP_QUEUE).
    // A minute at most, before: a computer that stood still for 108 s while recording had its sound 48 s ahead of the
    // picture from then on (Lichen, 0.7 test build 13).
    static constexpr double MAX_FILL_S = 12 * 3600.0;  // (a night's sleep; in samples it still fits an int)
    void fill_silence(int64_t blocks) {
        if (blocks <= 0) return;
        for (auto &[tap_id, tap] : taps) {
            (void)tap_id;
            const std::vector<float> out(tap.what.size() * BLOCK * 2, 0.0f);
            if (tap.sink && !tap.held) {
                tap.silence(blocks);
                continue;
            }
            const int64_t from = std::max<int64_t>(0, blocks - static_cast<int64_t>(TAP_QUEUE));
            tap.dropped += static_cast<uint64_t>(from);  // (more than it keeps)
            for (int64_t k = from; k < blocks; ++k) {
                if (tap.blocks.size() >= TAP_QUEUE) {
                    tap.blocks.pop_front();
                    ++tap.dropped;
                }
                tap.blocks.emplace_back(tick + k, out);
            }
        }
        tick += blocks;
    }

    double silence_total_s = 0;
    std::chrono::steady_clock::time_point silence_said_at{};
    void silence_said(double missed_s, int64_t filled) {
        silence_total_s += static_cast<double>(filled) * BLOCK / RATE;
        const auto now = std::chrono::steady_clock::now();
        if (silence_said_at != std::chrono::steady_clock::time_point{} && now - silence_said_at < std::chrono::seconds(60))
            return;
        silence_said_at = now;
        char text[300];
        std::snprintf(text, sizeof text,
                      "sound mixer: this %s held the mixer back %.0f ms; that time went out as silence so the sound "
                      "stays with the picture (%.1f s of silence so far)",
                      sc::machine_word(), missed_s * 1000.0, silence_total_s);
        sc::log_line(SC_LOG_INFO, text);
    }
};

extern "C" {

SC_API int sc_mixer_create(int clocked, sc_mixer **out) {
    return sc::guarded("sc_mixer_create", [&]() -> int {
        if (!out) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_create: nowhere to put it");
        *out = nullptr;
        auto m = std::make_unique<sc_mixer>();
        m->ducking = sc_mixer_ducking{0, -14.0f, -38.0f, 250.0f, 900.0f, 400.0f};
        if (clocked) m->thread = std::thread([p = m.get()] { p->run(); });
        *out = m.release();
        return SC_OK;
    });
}

SC_API void sc_mixer_destroy(sc_mixer *mixer) {
    if (!mixer) return;
    sc::guarded("sc_mixer_destroy", [&]() -> int {
        {
            std::lock_guard<std::mutex> hold(mixer->lock);
            mixer->stop = true;
        }
        mixer->wake.notify_all();
        mixer->ticked.notify_all();
        if (mixer->thread.joinable()) mixer->thread.join();
        delete mixer;
        return SC_OK;
    });
}

SC_API int sc_mixer_source_add(sc_mixer *mixer, const sc_mixer_source_settings *settings, int *id) {
    return sc::guarded("sc_mixer_source_add", [&]() -> int {
        if (!mixer || !settings || !id) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_source_add: nothing given");
        std::lock_guard<std::mutex> hold(mixer->lock);
        *id = mixer->next_source++;
        {
            std::lock_guard<std::mutex> open(mixer->inbox_lock);
            mixer->known.insert(*id);
        }
        Source &s = mixer->sources[*id];
        s.settings = *settings;
        s.gate = settings->bloom_out ? 0.0f : 1.0f;  // starts where it belongs, no fade
        return SC_OK;
    });
}

SC_API int sc_mixer_source_set(sc_mixer *mixer, int id, const sc_mixer_source_settings *settings) {
    return sc::guarded("sc_mixer_source_set", [&]() -> int {
        if (!mixer || !settings) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_source_set: nothing given");
        std::lock_guard<std::mutex> hold(mixer->lock);
        auto found = mixer->sources.find(id);
        if (found == mixer->sources.end()) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_source_set: no such sound");
        found->second.settings = *settings;
        return SC_OK;
    });
}

SC_API int sc_mixer_source_remove(sc_mixer *mixer, int id) {
    return sc::guarded("sc_mixer_source_remove", [&]() -> int {
        if (!mixer) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_source_remove: no mixer");
        std::lock_guard<std::mutex> hold(mixer->lock);
        {
            std::lock_guard<std::mutex> open(mixer->inbox_lock);
            mixer->known.erase(id);
            mixer->inbox.erase(id);
        }
        mixer->sources.erase(id);
        return SC_OK;
    });
}

SC_API int sc_mixer_source_push(sc_mixer *mixer, int id, const float *stereo, int frames) {
    return sc::guarded("sc_mixer_source_push", [&]() -> int {
        if (!mixer || (!stereo && frames) || frames < 0)
            return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_source_push: nothing given");
        // Only the inbox's own lock: the next block takes it in and trims it (take_pushed).
        std::lock_guard<std::mutex> hold(mixer->inbox_lock);
        if (!mixer->known.count(id)) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_source_push: no such sound");
        std::vector<float> &waiting = mixer->inbox[id];
        waiting.insert(waiting.end(), stereo, stereo + static_cast<size_t>(frames) * 2);
        if (waiting.size() > INBOX_MOST * 2) {  // the mixer hasn't taken any for a second: the oldest goes
            waiting.erase(waiting.begin(),
                          waiting.begin() + static_cast<std::ptrdiff_t>(waiting.size() - INBOX_MOST * 2));
        }
        return SC_OK;
    });
}

SC_API int sc_mixer_source_cushion(sc_mixer *mixer, int id, int frames) {
    return sc::guarded("sc_mixer_source_cushion", [&]() -> int {
        if (!mixer || frames < 0) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_source_cushion: nothing given");
        std::lock_guard<std::mutex> hold(mixer->lock);
        auto found = mixer->sources.find(id);
        if (found == mixer->sources.end()) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_source_cushion: no such sound");
        Source &s = found->second;
        s.floor_cushion = std::min(MAX_ASKED, static_cast<size_t>(frames));
        s.cushion = std::max(s.cushion, s.floor_cushion);
        return SC_OK;
    });
}

SC_API int sc_mixer_source_quiet(sc_mixer *mixer, int id) {
    return sc::guarded("sc_mixer_source_quiet", [&]() -> int {
        if (!mixer) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_source_quiet: no mixer");
        std::lock_guard<std::mutex> hold(mixer->lock);
        auto found = mixer->sources.find(id);
        if (found == mixer->sources.end()) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_source_quiet: no such sound");
        mixer->take_waiting(id, found->second);  // (what it made before goes first)
        found->second.quiet = true;
        return SC_OK;
    });
}

SC_API int sc_mixer_source_media(sc_mixer *mixer, int id, sc_media *media, int asleep) {
    return sc::guarded("sc_mixer_source_media", [&]() -> int {
        if (!mixer) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_source_media: no mixer");
        std::lock_guard<std::mutex> hold(mixer->lock);  // once this returns, the mixer no longer reads an old player
        auto found = mixer->sources.find(id);
        if (found == mixer->sources.end()) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_source_media: no such sound");
        found->second.media = media;
        found->second.media_asleep = asleep;
        if (media) {
            found->second.queued.clear();
            std::lock_guard<std::mutex> open(mixer->inbox_lock);
            mixer->inbox.erase(id);
        }
        return SC_OK;
    });
}

SC_API int sc_mixer_source_filters(sc_mixer *mixer, int id, const sc_mixer_filter *filters, int count) {
    return sc_mixer_source_filters_text(mixer, id, filters, nullptr, count);
}

SC_API int sc_mixer_source_filters_text(sc_mixer *mixer, int id, const sc_mixer_filter *filters,
                                        const char *const *texts, int count) {
    return sc::guarded("sc_mixer_source_filters", [&]() -> int {
        if (!mixer || count < 0 || (count && !filters) || count > 32)
            return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_source_filters: nothing given");
        std::vector<std::string> wanted(static_cast<size_t>(count));
        for (int i = 0; i < count; ++i) {
            const bool said = texts && texts[i] && *texts[i];
            if (filters[i].kind == SC_FILTER_VOICE && said) wanted[static_cast<size_t>(i)] = texts[i];
            if (filters[i].kind != SC_FILTER_GRAPH) continue;
            if (!said)
                return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_source_filters: an FFmpeg filter chain without its text");
            wanted[static_cast<size_t>(i)] = texts[i];
        }
        // The chains already running with the same text are kept (their sound held back with them); new ones are
        // made here, outside the mixer's lock, so the mix never waits for FFmpeg to set one up.
        std::vector<std::shared_ptr<Graph>> graphs(static_cast<size_t>(count));
        std::vector<std::shared_ptr<Voice>> voices(static_cast<size_t>(count));
        {
            std::lock_guard<std::mutex> hold(mixer->lock);
            auto found = mixer->sources.find(id);
            if (found == mixer->sources.end())
                return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_source_filters: no such sound");
            const std::vector<Filter> &have = found->second.filters;
            for (size_t i = 0; i < graphs.size() && i < have.size(); ++i) {
                if (filters[i].kind != have[i].settings.kind) continue;
                if (have[i].text == wanted[i]) graphs[i] = have[i].graph;
                voices[i] = have[i].voice;
            }
        }
        for (size_t i = 0; i < graphs.size(); ++i) {
            if (filters[i].kind == SC_FILTER_VOICE && !voices[i]) voices[i] = std::make_shared<Voice>();
            if (wanted[i].empty() || graphs[i]) continue;
            auto made = std::make_shared<Graph>();
            std::string why;
            made->build(wanted[i], why);
            if (!why.empty()) return sc::fail(SC_ERR_ARGUMENT, "sound filter: " + why);
            graphs[i] = std::move(made);
        }
        std::lock_guard<std::mutex> hold(mixer->lock);
        auto found = mixer->sources.find(id);
        if (found == mixer->sources.end()) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_source_filters: no such sound");
        std::vector<Filter> &have = found->second.filters;
        bool same = static_cast<int>(have.size()) == count;
        for (int i = 0; same && i < count; ++i) same = have[static_cast<size_t>(i)].settings.kind == filters[i].kind;
        if (!same) {  // other filters: they start fresh
            have.assign(static_cast<size_t>(count), Filter{});
        }
        for (int i = 0; i < count; ++i) {
            Filter &f = have[static_cast<size_t>(i)];
            f.settings = filters[i];  // state kept
            f.text = wanted[static_cast<size_t>(i)];
            f.graph = graphs[static_cast<size_t>(i)];
            f.voice = voices[static_cast<size_t>(i)];
            if (f.voice) {
                const auto within = [&](int k, float low, float high) {
                    const float v = f.settings.p[k];
                    return std::isfinite(v) ? std::clamp(v, low, high) : 0.0f;
                };
                constexpr float MOST = sc::VoiceShift::MOST, SIZE = sc::VoiceShift::MOST_SIZE;
                f.voice->next = {within(0, -MOST, MOST), within(1, -SIZE, SIZE), within(2, 0.0f, 1.0f), f.graph};
            }
        }
        return SC_OK;
    });
}

SC_API int sc_mixer_source_filters_latency(sc_mixer *mixer, int id, int *samples) {
    return sc::guarded("sc_mixer_source_filters_latency", [&]() -> int {
        if (!mixer || !samples) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_source_filters_latency: nothing given");
        std::lock_guard<std::mutex> hold(mixer->lock);
        auto found = mixer->sources.find(id);
        if (found == mixer->sources.end())
            return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_source_filters_latency: no such sound");
        size_t late = 0;
        for (const Filter &f : found->second.filters)
            late += f.voice ? f.voice->late(f.voice->next) : f.graph ? f.graph->held : 0;
        *samples = static_cast<int>(late);
        return SC_OK;
    });
}

SC_API int sc_mixer_ffmpeg_load_filters(const char *avfilter, const char *avutil) {
    return sc::guarded("sc_mixer_ffmpeg_load_filters", [&]() -> int {
        using namespace sc::ffm;
        std::lock_guard<std::mutex> hold(ff_lock);
        if (!ff_ready.load()) return sc::fail(SC_ERR_ARGUMENT, "sound filters: FFmpeg isn't loaded yet");
        if (fg_ready.load()) return SC_OK;
        if (!avfilter || !*avfilter || !avutil || !*avutil)
            return sc::fail(SC_ERR_ARGUMENT, "sound filters: no libavfilter or libavutil path");
        void *library = open_library(avfilter), *util = open_library(avutil);
        if (!library || !util) return sc::fail(SC_ERR_DEVICE, std::string("sound filters: couldn't load ") + avfilter);
        FilterGraphApi api;
#define SC_FG(lib, name)                                                                                           \
    api.name = reinterpret_cast<decltype(api.name)>(find_symbol(lib, #name));                                       \
    if (!api.name) return sc::fail(SC_ERR_DEVICE, "sound filters: FFmpeg has no " #name);
        SC_FG(library, avfilter_version)
        SC_FG(library, avfilter_graph_alloc)
        SC_FG(library, avfilter_graph_free)
        SC_FG(library, avfilter_get_by_name)
        SC_FG(library, avfilter_graph_create_filter)
        SC_FG(library, avfilter_link)
        SC_FG(library, avfilter_graph_config)
        SC_FG(library, av_buffersrc_add_frame_flags)
        SC_FG(library, av_buffersink_get_frame)
        SC_FG(util, av_opt_set_int)
#undef SC_FG
        if (api.avfilter_version() >> 16 != FILTERS_MAJOR)
            return sc::fail(SC_ERR_DEVICE, "sound filters: libavfilter is version " +
                                               std::to_string(api.avfilter_version() >> 16) + ", the engine was "
                                               "built for " + std::to_string(FILTERS_MAJOR));
        fg = api;
        fg_ready.store(true);
        sc::log_line(SC_LOG_INFO, "sound filters: FFmpeg's filters loaded (libavfilter " +
                                      std::to_string(api.avfilter_version() >> 16) + ")");
        return SC_OK;
    });
}

SC_API int sc_mixer_ffmpeg_filters_ready(void) { return sc::ffm::fg_ready.load() ? 1 : 0; }

SC_API int sc_mixer_set_ducking(sc_mixer *mixer, const sc_mixer_ducking *ducking) {
    return sc::guarded("sc_mixer_set_ducking", [&]() -> int {
        if (!mixer || !ducking) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_set_ducking: nothing given");
        std::lock_guard<std::mutex> hold(mixer->lock);
        mixer->ducking = *ducking;
        return SC_OK;
    });
}

SC_API int sc_mixer_push_set(sc_mixer *mixer, int source, int mode, int release_ms) {
    return sc::guarded("sc_mixer_push_set", [&]() -> int {
        if (!mixer) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_push_set: no mixer");
        if (mode < SC_PUSH_OFF || mode > SC_PUSH_MUTE)
            return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_push_set: mode is SC_PUSH_OFF, _TALK or _MUTE");
        std::lock_guard<std::mutex> hold(mixer->lock);
        const bool changed = mixer->push_source != source || mixer->push_mode != mode;
        mixer->push_source = mode == SC_PUSH_OFF ? 0 : source;
        mixer->push_mode = mixer->push_source ? mode : SC_PUSH_OFF;
        const int ms = std::clamp(release_ms, 0, 2000);
        mixer->push_release_blocks = (ms * RATE / 1000 + BLOCK - 1) / BLOCK;
        if (changed) {
            mixer->push_hold = 0;
            for (auto &[id, s] : mixer->sources)  // a newly held sound starts where it belongs, no glide
                s.talk = id == mixer->push_source ? mixer->push_target() : 1.0f;
        }
        return SC_OK;
    });
}

SC_API int sc_mixer_push_key(sc_mixer *mixer, int down) {
    return sc::guarded("sc_mixer_push_key", [&]() -> int {
        if (!mixer) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_push_key: no mixer");
        std::lock_guard<std::mutex> hold(mixer->lock);
        const bool was = mixer->push_down;
        mixer->push_down = down != 0;
        if (was && !mixer->push_down) mixer->push_hold = mixer->push_release_blocks;
        if (mixer->push_down) mixer->push_hold = 0;
        return SC_OK;
    });
}

SC_API int sc_mixer_tap_add(sc_mixer *mixer, const int *what, int count, int *id) {
    return sc::guarded("sc_mixer_tap_add", [&]() -> int {
        if (!mixer || !what || count < 1 || count > 16 || !id)
            return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_tap_add: 1 to 16 entries");
        for (int i = 0; i < count; ++i) {
            const int w = what[i];
            if (!((w >= 0 && w < SC_MIXER_TRACKS) || w == MONITOR || w >= SOURCE_TAP))
                return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_tap_add: no such track");
        }
        std::lock_guard<std::mutex> hold(mixer->lock);
        *id = mixer->next_tap++;
        mixer->taps[*id].what.assign(what, what + count);
        return SC_OK;
    });
}

SC_API int sc_mixer_tap_remove(sc_mixer *mixer, int id) {
    return sc::guarded("sc_mixer_tap_remove", [&]() -> int {
        if (!mixer) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_tap_remove: no mixer");
        std::lock_guard<std::mutex> hold(mixer->lock);
        mixer->taps.erase(id);
        return SC_OK;
    });
}

SC_API int sc_mixer_tap_take(sc_mixer *mixer, int id, float *out, int capacity, int64_t *index, uint64_t *dropped) {
    return sc::guarded("sc_mixer_tap_take", [&]() -> int {
        if (!mixer || !out) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_tap_take: nothing given");
        std::lock_guard<std::mutex> hold(mixer->lock);
        auto found = mixer->taps.find(id);
        if (found == mixer->taps.end()) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_tap_take: no such tap");
        Tap &tap = found->second;
        if (dropped) *dropped = tap.dropped;
        if (tap.blocks.empty() || tap.sink) return 0;  // into a writer: what waits is the writer's
        auto &front = tap.blocks.front();
        if (capacity < static_cast<int>(front.second.size()))
            return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_tap_take: too little room");
        std::memcpy(out, front.second.data(), front.second.size() * sizeof(float));
        if (index) *index = front.first;
        tap.blocks.pop_front();
        return 1;
    });
}

SC_API int sc_mixer_tap_writer(sc_mixer *mixer, int id, sc_writer *writer) {
    return sc::guarded("sc_mixer_tap_writer", [&]() -> int {
        if (!mixer) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_tap_writer: no mixer");
        int tracks = 0;
        sc::WriterSound sink = writer ? sc::writer_sound(writer, &tracks) : sc::WriterSound();
        std::lock_guard<std::mutex> hold(mixer->lock);
        auto found = mixer->taps.find(id);
        if (found == mixer->taps.end()) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_tap_writer: no such tap");
        Tap &tap = found->second;
        tap.sink = std::move(sink);
        tap.sink_tracks = tracks;
        tap.held = writer != nullptr;
        tap.paused = tap.over = false;
        return SC_OK;
    });
}

SC_API int sc_mixer_tap_go(sc_mixer *mixer, int id) {
    return sc::guarded("sc_mixer_tap_go", [&]() -> int {
        if (!mixer) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_tap_go: no mixer");
        std::lock_guard<std::mutex> hold(mixer->lock);
        auto found = mixer->taps.find(id);
        if (found == mixer->taps.end() || !found->second.sink)
            return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_tap_go: no such tap into a writer");
        Tap &tap = found->second;
        for (auto &block : tap.blocks) tap.send(block.second);
        tap.blocks.clear();
        tap.held = false;
        return SC_OK;
    });
}

SC_API int sc_mixer_tap_pause(sc_mixer *mixer, int id, int paused) {
    return sc::guarded("sc_mixer_tap_pause", [&]() -> int {
        if (!mixer) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_tap_pause: no mixer");
        std::lock_guard<std::mutex> hold(mixer->lock);
        auto found = mixer->taps.find(id);
        // (A tap already taken away has nothing left to leave out: an output stopping after its tap went, as
        // clips switched off do, is no mistake. It logged "no such tap" on the PC, 2026-11-21.)
        if (found != mixer->taps.end()) found->second.paused = paused != 0;
        return SC_OK;
    });
}

SC_API int sc_mixer_tick(sc_mixer *mixer, int count) {
    return sc::guarded("sc_mixer_tick", [&]() -> int {
        if (!mixer || count < 0) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_tick: nothing given");
        std::lock_guard<std::mutex> hold(mixer->lock);
        if (mixer->thread.joinable()) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_tick: this mixer keeps its own time");
        for (int i = 0; i < count; ++i) mixer->mix_one();
        mixer->ticked.notify_all();
        return SC_OK;
    });
}

SC_API int sc_mixer_wait(sc_mixer *mixer, int64_t after, int timeout_ms, int64_t *now) {
    return sc::guarded("sc_mixer_wait", [&]() -> int {
        if (!mixer || timeout_ms < 0) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_wait: nothing given");
        std::unique_lock<std::mutex> hold(mixer->lock);
        mixer->ticked.wait_for(hold, std::chrono::milliseconds(timeout_ms),
                               [&] { return mixer->tick > after || mixer->stop; });
        if (now) *now = mixer->tick;
        return mixer->tick > after ? 1 : 0;
    });
}

SC_API int sc_mixer_levels(sc_mixer *mixer, int id, sc_mixer_level *out) {
    return sc::guarded("sc_mixer_levels", [&]() -> int {
        if (!mixer || !out) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_levels: nothing given");
        std::lock_guard<std::mutex> hold(mixer->lock);
        if (!mixer->level_of(id, *out)) return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_levels: no such sound");
        return SC_OK;
    });
}

SC_API int sc_mixer_levels_of(sc_mixer *mixer, const int *ids, int count, sc_mixer_level *out) {
    return sc::guarded("sc_mixer_levels_of", [&]() -> int {
        if (!mixer || count < 0 || (count > 0 && (!ids || !out))) {
            return sc::fail(SC_ERR_ARGUMENT, "sc_mixer_levels_of: nothing given");
        }
        std::lock_guard<std::mutex> hold(mixer->lock);
        for (int i = 0; i < count; ++i) mixer->level_of(ids[i], out[i]);
        return SC_OK;
    });
}

}  // extern "C"
