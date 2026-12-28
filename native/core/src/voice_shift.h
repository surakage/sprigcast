// A voice's pitch and formants moved (SC_FILTER_VOICE, mixer.cpp). Formants are how big the speaker sounds; they stay
// the voice's own when only the pitch moves. Adds LATENCY samples.
//
// A voice is a row of small puffs of sound, one for each time the vocal cords open. The puffs are found (find_period,
// extend_marks), and played again closer together or further apart (the pitch), each one squeezed or stretched (the
// formants). Known as pitch-synchronous overlap-add. A method that looks at the sound's spectrum instead needs two to
// three times the delay for a deep voice: in 32 ms it can't tell a 100 Hz voice's overtones apart. Sounds with no
// pitch (s, f, breath) aren't moved, only their formants are.
#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <deque>
#include <vector>

namespace sc {

class VoiceShift {
public:
    static constexpr int RATE = 48000;
    static constexpr int LATENCY = 1536;       // 32 ms
    static constexpr float MOST = 24.0f;       // semitones the pitch moves, either way
    static constexpr float MOST_SIZE = 12.0f;  // ... and the formants

    VoiceShift() { reset(); }

    void set(float pitch, float formant) {  // semitones
        pitch_ = std::exp2(std::clamp(pitch, -MOST, MOST) / 12.0f);
        size_ = std::exp2(std::clamp(formant, -MOST_SIZE, MOST_SIZE) / 12.0f);
    }

    // The voice's last moments (interleaved): it goes on from there, so turning it on leaves no gap.
    void start(const std::vector<float> &before) {
        reset();
        std::vector<float> part;
        for (size_t at = 0; at + 1 < before.size(); at += static_cast<size_t>(MOST_AT_ONCE) * 2) {
            part.assign(before.begin() + static_cast<std::ptrdiff_t>(at),
                        before.begin() + static_cast<std::ptrdiff_t>(
                                             std::min(before.size(), at + static_cast<size_t>(MOST_AT_ONCE) * 2)));
            process(part.data(), static_cast<int>(part.size() / 2));
        }
    }

    // `count` samples of `block` (interleaved), in place.
    void process(float *block, int count) {
        for (int from = 0; from < count; from += MOST_AT_ONCE)
            some(block + static_cast<std::ptrdiff_t>(from) * 2, std::min(MOST_AT_ONCE, count - from));
    }

private:
    static constexpr int MOST_AT_ONCE = 256;  // the pitch is looked for this often (5 ms)
    static constexpr int KEPT = 8192;         // samples, a power of two
    static constexpr int DOWN = 4;            // the pitch is looked for at 12 kHz
    static constexpr int LONGEST = RATE / 65 / DOWN, SHORTEST = RATE / 800 / DOWN;  // a voice's periods, at 12 kHz
    static constexpr int LOOK = 256;                                                // ... over 21 ms
    static constexpr int NO_PITCH = 240;                                            // puffs of a sound with none: 5 ms

    struct Mark {
        double at;      // the middle of a puff
        double period;  // samples to the next
        bool voiced;
    };

    std::array<std::array<float, KEPT>, 2> in_, out_;
    std::array<float, KEPT> both_;         // the two sides together
    std::array<float, KEPT / DOWN> low_;   // ... at 12 kHz
    std::deque<Mark> marks_;
    int64_t end_ = 0;      // samples taken in
    double next_ = 0;      // where the next puff goes
    double period_ = NO_PITCH;
    bool voiced_ = false;
    float pitch_ = 1.0f, size_ = 1.0f;

    static size_t slot(int64_t at) { return static_cast<size_t>(at) & (KEPT - 1); }
    static size_t low_slot(int64_t at) { return static_cast<size_t>(at) & (KEPT / DOWN - 1); }

    void reset() {
        for (auto &side : in_) side.fill(0.0f);
        for (auto &side : out_) side.fill(0.0f);
        both_.fill(0.0f);
        low_.fill(0.0f);
        end_ = KEPT;  // (so every place looked at is past 0)
        next_ = static_cast<double>(end_ - LATENCY);
        marks_.assign(1, Mark{static_cast<double>(end_ - LATENCY - NO_PITCH), NO_PITCH, false});
        period_ = NO_PITCH;
        voiced_ = false;
    }

