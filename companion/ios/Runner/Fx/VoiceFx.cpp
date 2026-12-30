// See VoiceFx.h. Each block does what the FFmpeg filter the PC uses for it does with the same numbers
// (companion/tool/voice_fx_check.py compares the two).
#include "VoiceFx.h"

#include "../../../../native/core/src/voice_shift.h"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <map>
#include <memory>
#include <string>
#include <vector>

namespace {

constexpr int RATE = sc::VoiceShift::RATE;
constexpr int BLOCK = 256;       // samples at once; a change glides over one
constexpr double PI = 3.14159265358979323846;
constexpr size_t MAX_BLOCKS = 8;  // as voices.py

// Settings ----------------------------------------------------------------------------------------------------------

struct Setting {
    std::vector<double> usual;
    double low, high;
    bool list;
};
using Specs = std::map<std::string, Setting>;

Setting one(double usual, double low, double high) { return {{usual}, low, high, false}; }
Setting list(double usual, double low, double high) { return {{usual}, low, high, true}; }

// voices.py BLOCKS, less those that need a spectrum (robot, whisper, clean, de_ess).
const std::map<std::string, Specs> &known() {
    static const std::map<std::string, Specs> all = {
        {"low_cut", {{"hz", one(100, 20, 2000)}}},
        {"high_cut", {{"hz", one(4000, 200, 20000)}}},
        {"band", {{"hz", one(1000, 100, 8000)}, {"octaves", one(2, 0.3, 6)}}},
        {"tone", {{"hz", one(1000, 40, 16000)}, {"db", one(0, -12, 12)}, {"q", one(1, 0.3, 4)}}},
        {"echo",
         {{"delays", list(120, 1, 2000)}, {"decays", list(0.4, 0, 0.95)}, {"in_gain", one(0.8, 0, 1)},
          {"out_gain", one(0.6, 0, 1)}}},
        {"chorus",
         {{"delays", list(30, 1, 100)}, {"decays", list(0.4, 0, 1)}, {"speeds", list(0.3, 0.05, 10)},
          {"depths", list(2, 0.1, 10)}, {"in_gain", one(0.6, 0, 1)}, {"out_gain", one(0.9, 0, 1)}}},
        {"flanger",
         {{"delay", one(2, 0, 30)}, {"depth", one(3, 0, 10)}, {"speed", one(0.5, 0.1, 10)},
          {"regen", one(0, -95, 95)}}},
        {"phaser", {{"speed", one(0.5, 0.1, 2)}, {"decay", one(0.5, 0, 0.99)}}},
        {"vibrato", {{"hz", one(5, 0.1, 20)}, {"depth", one(0.3, 0, 1)}}},
        {"tremolo", {{"hz", one(5, 0.1, 40)}, {"depth", one(0.5, 0, 1)}}},
        {"drive", {{"amount", one(2, 0.01, 3)}, {"push", one(1, 0.25, 4)}, {"after", one(1, 0.25, 4)}}},
        {"crunch", {{"bits", one(8, 1, 24)}, {"samples", one(1, 1, 250)}, {"mix", one(0.5, 0, 1)}, {"soft", one(1, 0, 1)}}},
        {"buzz", {{"hz", one(160, 1, 2000)}, {"depth", one(0.45, 0, 1)}}},
        {"shift", {{"hz", one(100, -1000, 1000)}}},
        {"compress",
         {{"threshold", one(0.1, 0.001, 1)}, {"ratio", one(3, 1, 20)}, {"attack", one(10, 0.01, 2000)},
          {"release", one(150, 0.01, 9000)}, {"makeup", one(2, 1, 64)}}},
        {"limit", {{"level", one(0.9, 0.0625, 1)}}},
        {"level", {{"gain", one(1, 0, 4)}}},
    };
    return all;
}

struct Recipe {  // one block's settings
    std::string name, kind = "tanh";
    const Specs *specs = nullptr;
    std::map<std::string, std::vector<double>> given;

