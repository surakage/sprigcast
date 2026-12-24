// The person finder on the processor (person_finder.h). tools/make_segmenter.py writes the model as layers over one
// buffer of tensors, channels first; here each pixel's channels sit together (net_rows.h), so the weights are turned
// round once as the model is read.
#include "person_finder.h"

#include "base.h"
#include "net_rows.h"
#include "segmenter_model.h"
#include "thread_calm.h"

#include <array>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdio>
#include <ctime>
#include <map>
#include <memory>
#include <mutex>
#include <string>
#include <thread>

namespace sc::person {

namespace {

using namespace sc::net;

enum Kind { CONV = 1, DWCONV = 2, GAP = 3, SCALE = 4, ADD = 5, RESIZE2X = 6, CONVT2X = 7 };
enum { ACT_NONE = 0, ACT_RELU = 1, ACT_HSWISH = 2, ACT_SIGMOID = 3 };

struct Op {
    int32_t kind, src, src2, dst, weights, bias, cin, cout, h, w, oh, ow, k, stride, pad_t, act;
    int32_t pad_l;  // (not in the file: the same as pad_t)
};
constexpr size_t FILE_OP = 16 * 4;

struct Model {
    std::vector<Op> ops;
    std::vector<float> weights, arena;
    int output = 0;
};

std::unique_ptr<Model> read_model(const unsigned char *data, size_t size) {
    if (size < 36 || std::memcmp(data, "SCSEG1\0\0", 8) != 0) return nullptr;
    uint32_t head[7];
    std::memcpy(head, data + 8, sizeof head);
    const size_t n_ops = head[4], n_weights = head[5];
    const int64_t arena = head[3];
    if (head[0] != 1 || head[1] != WIDTH || head[2] != HEIGHT || n_ops > 4096 || arena > (64 << 20) ||
        size != 36 + n_ops * FILE_OP + n_weights * 2)
        return nullptr;
    auto model = std::make_unique<Model>();
    model->output = static_cast<int>(head[6]);
    if (arena < int64_t{WIDTH} * HEIGHT * 3 || model->output < 0 || model->output + WIDTH * HEIGHT > arena) return nullptr;
    const unsigned char *raw = data + 36 + n_ops * FILE_OP;
    auto weight = [&](size_t i) {
        uint16_t h;
        std::memcpy(&h, raw + i * 2, 2);
        return half_to_float(h);
    };
    for (size_t i = 0; i < n_ops; ++i) {
        Op op{};
        std::memcpy(&op, data + 36 + i * FILE_OP, FILE_OP);
        op.pad_l = op.pad_t;
        // Every layer stays inside its buffers: a damaged file can't make it read or write past them.
        const int64_t in = int64_t{op.cin} * op.h * op.w, made = int64_t{op.cout} * op.oh * op.ow;
        if (op.kind < CONV || op.kind > CONVT2X || op.cin < 1 || op.cout < 1 || op.h < 1 || op.w < 1 || op.oh < 1 ||
            op.ow < 1 || op.src < 0 || op.dst < 0 || op.src + in > arena || op.dst + made > arena || op.pad_t < 0)
            return nullptr;
        const size_t cin = size_t(op.cin), cout = size_t(op.cout), k = size_t(op.k);
        if (op.kind == CONV || op.kind == DWCONV || op.kind == CONVT2X) {
            const size_t n = k * k * cout * (op.kind == DWCONV ? 1 : cin);
            if (op.k < 1 || op.k > 15 || op.stride < 1 || op.weights < 0 || op.bias < 0 ||
                size_t(op.weights) + n > n_weights || size_t(op.bias) + cout > n_weights)
                return nullptr;
            if (op.kind == DWCONV && cin != cout) return nullptr;
            if (op.kind == CONVT2X && (op.k != 2 || op.oh != op.h * 2 || op.ow != op.w * 2)) return nullptr;
            const size_t from = size_t(op.weights), bias = size_t(op.bias);
            op.weights = static_cast<int32_t>(model->weights.size());
            model->weights.resize(model->weights.size() + n);
            float *w = model->weights.data() + op.weights;
            for (size_t ky = 0; ky < k; ++ky) {
                for (size_t kx = 0; kx < k; ++kx) {
                    const size_t at = ky * k + kx;
                    if (op.kind == DWCONV) {  // [channel][ky][kx] -> [ky][kx][channel]
                        for (size_t c = 0; c < cout; ++c) w[at * cout + c] = weight(from + c * k * k + at);
                        continue;
                    }
                    for (size_t ci = 0; ci < cin; ++ci) {  // -> [ky][kx][cin][cout]
                        for (size_t co = 0; co < cout; ++co) {
                            const size_t pair = op.kind == CONV ? co * cin + ci : ci * cout + co;
                            w[(at * cin + ci) * cout + co] = weight(from + pair * k * k + at);
                        }
                    }
                }
            }
            op.bias = static_cast<int32_t>(model->weights.size());
            for (size_t co = 0; co < cout; ++co) model->weights.push_back(weight(bias + co));
        } else if (op.kind == SCALE || op.kind == ADD) {
            const int64_t second = op.kind == ADD ? in : op.cin;
            if (cin != cout || made != in || op.src2 < 0 || op.src2 + second > arena) return nullptr;
        } else if (op.kind == GAP) {
            if (cin != cout || op.oh != 1 || op.ow != 1) return nullptr;
        } else if (cin != cout || op.oh != op.h * 2 || op.ow != op.w * 2) {
            return nullptr;
        }
        model->ops.push_back(op);
    }
    model->arena.assign(static_cast<size_t>(arena), 0.0f);
    return model;
}

void activate(float *v, size_t n, int act) {
    size_t i = 0;
    if (act == ACT_RELU) {
        for (; i + 4 <= n; i += 4) V4::most(V4::load(v + i), V4::all(0)).store(v + i);
        for (; i < n; ++i) v[i] = std::max(v[i], 0.0f);
    } else if (act == ACT_HSWISH) {
        const V4 three = V4::all(3), sixth = V4::all(1.0f / 6), zero = V4::all(0), one = V4::all(1);
        for (; i + 4 <= n; i += 4) {
            const V4 x = V4::load(v + i);
            (x * V4::least(V4::most((x + three) * sixth, zero), one)).store(v + i);
        }
        for (; i < n; ++i) v[i] *= std::clamp((v[i] + 3) / 6, 0.0f, 1.0f);
    } else if (act == ACT_SIGMOID) {
        // From a table (steps of 1/64 from -8 to 8, straight lines between): within 0.00001 inside, 0.0004 past it.
        static const std::array<float, 1026> table = [] {
            std::array<float, 1026> t{};
            for (size_t j = 0; j < t.size(); ++j) t[j] = 1.0f / (1.0f + std::exp(8.0f - float(j) / 64.0f));
            return t;
        }();
        for (; i < n; ++i) {
            const float at = std::clamp((v[i] + 8.0f) * 64.0f, 0.0f, 1024.0f);
            const int j = int(at);
            v[i] = table[size_t(j)] + (table[size_t(j) + 1] - table[size_t(j)]) * (at - float(j));
        }
    }
}

// Twice the size, bilinear, half-pixel centers, edges clamped (shader_segmenter.h cs_resize).
void resize2x(const Op &op, const float *in, float *out) {
    const int c = op.cin;
    for (int y = 0; y < op.oh; ++y) {
        const float py = std::clamp((y + 0.5f) * 0.5f - 0.5f, 0.0f, float(op.h - 1));
        const int y0 = int(py), y1 = std::min(y0 + 1, op.h - 1);
        const float fy = py - float(y0);
        for (int x = 0; x < op.ow; ++x, out += c) {
            const float px = std::clamp((x + 0.5f) * 0.5f - 0.5f, 0.0f, float(op.w - 1));
            const int x0 = int(px), x1 = std::min(x0 + 1, op.w - 1);
            const float fx = px - float(x0);
            const float *a = in + (size_t(y0) * op.w + x0) * c, *b = in + (size_t(y0) * op.w + x1) * c;
            const float *d = in + (size_t(y1) * op.w + x0) * c, *e = in + (size_t(y1) * op.w + x1) * c;
            const float wa = (1 - fx) * (1 - fy), wb = fx * (1 - fy), wd = (1 - fx) * fy, we = fx * fy;
            int i = 0;
            for (; i + 4 <= c; i += 4) {
                V4 sum = V4::load(a + i) * V4::all(wa);
                sum.add_mul(V4::load(b + i), V4::all(wb));
                sum.add_mul(V4::load(d + i), V4::all(wd));
                sum.add_mul(V4::load(e + i), V4::all(we));
                sum.store(out + i);
            }
            for (; i < c; ++i) out[i] = a[i] * wa + b[i] * wb + d[i] * wd + e[i] * we;
        }
    }
}

// A 2x2, stride 2 transposed convolution: each of a pixel's four has weights of its own.
void convt2x(const Op &op, const float *in, float *out, const float *w, const float *bias) {
    for (int y = 0; y < op.oh; ++y) {
        for (int x = 0; x < op.ow; ++x, out += op.cout) {
            const float *px = in + (size_t(y / 2) * op.w + x / 2) * op.cin;
            const float *wk = w + size_t((y % 2) * 2 + x % 2) * op.cin * op.cout;
            if (op.cout == 1) {  // the mask itself
                V4 sum = V4::all(0);
                int ci = 0;
                for (; ci + 4 <= op.cin; ci += 4) sum.add_mul(V4::load(px + ci), V4::load(wk + ci));
                float four[4];
                sum.store(four);
                out[0] = bias[0] + (four[0] + four[1]) + (four[2] + four[3]);
                for (; ci < op.cin; ++ci) out[0] += px[ci] * wk[ci];
                continue;
            }
            std::copy(bias, bias + op.cout, out);
            for (int ci = 0; ci < op.cin; ++ci)
                for (int co = 0; co < op.cout; ++co) out[co] += px[ci] * wk[size_t(ci) * op.cout + co];
        }
    }
}

void run(Model &m) {
    float *A = m.arena.data();
    const float *W = m.weights.data();
    for (const Op &op : m.ops) {
        const float *in = A + op.src;
        float *out = A + op.dst;
        const size_t pixels = size_t(op.h) * op.w, c = size_t(op.cin), n = pixels * c;
        switch (op.kind) {
        case CONV:
            if (op.k == 1 && op.stride == 1) conv1x1(op, in, out, W + op.weights, W + op.bias);
            else conv(op, in, out, W + op.weights, W + op.bias);
            break;
        case DWCONV: dwconv(op, in, out, W + op.weights, W + op.bias); break;
        case GAP: {
            float sum[1024] = {};
            const size_t many = std::min<size_t>(c, 1024);
            for (size_t p = 0; p < pixels; ++p)
                for (size_t i = 0; i < many; ++i) sum[i] += in[p * c + i];
            for (size_t i = 0; i < many; ++i) out[i] = sum[i] / float(pixels);
            break;
        }
        case SCALE: {
            const float *by = A + op.src2;
            for (size_t p = 0; p < pixels; ++p)
                for (size_t i = 0; i < c; ++i) out[p * c + i] = in[p * c + i] * by[i];
            break;
        }
        case ADD: {
            const float *b = A + op.src2;
            for (size_t i = 0; i < n; ++i) out[i] = in[i] + b[i];
            break;
        }
        case RESIZE2X: resize2x(op, in, out); break;
        case CONVT2X: convt2x(op, in, out, W + op.weights, W + op.bias); break;
        default: break;
        }
        if (op.act != ACT_NONE) activate(out, size_t(op.oh) * op.ow * size_t(op.cout), op.act);
    }
}

// The picture as the model wants it: red, green and blue 0 to 1, see-through parts toward grey.
void picture_in(const uint8_t *rgba, float *to) {
    for (int i = 0; i < WIDTH * HEIGHT; ++i, rgba += 4, to += 3) {
        const float a = rgba[3] / 255.0f;
        for (int c = 0; c < 3; ++c) to[c] = a > 0 ? 0.5f + (std::min(rgba[c] / 255.0f / a, 1.0f) - 0.5f) * a : 0.5f;
    }
}

double now_seconds() {
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

// What this thread has used of a processor so far, in seconds: what a mask costs, however busy the computer is with
// other work (a game taking the processor must not count as "too slow": the room behind the streamer would show).
double used_seconds() {
    timespec t{};
    clock_gettime(CLOCK_THREAD_CPUTIME_ID, &t);
    return double(t.tv_sec) + double(t.tv_nsec) / 1e9;
}

constexpr double REST_S = 10.0;

struct Picture {
    std::vector<uint8_t> pixels;
    std::vector<float> mask;      // eased, 0 to 1
    std::vector<uint8_t> ready;   // the same as bytes
    float steady = 0.3f;
    uint64_t made = 0;
    double offered = -1e9;
    bool waiting = false;
};

struct State {
    std::mutex lock;
    std::condition_variable wake;
    std::map<uint64_t, Picture> pictures;
    std::thread thread;
    bool running = false;
    Status status;
    int slow_runs = 0, runs = 0;
    double rate_since = 0;
    double asked = 0;  // when a picture last wanted a mask
};

State &state() {
    static State *s = new State;  // never destroyed: its thread may still run as the program ends
    return *s;
}

void thread_main() {
    sc::name_thread(L"sprigcore person finder");
    calm_this_thread();
    State &s = state();
    auto model = read_model(SEGMENTER_MODEL, sizeof SEGMENTER_MODEL);
    std::unique_lock<std::mutex> lk(s.lock);
    if (!model) {
        s.status.broken = true;
        log_line(SC_LOG_ERROR, "background: the built-in model doesn't read");
    } else {
        log_line(SC_LOG_INFO, "background: person finder ready on the processor (" +
                                  std::to_string(model->ops.size()) + " layers)");
    }
    std::vector<uint8_t> pixels;
    double idle_since = now_seconds();
    while (model) {
        Picture *job = nullptr;
        uint64_t key = 0;
        for (auto &[k, p] : s.pictures) {
            if (p.waiting && (!job || p.offered < job->offered)) job = &p, key = k;
        }
        if (!job) {
            const double left = REST_S - (now_seconds() - idle_since);
            if (left <= 0) break;
            s.wake.wait_for(lk, std::chrono::duration<double>(left));
            continue;
        }
        pixels.swap(job->pixels);
        lk.unlock();
        const double began = used_seconds();
        picture_in(pixels.data(), model->arena.data());
        run(*model);
        const double used = used_seconds() - began, ended = now_seconds();
        lk.lock();
        idle_since = ended;
        auto it = s.pictures.find(key);
        if (it != s.pictures.end()) {
            Picture &p = it->second;
            const float *found = model->arena.data() + model->output;
            const size_t n = size_t{WIDTH} * HEIGHT;
            const float share = p.made ? 1.0f - 0.9f * p.steady : 1.0f;  // steadier edges, a little lag
            p.mask.resize(n);
            p.ready.resize(n);
            for (size_t i = 0; i < n; ++i) {
                p.mask[i] += (found[i] - p.mask[i]) * share;
                p.ready[i] = static_cast<uint8_t>(std::clamp(p.mask[i], 0.0f, 1.0f) * 255.0f + 0.5f);
            }
            ++p.made;
            p.pixels.swap(pixels);  // kept for the next look: no allocation each time
            p.waiting = false;
        }
        // At most about an eighth of one core: 30 masks a second when one takes 4 ms or less, else 15.
        const float ms = static_cast<float>(used * 1000.0);
        s.status.ms = s.status.ms < 0 ? ms : s.status.ms * 0.9f + ms * 0.1f;
        const double was = s.status.interval;
        s.status.interval = s.status.ms > (was < 0.05 ? 5.0f : 4.0f) ? 1.0 / 15.0 : 1.0 / 30.0;
        if (s.status.interval != was) {
            char line[128];
            std::snprintf(line, sizeof line, "background: %.1f ms a mask on the processor, %d masks a second",
                          double(s.status.ms), s.status.interval < 0.05 ? 30 : 15);
            log_line(SC_LOG_INFO, line);
        }
        s.slow_runs = ms > 40.0f ? s.slow_runs + 1 : 0;
        if (s.slow_runs >= 10 && !s.status.too_slow) {
            s.status.too_slow = true;
            log_line(SC_LOG_WARNING, "background: over 40 ms a mask is too slow for this processor; the Backdrop "
                                     "filter leaves pictures as they are");
        }
        ++s.runs;
        if (ended - s.rate_since >= 2.0) {
            if (s.rate_since > 0) s.status.masks_per_second = static_cast<float>(s.runs / (ended - s.rate_since));
            s.rate_since = ended;
            s.runs = 0;
        }
        for (auto p = s.pictures.begin(); p != s.pictures.end();)
            p = ended - p->second.offered > REST_S ? s.pictures.erase(p) : std::next(p);
    }
    s.pictures.clear();
    s.status.masks_per_second = 0;
    s.running = false;
    if (model) log_line(SC_LOG_INFO, "background: no picture uses the filter, the person finder let go of the processor");
}

}  // namespace

Status wanted() {
    State &s = state();
    std::lock_guard<std::mutex> hold(s.lock);
    const double now = now_seconds();
    if (s.status.too_slow && now - s.asked > REST_S) {
        s.status.too_slow = false;
        s.slow_runs = 0;
    }
    s.asked = now;
    return s.status;
}

void offer(uint64_t key, const uint8_t *rgba, float steady, double time) {
    State &s = state();
    std::lock_guard<std::mutex> hold(s.lock);
    if (s.status.broken || s.status.too_slow) return;
    Picture &p = s.pictures[key];
    if (p.waiting || time - p.offered < s.status.interval * 0.9) return;
    p.pixels.assign(rgba, rgba + size_t{WIDTH} * HEIGHT * 4);
    p.steady = std::clamp(steady, 0.0f, 1.0f);
    p.offered = time;
    p.waiting = true;
    if (!s.running) {
        if (s.thread.joinable()) s.thread.join();  // (it let go of the lock as its last act)
        s.running = true;
        s.thread = std::thread(thread_main);
    }
    s.wake.notify_one();
}

bool take(uint64_t key, uint64_t &have, std::vector<uint8_t> &mask) {
    State &s = state();
    std::lock_guard<std::mutex> hold(s.lock);
    auto it = s.pictures.find(key);
    if (it == s.pictures.end() || it->second.made == 0 || it->second.made == have) return false;
    have = it->second.made;
    mask = it->second.ready;
    return true;
}

Status status() {
    State &s = state();
    std::lock_guard<std::mutex> hold(s.lock);
    return s.status;
}

}  // namespace sc::person