    void some(float *block, int count) {
        for (int i = 0; i < count; ++i, ++end_) {
            const size_t s = slot(end_);
            in_[0][s] = block[2 * i];
            in_[1][s] = block[2 * i + 1];
            both_[s] = 0.5f * (block[2 * i] + block[2 * i + 1]);
            if (end_ % DOWN == DOWN - 1) {
                float sum = 0.0f;
                for (int k = 0; k < 2 * DOWN; ++k) sum += both_[slot(end_ - k)];
                low_[low_slot(end_ / DOWN)] = sum / (2 * DOWN);
            }
        }
        find_period();
        extend_marks();
        const int64_t to = end_ - LATENCY, from = to - count;
        while (next_ - half() < static_cast<double>(to)) puff(from);
        for (int i = 0; i < count; ++i) {
            const size_t s = slot(from + i);
            for (size_t c = 0; c < 2; ++c) {
                block[2 * i + static_cast<int>(c)] = out_[c][s];
                out_[c][s] = 0.0f;
            }
        }
    }

    // The newest sound's period: how far back it looks most like itself.
    void find_period() {
        const int64_t newest = end_ / DOWN - 1;
        std::array<float, LOOK + LONGEST + 2> x;  // the oldest first
        constexpr int N = LOOK + LONGEST + 2;
        for (int i = 0; i < N; ++i) x[static_cast<size_t>(i)] = low_[low_slot(newest - (N - 1) + i)];
        const float *now = x.data() + (N - LOOK);
        float own = 0.0f;
        for (int i = 0; i < LOOK; ++i) own += now[i] * now[i];
        if (own < LOOK * 1e-7f) {  // about -70 dB: silence
            voiced_ = false;
            period_ = NO_PITCH;
            return;
        }
        std::array<float, LONGEST + 2> like{};
        float best = 0.0f;
        float other = 0.0f;
        for (int i = 0; i < LOOK; ++i) other += now[i - (SHORTEST - 1)] * now[i - (SHORTEST - 1)];
        for (int lag = SHORTEST - 1; lag <= LONGEST + 1; ++lag) {
            const float *was = now - lag;
            float sum = 0.0f;
            for (int i = 0; i < LOOK; ++i) sum += now[i] * was[i];
            like[static_cast<size_t>(lag)] = sum / std::sqrt(own * std::max(other, 1e-9f));
            other += was[-1 + (lag <= LONGEST ? 0 : 1)] * was[-1 + (lag <= LONGEST ? 0 : 1)] -
                     was[LOOK - 1] * was[LOOK - 1];
        }
        const auto peak = [&](int lag) {
            const float v = like[static_cast<size_t>(lag)];
            return v >= like[static_cast<size_t>(lag - 1)] && v >= like[static_cast<size_t>(lag + 1)];
        };
        // The one before gets a head start: a voice glides, it seldom jumps.
        const auto worth = [&](int lag) {
            const double off = std::fabs(lag * DOWN / period_ - 1.0);
            return like[static_cast<size_t>(lag)] + (voiced_ && off < 0.15 ? 0.08f : 0.0f);
        };
        for (int lag = SHORTEST; lag <= LONGEST; ++lag)
            if (peak(lag)) best = std::max(best, worth(lag));
        int at = 0;
        for (int lag = SHORTEST; lag <= LONGEST && !at; ++lag)  // the shortest that is nearly as good: not two periods
            if (peak(lag) && worth(lag) >= best * 0.88f) at = lag;
        if (!at || like[static_cast<size_t>(at)] < (voiced_ ? 0.45f : 0.6f)) {
            voiced_ = false;
            period_ = NO_PITCH;
            return;
        }
        const float a = like[static_cast<size_t>(at - 1)], b = like[static_cast<size_t>(at)],
                    c = like[static_cast<size_t>(at + 1)];
        const float bend = a - 2.0f * b + c;
        period_ = (at + (bend < -1e-6f ? 0.5f * (a - c) / bend : 0.0f)) * DOWN;
        voiced_ = true;
    }