    const std::vector<double> &all(const char *key) const {
        const auto it = given.find(key);
        return it != given.end() && !it->second.empty() ? it->second : specs->at(key).usual;
    }
    double at(const char *key) const { return all(key).front(); }
};

// Blocks ------------------------------------------------------------------------------------------------------------

struct Step {
    virtual ~Step() = default;
    virtual void run(float *x, int count) = 0;  // one channel, in place
    virtual void forget() = 0;
};

struct Biquad : Step {
    double b0 = 1, b1 = 0, b2 = 0, a1 = 0, a2 = 0, z1 = 0, z2 = 0;
    enum Kind { LOW_CUT, HIGH_CUT, BAND, TONE };
    Biquad(Kind kind, double hz, double wide, double db = 0) {
        const double w = 2 * PI * std::min(hz, RATE * 0.49) / RATE, s = std::sin(w), c = std::cos(w);
        const double alpha = kind == BAND ? s * std::sinh(std::log(2.0) / 2 * wide * w / s) : s / (2 * wide);
        double a0 = 1 + alpha;
        a1 = -2 * c, a2 = 1 - alpha;
        if (kind == LOW_CUT) {
            b0 = b2 = (1 + c) / 2, b1 = -(1 + c);
        } else if (kind == HIGH_CUT) {
            b0 = b2 = (1 - c) / 2, b1 = 1 - c;
        } else if (kind == BAND) {
            b0 = alpha, b1 = 0, b2 = -alpha;
        } else {
            const double a = std::pow(10.0, db / 40);
            b0 = 1 + alpha * a, b1 = -2 * c, b2 = 1 - alpha * a;
            a0 = 1 + alpha / a, a2 = 1 - alpha / a;
        }
        b0 /= a0, b1 /= a0, b2 /= a0, a1 /= a0, a2 /= a0;
    }
    void run(float *x, int count) override {
        for (int i = 0; i < count; ++i) {
            const double in = x[i], out = b0 * in + z1;
            z1 = b1 * in - a1 * out + z2;
            z2 = b2 * in - a2 * out;
            x[i] = static_cast<float>(out);
        }
        if (std::fabs(z1) < 1e-20) z1 = 0;  // no denormals in a silence
        if (std::fabs(z2) < 1e-20) z2 = 0;
    }
    void forget() override { z1 = z2 = 0; }
};

// The last sounds, read back by how long ago (0: the newest).
struct Line {
    std::vector<float> past;
    size_t at = 0;
    explicit Line(size_t longest) : past(longest + 3, 0.0f) {}
    void add(float v) {
        at = at + 1 == past.size() ? 0 : at + 1;
        past[at] = v;
    }
    float back(size_t ago) const { return past[at >= ago ? at - ago : at + past.size() - ago]; }
    float back(double ago) const {
        const auto whole = static_cast<size_t>(ago);
        const auto part = static_cast<float>(ago - static_cast<double>(whole));
        return back(whole) * (1 - part) + back(whole + 1) * part;
    }
    void forget() { std::fill(past.begin(), past.end(), 0.0f); }
};

struct Wave {  // 0..1 and round again
    double at, step;
    Wave(double hz, double from = 0) : at(from), step(hz / RATE) {}
    double next() {
        const double now = at;
        at += step;
        if (at >= 1 || at < 0) at -= std::floor(at);
        return now;
    }
};
double swing(double turn) { return 0.5 + 0.5 * std::sin(2 * PI * turn); }  // 0..1

size_t samples_in(double ms) { return static_cast<size_t>(ms * RATE / 1000); }

struct Echo : Step {
    std::vector<std::pair<size_t, float>> taps;
    float in_gain, out_gain;
    Line line;
    static size_t longest(const Recipe &r) {
        return samples_in(*std::max_element(r.all("delays").begin(), r.all("delays").end()));
    }
    explicit Echo(const Recipe &r)
        : in_gain(static_cast<float>(r.at("in_gain"))), out_gain(static_cast<float>(r.at("out_gain"))),
          line(longest(r)) {
        const auto &d = r.all("delays"), &k = r.all("decays");
        for (size_t i = 0; i < std::min(d.size(), k.size()); ++i)
            taps.emplace_back(samples_in(d[i]), static_cast<float>(k[i]));
    }
    void run(float *x, int count) override {
        for (int i = 0; i < count; ++i) {
            line.add(x[i]);
            float out = x[i] * in_gain;
            for (const auto &[ago, loud] : taps) out += line.back(ago) * loud;
            x[i] = out * out_gain;
        }
    }
    void forget() override { line.forget(); }
};

struct Chorus : Step {
    struct Other {
        double most;
        float loud;
        Wave wave;
    };
    std::vector<Other> others;
    float in_gain, out_gain;
    Line line;
    explicit Chorus(const Recipe &r)
        : in_gain(static_cast<float>(r.at("in_gain"))), out_gain(static_cast<float>(r.at("out_gain"))),
          line(samples_in(120)) {
        const auto &d = r.all("delays"), &k = r.all("decays"), &s = r.all("speeds"), &p = r.all("depths");
        for (size_t i = 0; i < std::min({d.size(), k.size(), s.size(), p.size()}); ++i)
            others.push_back({p[i] * RATE / 1000, static_cast<float>(k[i]), Wave(s[i])});
    }
    void run(float *x, int count) override {
        for (int i = 0; i < count; ++i) {
            line.add(x[i]);
            float out = x[i] * in_gain;
            for (auto &o : others) out += line.back(static_cast<size_t>(o.most * swing(o.wave.next()) + 0.5)) * o.loud;
            x[i] = out * out_gain;
        }
    }
    void forget() override { line.forget(); }
};

struct Flanger : Step {
    double least, more;
    float again, in_gain, moved_gain, last = 0;
    Wave wave;
    Line line;
    explicit Flanger(const Recipe &r)
        : least(r.at("delay") * RATE / 1000), more(r.at("depth") * RATE / 1000),
          again(static_cast<float>(r.at("regen") / 100)), wave(r.at("speed"), 0.75), line(samples_in(41)) {
        constexpr float WIDTH = 0.71f;
        in_gain = 1 / (1 + WIDTH);
        moved_gain = WIDTH / (1 + WIDTH) * (1 - std::fabs(again));
    }
    void run(float *x, int count) override {
        for (int i = 0; i < count; ++i) {
            line.add(x[i] + last * again);
            last = line.back(least + more * swing(wave.next()));
            x[i] = x[i] * in_gain + last * moved_gain;
        }
        if (std::fabs(last) < 1e-20f) last = 0;
    }
    void forget() override { line.forget(), last = 0; }
};

struct Phaser : Step {
    static constexpr int LONG = 3 * RATE / 1000;
    float decay;
    Wave wave;
    Line line{LONG};
    explicit Phaser(const Recipe &r) : decay(static_cast<float>(r.at("decay"))), wave(r.at("speed")) {}
    void run(float *x, int count) override {
        for (int i = 0; i < count; ++i) {
            const double turn = wave.next();
            const double up = turn < 0.5 ? turn * 2 : 2 - turn * 2;  // a triangle, 0..1
            const auto ago = static_cast<size_t>(up * (LONG - 1) + 0.5);  // (from the sound before this one)
            const float v = x[i] * 0.4f + line.back(ago) * decay;
            line.add(std::fabs(v) < 1e-20f ? 0.0f : v);
            x[i] = v * 0.74f;
        }
    }
    void forget() override { line.forget(); }
};

struct Vibrato : Step {
    static constexpr int LONG = RATE * 5 / 1000;
    double depth;
    Wave wave;
    Line line{LONG};
    explicit Vibrato(const Recipe &r) : depth(r.at("depth")), wave(r.at("hz"), 0.75) {}
    void run(float *x, int count) override {
        for (int i = 0; i < count; ++i) {
            line.add(x[i]);
            x[i] = line.back(LONG - depth * (LONG - 1) * swing(wave.next()));
        }
    }
    void forget() override { line.forget(); }
};

struct Tremolo : Step {
    float depth;
    Wave wave;
    explicit Tremolo(const Recipe &r) : depth(static_cast<float>(r.at("depth"))), wave(r.at("hz"), 0.25) {}
    void run(float *x, int count) override {
        for (int i = 0; i < count; ++i) x[i] *= 1 - depth + depth * static_cast<float>(swing(wave.next()));
    }
    void forget() override {}
};

struct Drive : Step {
    char kind;
    float amount, push, after;
    explicit Drive(const Recipe &r)
        : kind(r.kind[0]), amount(static_cast<float>(r.at("amount"))), push(static_cast<float>(r.at("push"))),
          after(static_cast<float>(r.at("after"))) {}
    void run(float *x, int count) override {
        for (int i = 0; i < count; ++i) {
            const float v = x[i] * push;
            x[i] = after * (kind == 'h'   ? std::clamp(v, -1.0f, 1.0f)
                            : kind == 'a' ? static_cast<float>(2 / PI) * std::atan(v * amount)
                                          : std::tanh(v * amount));
        }
    }
    void forget() override {}
};

struct Crunch : Step {
    double coeff, root, mix;
    int every, left;
    bool soft;
    float held = 0;
    explicit Crunch(const Recipe &r)
        : coeff(std::exp2(std::round(r.at("bits"))) - 1), root(std::sqrt(coeff / 2)), mix(r.at("mix")),
          every(static_cast<int>(std::lround(r.at("samples")))), left(every), soft(r.at("soft") > 0.5) {}
    // The step below or above, with a soft edge between two (FFmpeg's aa 0.5).
    static double between(double y, double k, double (*size)(double, double), double by) {
        constexpr double FLAT = 0.25;
        const double off = y - k;
        if (std::fabs(off) <= FLAT) return size(k, by);
        const double f = 0.5 * (std::sin(PI * (std::fabs(off) - FLAT) / 0.5 - PI / 2) + 1) * 0.5;
        const double here = size(k, by), there = size(off > 0 ? k + 1 : k - 1, by);
        return here + (there - here) * f;
    }
    void run(float *x, int count) override {
        for (int i = 0; i < count; ++i) {
            if (--left <= 0) held = x[i], left = every;
            const double in = x[i] + (held - x[i]) * mix;
            double k = 0;
            if (soft) {
                if (in != 0) {
                    const double y = root * std::log(std::fabs(in)) + root * root;
                    k = std::copysign(between(y, std::round(y), [](double n, double by) { return std::exp(n / by - by); }, root), in);
                }
            } else {
                const double y = in * coeff;
                k = between(y, std::round(y), [](double n, double by) { return n / by; }, coeff);
            }
            x[i] = static_cast<float>(k + (in - k) * mix);
        }
    }
    void forget() override { held = 0; }
};

struct Buzz : Step {
    float depth;
    Wave wave;
    explicit Buzz(const Recipe &r) : depth(static_cast<float>(r.at("depth"))), wave(r.at("hz")) {}
    void run(float *x, int count) override {
        for (int i = 0; i < count; ++i)
            x[i] *= 1 - depth + depth * static_cast<float>(std::sin(2 * PI * wave.next()));
    }
    void forget() override {}
};

// Every part of the voice moved by the same hz: two chains of all-pass steps give the voice and a copy a quarter turn
// apart (Niemitalo's numbers), then they're turned round at hz.
struct Shift : Step {
    struct Chain {
        double k[4], x1[4] = {}, x2[4] = {}, y1[4] = {}, y2[4] = {};
        double next(double v) {
            for (int i = 0; i < 4; ++i) {
                const double y = k[i] * k[i] * (v + y2[i]) - x2[i];
                x2[i] = x1[i], x1[i] = v, y2[i] = y1[i], y1[i] = y;
                v = y;
            }
            return v;
        }
        void forget() {
            for (auto *past : {x1, x2, y1, y2}) std::fill_n(past, 4, 0.0);
        }
    };
    Chain a{{0.6923878, 0.9360654322959, 0.9882295226860, 0.9987488452737}};
    Chain b{{0.4021921162426, 0.8561710882420, 0.9722909545651, 0.9952884791278}};
    double late = 0;
    Wave wave;
    explicit Shift(const Recipe &r) : wave(r.at("hz")) {}
    void run(float *x, int count) override {
        for (int i = 0; i < count; ++i) {
            const double in = std::fabs(x[i]) < 1e-15f ? 0 : x[i], turn = 2 * PI * wave.next();
            const double here = late, aside = b.next(in);  // (the first chain's goes one sample later)
            late = a.next(in);
            x[i] = static_cast<float>(here * std::cos(turn) + aside * std::sin(turn));
        }
        for (Chain *c : {&a, &b})  // no denormals in a silence
            for (auto *past : {c->x1, c->x2, c->y1, c->y2})
                for (int i = 0; i < 4; ++i)
                    if (std::fabs(past[i]) < 1e-20) past[i] = 0;
    }
    void forget() override { a.forget(), b.forget(), late = 0; }
};

struct Compress : Step {
    double from, ratio, rise, fall, makeup, knee_from, knee_to, knee_end, power = 0;
    explicit Compress(const Recipe &r)
        : from(std::log(r.at("threshold"))), ratio(r.at("ratio")),
          rise(std::min(1.0, 4000 / (r.at("attack") * RATE))), fall(std::min(1.0, 4000 / (r.at("release") * RATE))),
          makeup(r.at("makeup")) {
        const double half = std::log(2.82843) / 2;
        knee_from = from - half, knee_to = from + half, knee_end = half / ratio + from;
    }
    void run(float *x, int count) override {
        for (int i = 0; i < count; ++i) {
            const double p = static_cast<double>(x[i]) * x[i];
            power += (p - power) * (p > power ? rise : fall);
            double gain = 1;
            if (power > 0 && 0.5 * std::log(power) > knee_from) {
                const double in = 0.5 * std::log(power);
                double out = (in - from) / ratio + from;
                if (in < knee_to) {  // a smooth curve over the knee: slope 1 to slope 1/ratio
                    const double w = knee_to - knee_from, t = (in - knee_from) / w, t2 = t * t, t3 = t2 * t;
                    out = (2 * t3 - 3 * t2 + 1) * knee_from + (t3 - 2 * t2 + t) * w +
                          (3 * t2 - 2 * t3) * knee_end + (t3 - t2) * w / ratio;
                }
                gain = std::exp(out - in);
            }
            x[i] = static_cast<float>(x[i] * gain * makeup);
        }
        if (power < 1e-20) power = 0;
    }
    void forget() override { power = 0; }
};

struct Limit : Step {  // turned back up to full scale after, as FFmpeg's
    float most, gain = 1, back;
    explicit Limit(const Recipe &r)
        : most(static_cast<float>(r.at("level"))), back(static_cast<float>(1 - std::exp(-1.0 / (0.05 * RATE)))) {}
    void run(float *x, int count) override {
        for (int i = 0; i < count; ++i) {
            const float size = std::fabs(x[i]), want = size > most ? most / size : 1;
            gain = want < gain ? want : gain + (want - gain) * back;
            x[i] = x[i] * gain / most;
        }
    }
    void forget() override { gain = 1; }
};

struct Level : Step {
    float gain;
    explicit Level(double g) : gain(static_cast<float>(g)) {}
    void run(float *x, int count) override {
        for (int i = 0; i < count; ++i) x[i] *= gain;
    }
    void forget() override {}
};

std::unique_ptr<Step> make(const Recipe &r) {
    const std::string &n = r.name;
    if (n == "low_cut") return std::make_unique<Biquad>(Biquad::LOW_CUT, r.at("hz"), 0.707);
    if (n == "high_cut") return std::make_unique<Biquad>(Biquad::HIGH_CUT, r.at("hz"), 0.707);
    if (n == "band") return std::make_unique<Biquad>(Biquad::BAND, r.at("hz"), r.at("octaves"));
    if (n == "tone") return std::make_unique<Biquad>(Biquad::TONE, r.at("hz"), r.at("q"), r.at("db"));
    if (n == "echo") return std::make_unique<Echo>(r);
    if (n == "chorus") return std::make_unique<Chorus>(r);
    if (n == "flanger") return std::make_unique<Flanger>(r);
    if (n == "phaser") return std::make_unique<Phaser>(r);
    if (n == "vibrato") return std::make_unique<Vibrato>(r);
    if (n == "tremolo") return std::make_unique<Tremolo>(r);
    if (n == "drive") return std::make_unique<Drive>(r);
    if (n == "crunch") return std::make_unique<Crunch>(r);
    if (n == "buzz") return std::make_unique<Buzz>(r);
    if (n == "shift") return std::make_unique<Shift>(r);
    if (n == "compress") return std::make_unique<Compress>(r);
    if (n == "limit") return std::make_unique<Limit>(r);
    return std::make_unique<Level>(r.at("gain"));
}

struct Voice {
    float pitch = 0, formant = 0, mix = 0;
    bool on = false;
    std::vector<std::unique_ptr<Step>> steps;
    bool shifts() const { return on && (std::fabs(pitch) > 0.01f || std::fabs(formant) > 0.01f); }
};

double within(double v, double low, double high, double usual) {
    return std::isfinite(v) ? std::clamp(v, low, high) : usual;
}

}  // namespace