    // The puffs' middles, a period apart, each put where the sound looks most like the one before.
    void extend_marks() {
        while (true) {
            const Mark last = marks_.back();
            const double want = last.at + period_;
            const int reach = voiced_ && last.voiced ? static_cast<int>(period_ * 0.2) : 0;
            const int side = static_cast<int>(period_ * 0.5);
            if (want + period_ + reach + 3 >= static_cast<double>(end_)) break;
            double at = want;
            if (reach) {
                const auto like = [&](int64_t middle, int step) {
                    float sum = 0.0f, mine = 1e-9f;
                    const auto was = static_cast<int64_t>(last.at);
                    for (int k = -side; k <= side; k += step) {
                        const float v = both_[slot(middle + k)];
                        sum += v * both_[slot(was + k)];
                        mine += v * v;
                    }
                    return sum / std::sqrt(mine);
                };
                const auto middle = static_cast<int64_t>(want);
                int64_t best_at = middle;
                float best = -1e9f;
                for (int d = -reach; d <= reach; d += 4)
                    if (const float v = like(middle + d, 4); v > best) best = v, best_at = middle + d;
                const int64_t coarse = best_at;
                best = -1e9f;
                for (int d = -3; d <= 3; ++d)
                    if (const float v = like(coarse + d, 2); v > best) best = v, best_at = coarse + d;
                at = static_cast<double>(best_at) + (last.at - std::floor(last.at));
            }
            marks_.push_back(Mark{at, voiced_ ? std::max(at - last.at, 1.0) : period_, voiced_});
            if (voiced_ && !last.voiced) marks_.back().period = period_;
        }
        while (marks_.size() > 2 && marks_[1].at < static_cast<double>(end_ - 3 * LATENCY)) marks_.pop_front();
    }

    const Mark &nearest(double at) const {
        const Mark *found = &marks_.front();
        for (const Mark &m : marks_)
            if (std::fabs(m.at - at) < std::fabs(found->at - at)) found = &m;
        return *found;
    }

    double half() const { return nearest(next_).period / size_; }

    // The next puff, added to what goes out.
    void puff(int64_t from) {
        const Mark m = nearest(next_);
        const double wide = m.period / size_, step = m.voiced ? m.period / pitch_ : m.period;
        const float loud = static_cast<float>(std::sqrt(std::min(step / wide, 2.0)));  // as loud as it came
        // What is before `from` has gone out already. A puff found wider than it was when its turn was worked out
        // (a voice starting: 5 ms puffs, then its own period) would begin there part of the way up, a tick: it
        // rises from `from` instead.
        const double rise = std::min(wide, std::max(next_ - static_cast<double>(from), 1.0));
        const auto first = std::max(from, static_cast<int64_t>(std::ceil(next_ - rise)));
        const auto last = static_cast<int64_t>(std::floor(next_ + wide));
        for (int64_t s = first; s <= last; ++s) {
            const double off = static_cast<double>(s) - next_;
            const double part = off < 0.0 ? off / rise : off / wide;
            const float w = loud * (0.5f + 0.5f * static_cast<float>(std::cos(part * 3.14159265358979)));
            const double where = m.at + off * size_;
            const double whole = std::floor(where);
            const auto i = static_cast<int64_t>(whole);
            const float t = static_cast<float>(where - whole);
            const float k0 = t * (-0.5f + t * (1.0f - 0.5f * t)), k1 = 1.0f + t * t * (-2.5f + 1.5f * t),
                        k2 = t * (0.5f + t * (2.0f - 1.5f * t)), k3 = t * t * (-0.5f + 0.5f * t);
            for (size_t c = 0; c < 2; ++c) {
                const auto &x = in_[c];
                out_[c][slot(s)] += w * (k0 * x[slot(i - 1)] + k1 * x[slot(i)] + k2 * x[slot(i + 1)] +
                                         k3 * x[slot(i + 2)]);
            }
        }
        next_ += step;
    }
};

}  // namespace sc