// The voice ---------------------------------------------------------------------------------------------------------

struct sc_voice {
    // being made
    float pitch = 0, formant = 0, mix = 0, level = 1;
    std::vector<Recipe> recipes;
    bool take = false;  // the last block asked for is one it can run
    // running
    std::unique_ptr<Voice> now = std::make_unique<Voice>(), next;
    sc::VoiceShift shift;
    bool shifting = false;
    static constexpr size_t KEPT = 4096;            // the voice as it came: to mix back in, and to start the shift from
    std::vector<float> past = std::vector<float>(KEPT, 0.0f);

    // One voice's sound from what came (`dry`, newest in `past` already) or its shifted twin.
    void sound(Voice &v, const float *dry, const float *moved, float *out, int count) {
        std::copy_n(v.shifts() ? moved : dry, count, out);
        if (!v.on) return;
        for (auto &s : v.steps) s->run(out, count);
        if (v.mix > 0) {
            const size_t late = v.shifts() ? sc::VoiceShift::LATENCY : 0;
            const float *was = past.data() + (KEPT - late - static_cast<size_t>(count));
            for (int i = 0; i < count; ++i) out[i] = out[i] * (1 - v.mix) + was[i] * v.mix;
        }
        for (int i = 0; i < count; ++i) {  // the loudest moments rounded off under full scale, as the PC's mixer
            constexpr float KNEE = 0.6f, TOP = 0.95f;
            const float size = std::fabs(out[i]);
            if (!(size <= KNEE)) out[i] = std::isfinite(size) ? std::copysign(KNEE + (TOP - KNEE) * std::tanh((size - KNEE) / (TOP - KNEE)), out[i]) : 0.0f;
        }
    }

    void some(float *left, float *right, int count) {
        float dry[BLOCK], moved[BLOCK], made[BLOCK], old[BLOCK], both[BLOCK * 2];
        for (int i = 0; i < count; ++i) {
            dry[i] = 0.5f * (left[i] + right[i]);
            if (!std::isfinite(dry[i])) dry[i] = 0;
        }
        const bool will = next ? next->shifts() : now->shifts();
        if (will && next) shift.set(next->pitch, next->formant);
        if (will && !shifting) {  // it hears the voice's last moments first, so it starts without a gap
            std::vector<float> before(KEPT * 2);
            for (size_t i = 0; i < KEPT; ++i) before[2 * i] = before[2 * i + 1] = past[i];
            shift.start(before);
        }
        std::copy(past.begin() + count, past.end(), past.begin());
        std::copy_n(dry, count, past.end() - count);
        if (will || shifting) {
            for (int i = 0; i < count; ++i) both[2 * i] = both[2 * i + 1] = dry[i];
            shift.process(both, count);
            for (int i = 0; i < count; ++i) moved[i] = both[2 * i];
        }
        shifting = will;
        if (next) {
            sound(*now, dry, moved, old, count);
            sound(*next, dry, moved, made, count);
            for (int i = 0; i < count; ++i) {
                const float g = static_cast<float>(i + 1) / static_cast<float>(count);
                made[i] = old[i] * (1 - g) + made[i] * g;
            }
            now = std::move(next);
        } else {
            sound(*now, dry, moved, made, count);
        }
        std::copy_n(made, count, left);
        std::copy_n(made, count, right);
    }
};

int sc_voice_knows(const char *block) { return block && known().count(block) ? 1 : 0; }

sc_voice *sc_voice_new(void) { return new sc_voice(); }
void sc_voice_free(sc_voice *v) { delete v; }

void sc_voice_begin(sc_voice *v, float pitch, float formant, float mix, float level) {
    constexpr double MOST = sc::VoiceShift::MOST, SIZE = sc::VoiceShift::MOST_SIZE;
    v->pitch = static_cast<float>(within(pitch, -MOST, MOST, 0));
    v->formant = static_cast<float>(within(formant, -SIZE, SIZE, 0));
    v->mix = static_cast<float>(within(mix, 0, 1, 0));
    v->level = static_cast<float>(within(level, 0.25, 4, 1));
    v->recipes.clear();
    v->take = false;
}

int sc_voice_block(sc_voice *v, const char *name) {
    v->take = sc_voice_knows(name) && v->recipes.size() < MAX_BLOCKS;
    if (!v->take) return 0;
    Recipe r;
    r.name = name;
    r.specs = &known().at(name);
    v->recipes.push_back(std::move(r));
    return 1;
}

void sc_voice_number(sc_voice *v, const char *setting, int at, double value) {
    if (!v->take || !setting || at < 0 || at > 3 || !std::isfinite(value)) return;
    Recipe &r = v->recipes.back();
    const auto spec = r.specs->find(setting);
    if (spec == r.specs->end() || (at > 0 && !spec->second.list)) return;
    auto &to = r.given[setting];
    if (at == 0) to.clear();
    to.push_back(std::clamp(value, spec->second.low, spec->second.high));
}

void sc_voice_word(sc_voice *v, const char *setting, const char *value) {
    if (!v->take || !setting || !value || std::strcmp(setting, "kind") != 0) return;
    for (const char *k : {"tanh", "atan", "hard"})
        if (std::strcmp(value, k) == 0) v->recipes.back().kind = k;
}

void sc_voice_use(sc_voice *v) {
    auto made = std::make_unique<Voice>();
    made->pitch = v->pitch, made->formant = v->formant, made->mix = v->mix, made->on = true;
    for (const Recipe &r : v->recipes) made->steps.push_back(make(r));
    if (std::fabs(v->level - 1) > 0.005f) made->steps.push_back(std::make_unique<Level>(v->level));
    v->next = std::move(made);
}

void sc_voice_off(sc_voice *v) {
    if (v->now->on || v->next) v->next = std::make_unique<Voice>();
}

void sc_voice_forget(sc_voice *v) {
    std::fill(v->past.begin(), v->past.end(), 0.0f);
    v->shifting = false;  // the next sound starts the shift afresh, from this silence
    for (auto &s : v->now->steps) s->forget();
}

void sc_voice_run(sc_voice *v, float *left, float *right, int count) {
    for (int from = 0; from < count; from += BLOCK) {
        const int n = std::min(BLOCK, count - from);
        if (!v->now->on && !v->next) {  // the plain voice: untouched (its last moments are kept for the next change)
            const size_t keep = static_cast<size_t>(n);
            std::copy(v->past.begin() + n, v->past.end(), v->past.begin());
            for (size_t i = 0; i < keep; ++i)
                v->past[sc_voice::KEPT - keep + i] = 0.5f * (left[from + static_cast<int>(i)] + right[from + static_cast<int>(i)]);
            continue;
        }
        v->some(left + from, right + from, n);
    }
}
