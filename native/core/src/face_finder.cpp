// The face finder (face_finder.h). The models are tools/make_facefinder.py's programs (models/face-detect.scface,
// models/face-mesh.scface, built into the engine as face_models.h): a list of layers over one buffer of tensors,
// run here on the processor.
#include "face_finder.h"

#include "face_models.h"
#include "net_rows.h"
#include "thread_calm.h"

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <atomic>
#include <condition_variable>
#include <cstring>
#include <map>
#include <memory>
#include <mutex>
#include <thread>
#include <utility>

namespace sc::face {

using namespace sc::net;

namespace {

constexpr float PI = 3.14159265358979f;
constexpr float DEG = 180.0f / PI;

// Op kinds and fields, as make_facefinder.py writes them.
enum { CONV = 1, DWCONV = 2, ADD = 3, MAXPOOL2 = 4 };
enum { ACT_NONE = 0, ACT_RELU = 1, ACT_PRELU = 2, ACT_SIGMOID = 3 };
struct Op {
    int32_t kind, src, src2, dst, weights, bias, cin, cout, h, w, oh, ow, k, stride, pad_t, pad_l, act, alpha;
};
static_assert(sizeof(Op) == 18 * 4, "an op is 18 numbers");

uint32_t u32(const uint8_t *p) {
    uint32_t v;
    std::memcpy(&v, p, 4);
    return v;
}

inline float act(float v, int kind, float alpha) {
    switch (kind) {
    case ACT_RELU: return v > 0 ? v : 0;
    case ACT_PRELU: return v >= 0 ? v : v * alpha;
    case ACT_SIGMOID: return 1.0f / (1.0f + std::exp(-v));
    default: return v;
    }
}

}  // namespace

struct Net {
    int in_w = 0, in_h = 0;
    std::vector<Op> ops;
    std::vector<float> weights, arena;
    std::vector<std::pair<uint32_t, uint32_t>> outputs;  // arena offset, floats
    std::vector<std::vector<float>> results;
};

Net *load(const uint8_t *data, size_t size) {
    static const char MAGIC[8] = {'S', 'C', 'F', 'A', 'C', 'E', '1', '\0'};
    if (size < 36 || std::memcmp(data, MAGIC, 8) != 0 || u32(data + 8) != 1) {
        log_line(SC_LOG_ERROR, "face finder: its model isn't one this engine reads");
        return nullptr;
    }
    auto net = std::make_unique<Net>();
    net->in_w = static_cast<int>(u32(data + 12));
    net->in_h = static_cast<int>(u32(data + 16));
    const uint32_t arena = u32(data + 20), nops = u32(data + 24), nweights = u32(data + 28), nout = u32(data + 32);
    size_t at = 36;
    const size_t need = at + size_t(nout) * 8 + size_t(nops) * sizeof(Op) + size_t(nweights) * 2;
    if (need != size || nops > 4096 || nout > 16 || arena > (64u << 20)) {
        log_line(SC_LOG_ERROR, "face finder: its model is cut short or damaged");
        return nullptr;
    }
    for (uint32_t i = 0; i < nout; ++i, at += 8) net->outputs.emplace_back(u32(data + at), u32(data + at + 4));
    net->ops.resize(nops);
    std::memcpy(net->ops.data(), data + at, size_t(nops) * sizeof(Op));
    at += size_t(nops) * sizeof(Op);
    net->weights.resize(nweights);
    for (uint32_t i = 0; i < nweights; ++i) {
        uint16_t h;
        std::memcpy(&h, data + at + 2 * size_t(i), 2);
        net->weights[i] = half_to_float(h);
    }
    // Every op must stay inside the arena and the weights: a bad file can't make it read or write past them.
    auto fits = [&](int64_t offset, int64_t count, size_t limit) {
        return offset >= 0 && count >= 0 && offset + count <= static_cast<int64_t>(limit);
    };
    for (const Op &op : net->ops) {
        const int64_t in = int64_t(op.h) * op.w * op.cin, out = int64_t(op.oh) * op.ow * op.cout;
        bool ok = op.h > 0 && op.w > 0 && op.oh > 0 && op.ow > 0 && op.cin > 0 && op.cout > 0 &&
                  fits(op.src, in, arena) && fits(op.dst, out, arena);
        if (op.kind == CONV || op.kind == DWCONV) {
            const int64_t wn = int64_t(op.k) * op.k * (op.kind == CONV ? int64_t(op.cin) * op.cout : op.cin);
            ok = ok && op.k > 0 && op.stride > 0 && fits(op.weights, wn, nweights) &&
                 fits(op.bias, op.cout, nweights) &&
                 (op.kind == CONV || op.cin == op.cout);
        } else if (op.kind == ADD) {
            ok = ok && op.cin <= op.cout && op.h == op.oh && op.w == op.ow &&
                 fits(op.src2, int64_t(op.h) * op.w * op.cout, arena);
        } else if (op.kind == MAXPOOL2) {
            ok = ok && op.oh * 2 <= op.h && op.ow * 2 <= op.w && op.cin == op.cout;
        } else {
            ok = false;
        }
        if (op.act == ACT_PRELU) ok = ok && fits(op.alpha, op.cout, nweights);
        if (!ok) {
            log_line(SC_LOG_ERROR, "face finder: its model has a layer that doesn't fit");
            return nullptr;
        }
    }
    for (auto [offset, count] : net->outputs) {
        if (!fits(offset, count, arena)) return nullptr;
    }
    if (!fits(0, int64_t(net->in_w) * net->in_h * 3, arena)) return nullptr;
    net->arena.assign(arena, 0.0f);
    net->results.resize(nout);
    return net.release();
}

void release(Net *net) { delete net; }
int input_width(const Net *net) { return net ? net->in_w : 0; }
int input_height(const Net *net) { return net ? net->in_h : 0; }

const std::vector<std::vector<float>> &run(Net *net, const float *input) {
    float *A = net->arena.data();
    const float *W = net->weights.data();
    std::memcpy(A, input, sizeof(float) * size_t(net->in_w) * net->in_h * 3);
    for (const Op &op : net->ops) {
        float *out = A + op.dst;
        const size_t n = size_t(op.oh) * op.ow, c = size_t(op.cout);
        switch (op.kind) {
        case CONV:
            if (op.k == 1 && op.stride == 1) {
                conv1x1(op, A + op.src, out, W + op.weights, W + op.bias);
            } else {
                conv(op, A + op.src, out, W + op.weights, W + op.bias);
            }
            break;
        case DWCONV: dwconv(op, A + op.src, out, W + op.weights, W + op.bias); break;
        case ADD: {
            const float *a = A + op.src, *b = A + op.src2;
            const size_t ca = size_t(op.cin);
            for (size_t p = 0; p < n; ++p) {
                float *o = out + p * c;
                const float *bp = b + p * c, *ap = a + p * ca;
                size_t ch = 0;
                for (; ch + 4 <= ca; ch += 4) (V4::load(bp + ch) + V4::load(ap + ch)).store(o + ch);
                for (; ch < c; ++ch) o[ch] = bp[ch] + (ch < ca ? ap[ch] : 0.0f);
            }
            break;
        }
        case MAXPOOL2: {
            const float *in = A + op.src;
            for (int oy = 0; oy < op.oh; ++oy) {
                for (int ox = 0; ox < op.ow; ++ox) {
                    const float *p0 = in + (size_t(oy * 2) * op.w + size_t(ox) * 2) * c, *p1 = p0 + c;
                    const float *p2 = p0 + size_t(op.w) * c, *p3 = p2 + c;
                    float *o = out + (size_t(oy) * op.ow + ox) * c;
                    for (size_t ch = 0; ch < c; ++ch)
                        o[ch] = std::max(std::max(p0[ch], p1[ch]), std::max(p2[ch], p3[ch]));
                }
            }
            break;
        }
        default: break;
        }
        if (op.act != ACT_NONE) {
            const float *alpha = op.act == ACT_PRELU ? W + op.alpha : nullptr;
            for (size_t p = 0; p < n; ++p) {
                float *o = out + p * c;
                size_t ch = 0;
                if (op.act != ACT_SIGMOID) {  // four at once: what's above 0 as it is, what's below times alpha (or 0)
                    const V4 none = V4::all(0.0f);
                    for (; ch + 4 <= c; ch += 4) {
                        const V4 v = V4::load(o + ch), up = V4::most(v, none);
                        (alpha ? up + V4::least(v, none) * V4::load(alpha + ch) : up).store(o + ch);
                    }
                }
                for (; ch < c; ++ch) o[ch] = act(o[ch], op.act, alpha ? alpha[ch] : 0.0f);
            }
        }
    }
    for (size_t i = 0; i < net->outputs.size(); ++i) {
        const auto [offset, count] = net->outputs[i];
        net->results[i].assign(A + offset, A + offset + count);
    }
    return net->results;
}

namespace {

// The two models, made once and kept while the finder runs (both together about 3 MB with their working memory).
std::mutex g_models_lock;  // also held while either runs: one look at a time
Net *g_detect = nullptr, *g_mesh = nullptr;

bool models_ready() {
    if (!g_detect) g_detect = load(FACE_DETECT_MODEL, sizeof FACE_DETECT_MODEL);
    if (!g_mesh) g_mesh = load(FACE_MESH_MODEL, sizeof FACE_MESH_MODEL);
    return g_detect && g_mesh && g_detect->in_w == 128 && g_detect->in_h == 128 && g_detect->outputs.size() == 4 &&
           g_detect->outputs[0].second == 512 * 16 && g_detect->outputs[1].second == 384 * 16 &&
           g_mesh->in_w == 192 && g_mesh->outputs.size() == 2 && g_mesh->outputs[0].second == 468 * 3;
}

void models_release() {
    release(g_detect);
    release(g_mesh);
    g_detect = g_mesh = nullptr;
}

// A square of side `size` pixels around (cx, cy), turned by `angle`, drawn out x out (bilinear) into floats
// (scaled to lo..hi). Outside the picture is black. A dark picture is lifted first (up to 2x, toward a
// dim grey on average): both models miss more faces in dim rooms, darker skin first, and lifting closes most of that.
void sample(const uint8_t *rgba, int width, int height, int stride, float cx, float cy, float size, float angle,
            int out, float lo, float hi, std::vector<float> &dst) {
    dst.resize(size_t(out) * out * 3);
    const float c = std::cos(angle), s = std::sin(angle), scale = (hi - lo) / 255.0f;
    float *d = dst.data();
    double sum = 0;
    for (int y = 0; y < out; ++y) {
        const float v = (y + 0.5f) / out - 0.5f;
        for (int x = 0; x < out; ++x, d += 3) {
            const float u = (x + 0.5f) / out - 0.5f;
            const float px = cx + (u * c - v * s) * size - 0.5f, py = cy + (u * s + v * c) * size - 0.5f;
            const int x0 = static_cast<int>(std::floor(px)), y0 = static_cast<int>(std::floor(py));
            const float fx = px - static_cast<float>(x0), fy = py - static_cast<float>(y0);
            float acc[3] = {0, 0, 0};
            const float wts[4] = {(1 - fx) * (1 - fy), fx * (1 - fy), (1 - fx) * fy, fx * fy};
            for (int i = 0; i < 4; ++i) {
                const int xx = x0 + (i & 1), yy = y0 + (i >> 1);
                if (xx < 0 || yy < 0 || xx >= width || yy >= height) continue;
                const uint8_t *p = rgba + size_t(yy) * stride + size_t(xx) * 4;
                acc[0] += wts[i] * p[0];
                acc[1] += wts[i] * p[1];
                acc[2] += wts[i] * p[2];
            }
            d[0] = acc[0];
            d[1] = acc[1];
            d[2] = acc[2];
            sum += acc[0] + acc[1] + acc[2];
        }
    }
    const float mean = static_cast<float>(sum / (3.0 * out * out));
    const float gain = std::clamp(60.0f / std::max(mean, 1.0f), 1.0f, 2.0f);
    for (float &v : dst) v = lo + std::min(v * gain, 255.0f) * scale;
}

struct Detection {
    float score, cx, cy, w, h;  // pixels of the picture
    float kp[12];  // the model's six points: person's right eye, left eye, nose, mouth, right ear, left ear
};

float iou(const Detection &a, const Detection &b) {
    const float ix =
        std::max(0.0f, std::min(a.cx + a.w / 2, b.cx + b.w / 2) - std::max(a.cx - a.w / 2, b.cx - b.w / 2));
    const float iy =
        std::max(0.0f, std::min(a.cy + a.h / 2, b.cy + b.h / 2) - std::max(a.cy - a.h / 2, b.cy - b.h / 2));
    const float inter = ix * iy;
    return inter / (a.w * a.h + b.w * b.h - inter + 1e-6f);
}

// BlazeFace short range over the whole picture, letterboxed to 128 x 128. Overlapping finds are blended by score
// (as MediaPipe does), which steadies the box.
std::vector<Detection> detect(const uint8_t *rgba, int width, int height, int stride, std::vector<float> &buf) {
    const float side = static_cast<float>(std::max(width, height));
    sample(rgba, width, height, stride, width / 2.0f, height / 2.0f, side, 0, 128, -1, 1, buf);
    const auto &out = run(g_detect, buf.data());
    std::vector<Detection> found;
    int index = 0;
    for (int head = 0; head < 2; ++head) {
        const int fm = head == 0 ? 16 : 8, per = head == 0 ? 2 : 6;
        const float *reg = out[size_t(head)].data(), *cls = out[size_t(head) + 2].data();
        for (int i = 0; i < fm * fm * per; ++i, ++index) {
            const float raw = std::clamp(cls[i], -100.0f, 100.0f);
            const float score = 1.0f / (1.0f + std::exp(-raw));
            if (score < 0.5f) continue;
            const float ax = ((i / per) % fm + 0.5f) / fm, ay = ((i / per) / fm + 0.5f) / fm;
            const float *r = reg + size_t(i) * 16;
            auto to_x = [&](float v) { return (v - 0.5f) * side + width / 2.0f; };
            auto to_y = [&](float v) { return (v - 0.5f) * side + height / 2.0f; };
            Detection d{};
            d.score = score;
            d.cx = to_x(r[0] / 128 + ax);
            d.cy = to_y(r[1] / 128 + ay);
            d.w = r[2] / 128 * side;
            d.h = r[3] / 128 * side;
            for (int k = 0; k < 6; ++k) {
                d.kp[2 * k] = to_x(r[4 + 2 * k] / 128 + ax);
                d.kp[2 * k + 1] = to_y(r[5 + 2 * k] / 128 + ay);
            }
            if (d.w > 1 && d.h > 1) found.push_back(d);
        }
    }
    (void)index;
    std::sort(found.begin(), found.end(), [](const Detection &a, const Detection &b) { return a.score > b.score; });
    std::vector<Detection> kept;
    std::vector<bool> used(found.size(), false);
    for (size_t i = 0; i < found.size(); ++i) {
        if (used[i]) continue;
        Detection sum{};
        float total = 0;
        for (size_t j = i; j < found.size(); ++j) {
            if (used[j] || iou(found[i], found[j]) < 0.3f) continue;
            used[j] = true;
            const float w = found[j].score;
            total += w;
            sum.cx += w * found[j].cx;
            sum.cy += w * found[j].cy;
            sum.w += w * found[j].w;
            sum.h += w * found[j].h;
            for (int k = 0; k < 12; ++k) sum.kp[k] += w * found[j].kp[k];
        }
        sum.cx /= total;
        sum.cy /= total;
        sum.w /= total;
        sum.h /= total;
        for (float &v : sum.kp) v /= total;
        sum.score = found[i].score;
        kept.push_back(sum);
        if (kept.size() >= 8) break;
    }
    return kept;
}

// One Euro filter (Casiez et al. 2012): steady when still, quick when moving.
struct Smooth {
    float value = 0, speed = 0;
    double at = -1;
    float step(float x, double t, float min_cutoff = 1.5f, float beta = 0.4f) {
        if (at < 0 || t <= at || t - at > 1.0) {
            value = x;
            speed = 0;
            at = t;
            return x;
        }
        const float dt = static_cast<float>(t - at);
        at = t;
        auto alpha = [dt](float cutoff) {
            const float tau = 1.0f / (2 * PI * cutoff);
            return 1.0f / (1.0f + tau / dt);
        };
        const float dx = (x - value) / dt;
        speed += alpha(1.0f) * (dx - speed);
        const float cutoff = min_cutoff + beta * std::abs(speed);
        value += alpha(cutoff) * (x - value);
        return value;
    }
};

// Mesh points the finder reads (MediaPipe's face mesh numbering).
enum : int {
    M_NOSE = 1, M_LIP_TOP = 13, M_LIP_BOTTOM = 14, M_FOREHEAD = 10, M_CHIN = 152, M_CHEEK_R = 234, M_CHEEK_L = 454,
    M_EYE_R_OUT = 33, M_EYE_R_IN = 133, M_EYE_L_OUT = 263, M_EYE_L_IN = 362, M_LID_R_UP = 159, M_LID_R_DOWN = 145,
    M_LID_L_UP = 386, M_LID_L_DOWN = 374, M_MOUTH_R = 61, M_MOUTH_L = 291,
};

float dist(float ax, float ay, float bx, float by) { return std::hypot(ax - bx, ay - by); }

}  // namespace

// A face being followed: its raw state, the box the mesh looks in next, and its smoothed outputs.
// Whether the finder sees a face in the square (cx, cy, size, turned by angle; pixels) the mesh follows: the
// picture there drawn upright, the face about half of it, so a face too small for the whole picture's look (one
// that stepped back) still counts. A chair, a wall or a poster the person left does not.
bool face_at(const uint8_t *rgba, int width, int height, int stride, float cx, float cy, float size, float angle,
             std::vector<float> &buf) {
    sample(rgba, width, height, stride, cx, cy, size * 1.4f, angle, 128, -1, 1, buf);
    const auto &out = run(g_detect, buf.data());
    for (int head = 0; head < 2; ++head) {
        const int fm = head == 0 ? 16 : 8, per = head == 0 ? 2 : 6;
        const float *reg = out[size_t(head)].data(), *cls = out[size_t(head) + 2].data();
        for (int i = 0; i < fm * fm * per; ++i) {
            if (cls[i] < 0.0f) continue;  // a score under 0.5
            const float ax = ((i / per) % fm + 0.5f) / fm, ay = ((i / per) / fm + 0.5f) / fm;
            const float *r = reg + size_t(i) * 16;
            const float x = r[0] / 128 + ax, y = r[1] / 128 + ay, w = r[2] / 128;
            if (std::abs(x - 0.5f) < 0.25f && std::abs(y - 0.5f) < 0.25f && w > 0.2f) return true;
        }
    }
    return false;
}

constexpr double kCheckEvery = 0.5;
// Smoothing: how much faster it follows a moving face (One Euro beta, 0 to 1 units). 20 follows a head moving a
// fifth of the picture a second about 15 ms behind (0.4: 86 ms), with no more shake on a still face (0.4% of the
// eyes' distance in a 10% light room either way; user 2026-12-25: filters "struggle to align" when moving).
constexpr float kBeta = 20.0f, kAngleBeta = 0.02f;  // seconds between looks where each followed face's mesh is

struct Finder::Track {
    uint32_t id = 0;
    Detection det{};          // its newest find (pixels)
    bool has_roi = false;     // the mesh follows it: roi is where to look next
    float roi_cx = 0, roi_cy = 0, roi_size = 0, roi_angle = 0;
    double seen = -1;         // last time it was found
    Found raw;                // this look's values, 0 to 1 of the picture
    std::vector<Smooth> smooth;
    bool smoothed_detail = false;
    std::vector<float> mesh_px;  // 468 x 3, pixels
    double checked = -1e9;    // when the finder last looked where the mesh follows it
    int unconfirmed = 0;      // those looks in a row that found no face there
    bool confirmed = false;   // the finder has seen a face where the mesh is: only then is it handed out
    float vx = 0, vy = 0;     // how fast the mesh's square moves, pixels a second (where to look next)
    float last_cx = 0, last_cy = 0;
    double last_at = -1;      // when the mesh last fitted
};

Finder::Finder() = default;
Finder::~Finder() {
    for (Track *t : tracks_) delete t;
}

namespace {

// The values a Found carries as one list, for smoothing.
constexpr int FLAT = 4 + 4 + 2 + 2 + 4 + 2 + 2 + 3 + 1 + 3 + 1;

void flatten(const Found &f, float *v) {
    float *p = v;
    for (float x : f.box) *p++ = x;
    for (float x : f.eyes) *p++ = x;
    *p++ = f.nose[0];
    *p++ = f.nose[1];
    *p++ = f.mouth[0];
    *p++ = f.mouth[1];
    for (float x : f.ears) *p++ = x;
    *p++ = f.top[0];
    *p++ = f.top[1];
    *p++ = f.chin[0];
    *p++ = f.chin[1];
    *p++ = f.roll;
    *p++ = f.yaw;
    *p++ = f.pitch;
    *p++ = f.size;
    *p++ = f.mouth_open;
    *p++ = f.eye_open[0];
    *p++ = f.eye_open[1];
    *p++ = f.skin;
}

void unflatten(const float *v, Found &f) {
    const float *p = v;
    for (float &x : f.box) x = *p++;
    for (float &x : f.eyes) x = *p++;
    f.nose[0] = *p++;
    f.nose[1] = *p++;
    f.mouth[0] = *p++;
    f.mouth[1] = *p++;
    for (float &x : f.ears) x = *p++;
    f.top[0] = *p++;
    f.top[1] = *p++;
    f.chin[0] = *p++;
    f.chin[1] = *p++;
    f.roll = *p++;
    f.yaw = *p++;
    f.pitch = *p++;
    f.size = *p++;
    f.mouth_open = *p++;
    f.eye_open[0] = *p++;
    f.eye_open[1] = *p++;
    f.skin = *p++;
}

// The picture's left and right eye from the model's person's-right and person's-left one: the one with the
// smaller x along the face's own across line goes first. The roll is the angle of that line.
void eyes_and_roll(float rx, float ry, float lx, float ly, Found &f, float W, float H) {
    if (lx < rx) {
        std::swap(rx, lx);
        std::swap(ry, ly);
    }
    f.eyes[0] = rx / W;
    f.eyes[1] = ry / H;
    f.eyes[2] = lx / W;
    f.eyes[3] = ly / H;
    f.roll = std::atan2(ly - ry, lx - rx) * DEG;
}

// From a detection alone: box, eyes, nose, mouth, ears, roll, a rough yaw, size and a guessed top and chin.
void from_detection(const Detection &d, float W, float H, Found &f) {
    f.score = d.score;
    f.box[0] = (d.cx - d.w / 2) / W;
    f.box[1] = (d.cy - d.h / 2) / H;
    f.box[2] = d.w / W;
    f.box[3] = d.h / H;
    eyes_and_roll(d.kp[0], d.kp[1], d.kp[2], d.kp[3], f, W, H);
    f.nose[0] = d.kp[4] / W;
    f.nose[1] = d.kp[5] / H;
    f.mouth[0] = d.kp[6] / W;
    f.mouth[1] = d.kp[7] / H;
    const bool r_first = d.kp[8] <= d.kp[10];
    f.ears[0] = (r_first ? d.kp[8] : d.kp[10]) / W;
    f.ears[1] = (r_first ? d.kp[9] : d.kp[11]) / H;
    f.ears[2] = (r_first ? d.kp[10] : d.kp[8]) / W;
    f.ears[3] = (r_first ? d.kp[11] : d.kp[9]) / H;
    f.ears_seen = true;
    // Across and down the face (pixels), from the eyes.
    const float ex0 = f.eyes[0] * W, ey0 = f.eyes[1] * H, ex1 = f.eyes[2] * W, ey1 = f.eyes[3] * H;
    const float span = std::max(1.0f, dist(ex0, ey0, ex1, ey1));
    const float ax = (ex1 - ex0) / span, ay = (ey1 - ey0) / span, dx = -ay, dy = ax;  // d: down the face
    const float mx = (ex0 + ex1) / 2, my = (ey0 + ey1) / 2;
    // Turn: how far the nose sits from the eyes' middle along the across line (about 0.45 eye spans at 30 degrees).
    const float off = ((d.kp[4] - mx) * ax + (d.kp[5] - my) * ay) / span;
    f.yaw = std::asin(std::clamp(off * 1.1f, -1.0f, 1.0f)) * DEG;
    f.pitch = 0;
    // Top of the head and chin, from typical faces: the hairline about 1.0 eye spans above the eyes (the top of
    // the skull 1.7), the chin about 1.75 below.
    f.top[0] = (mx - dx * 1.7f * span) / W;
    f.top[1] = (my - dy * 1.7f * span) / H;
    f.chin[0] = (mx + dx * 1.75f * span) / W;
    f.chin[1] = (my + dy * 1.75f * span) / H;
    f.size = d.w / W;
    f.detail = false;
}

// From the mesh (pixels): everything, more exactly.
void from_mesh(const std::vector<float> &m, float W, float H, float score, Found &f) {
    auto X = [&](int i) { return m[size_t(i) * 3]; };
    auto Y = [&](int i) { return m[size_t(i) * 3 + 1]; };
    auto Z = [&](int i) { return m[size_t(i) * 3 + 2]; };
    float x0 = 1e9f, y0 = 1e9f, x1 = -1e9f, y1 = -1e9f;
    for (size_t i = 0; i < 468; ++i) {
        x0 = std::min(x0, m[i * 3]);
        x1 = std::max(x1, m[i * 3]);
        y0 = std::min(y0, m[i * 3 + 1]);
        y1 = std::max(y1, m[i * 3 + 1]);
    }
    f.score = score;
    f.box[0] = x0 / W;
    f.box[1] = y0 / H;
    f.box[2] = (x1 - x0) / W;
    f.box[3] = (y1 - y0) / H;
    const float rx = (X(M_EYE_R_OUT) + X(M_EYE_R_IN)) / 2, ry = (Y(M_EYE_R_OUT) + Y(M_EYE_R_IN)) / 2;
    const float lx = (X(M_EYE_L_OUT) + X(M_EYE_L_IN)) / 2, ly = (Y(M_EYE_L_OUT) + Y(M_EYE_L_IN)) / 2;
    eyes_and_roll(rx, ry, lx, ly, f, W, H);
    f.nose[0] = X(M_NOSE) / W;
    f.nose[1] = Y(M_NOSE) / H;
    f.mouth[0] = (X(M_LIP_TOP) + X(M_LIP_BOTTOM)) / 2 / W;
    f.mouth[1] = (Y(M_LIP_TOP) + Y(M_LIP_BOTTOM)) / 2 / H;
    const bool r_first = X(M_CHEEK_R) <= X(M_CHEEK_L);
    const int e0 = r_first ? M_CHEEK_R : M_CHEEK_L, e1 = r_first ? M_CHEEK_L : M_CHEEK_R;
    f.ears[0] = X(e0) / W;
    f.ears[1] = Y(e0) / H;
    f.ears[2] = X(e1) / W;
    f.ears[3] = Y(e1) / H;
    f.ears_seen = true;
    f.top[0] = X(M_FOREHEAD) / W;
    f.top[1] = Y(M_FOREHEAD) / H;
    f.chin[0] = X(M_CHIN) / W;
    f.chin[1] = Y(M_CHIN) / H;
    // Turn and nod from the mesh's depth: the cheek going back is the side turned away; the chin going back, a nod.
    const float across = std::max(1.0f, dist(X(M_CHEEK_R), Y(M_CHEEK_R), X(M_CHEEK_L), Y(M_CHEEK_L)));
    float yaw = std::atan2(Z(M_CHEEK_L) - Z(M_CHEEK_R), std::abs(X(M_CHEEK_L) - X(M_CHEEK_R))) * DEG;
    if (X(M_CHEEK_L) < X(M_CHEEK_R)) yaw = -yaw;  // a mirrored picture
    f.yaw = yaw;
    const float down = std::max(1.0f, dist(X(M_FOREHEAD), Y(M_FOREHEAD), X(M_CHIN), Y(M_CHIN)));
    f.pitch = std::atan2(Z(M_CHIN) - Z(M_FOREHEAD), down) * DEG;
    f.size = across / W;
    const float mouth_w = std::max(1.0f, dist(X(M_MOUTH_R), Y(M_MOUTH_R), X(M_MOUTH_L), Y(M_MOUTH_L)));
    const float gap = dist(X(M_LIP_TOP), Y(M_LIP_TOP), X(M_LIP_BOTTOM), Y(M_LIP_BOTTOM)) / mouth_w;
    f.mouth_open = std::clamp((gap - 0.05f) / 0.55f, 0.0f, 1.0f);
    auto eye = [&](int up, int down_, int a, int b) {
        const float w = std::max(1.0f, dist(X(a), Y(a), X(b), Y(b)));
        return std::clamp((dist(X(up), Y(up), X(down_), Y(down_)) / w - 0.1f) / 0.17f, 0.0f, 1.0f);
    };
    const float open_r = eye(M_LID_R_UP, M_LID_R_DOWN, M_EYE_R_OUT, M_EYE_R_IN);
    const float open_l = eye(M_LID_L_UP, M_LID_L_DOWN, M_EYE_L_OUT, M_EYE_L_IN);
    const bool swapped = rx > lx;  // eyes[0] is the person's left one in a mirrored picture
    f.eye_open[0] = swapped ? open_l : open_r;
    f.eye_open[1] = swapped ? open_r : open_l;
    f.detail = true;
}

// Where the mesh looks next for a face: a square 1.5x the face around its middle, turned with it.
void roi_from_mesh(const std::vector<float> &m, float &cx, float &cy, float &size, float &angle) {
    float x0 = 1e9f, y0 = 1e9f, x1 = -1e9f, y1 = -1e9f;
    for (size_t i = 0; i < 468; ++i) {
        x0 = std::min(x0, m[i * 3]);
        x1 = std::max(x1, m[i * 3]);
        y0 = std::min(y0, m[i * 3 + 1]);
        y1 = std::max(y1, m[i * 3 + 1]);
    }
    const float ax = m[size_t(M_EYE_R_OUT) * 3], ay = m[size_t(M_EYE_R_OUT) * 3 + 1];
    const float bx = m[size_t(M_EYE_L_OUT) * 3], by = m[size_t(M_EYE_L_OUT) * 3 + 1];
    angle = std::atan2(by - ay, bx - ax);
    if (bx < ax) angle = std::atan2(ay - by, ax - bx);
    cx = (x0 + x1) / 2;
    cy = (y0 + y1) / 2;
    size = std::max(x1 - x0, y1 - y0) * 1.5f;
}

// How bright the cheeks are, 0 to 1 (the middle of six small patches, so a hand or a shadow on one doesn't count),
// so a plugin can pick colours that show on any skin.
float cheeks(const uint8_t *rgba, int width, int height, int stride, const std::vector<float> &m, float face) {
    static constexpr int kCheeks[] = {50, 280, 205, 425, 117, 346};
    const int r = std::max(1, static_cast<int>(face * 0.02f));
    float vals[6];
    int n = 0;
    for (int i : kCheeks) {
        const int cx = static_cast<int>(m[size_t(i) * 3]), cy = static_cast<int>(m[size_t(i) * 3 + 1]);
        float sum = 0;
        int count = 0;
        for (int y = std::max(0, cy - r); y <= std::min(height - 1, cy + r); ++y) {
            const uint8_t *row = rgba + size_t(y) * stride;
            for (int x = std::max(0, cx - r); x <= std::min(width - 1, cx + r); ++x) {
                const uint8_t *px = row + size_t(x) * 4;
                sum += 0.2126f * px[0] + 0.7152f * px[1] + 0.0722f * px[2];
                ++count;
            }
        }
        if (count) vals[n++] = sum / (255.0f * count);
    }
    if (!n) return 0;
    for (int i = 1; i < n; ++i)  // a few values: insertion sort
        for (int j = i; j > 0 && vals[j - 1] > vals[j]; --j) std::swap(vals[j - 1], vals[j]);
    return n % 2 ? vals[n / 2] : 0.5f * (vals[n / 2 - 1] + vals[n / 2]);
}

}  // namespace

bool Finder::look(const uint8_t *rgba, int width, int height, int stride, double time, bool detail, int most,
                  std::vector<Found> &out) {
    out.clear();
    if (!rgba || width < 16 || height < 16 || stride < width * 4) return true;
    most = std::clamp(most, 1, 8);
    const auto started = std::chrono::steady_clock::now();
    std::lock_guard<std::mutex> hold(g_models_lock);
    if (!models_ready()) return false;
    const float W = static_cast<float>(width), H = static_cast<float>(height);
    std::vector<float> buf;

    // 1. The mesh follows the faces it already has.
    // The mesh on a track's square (roi): its points in pixels into mesh_px, and how sure it is that a face is there.
    auto mesh_in_roi = [&](Track &t) {
        sample(rgba, width, height, stride, t.roi_cx, t.roi_cy, t.roi_size, t.roi_angle, 192, 0, 1, buf);
        const auto &res = run(g_mesh, buf.data());
        const float presence = 1.0f / (1.0f + std::exp(-res[1][0]));
        t.mesh_px.resize(468 * 3);
        const float c = std::cos(t.roi_angle), s = std::sin(t.roi_angle);
        for (size_t i = 0; i < 468; ++i) {
            const float u = res[0][i * 3] / 192 - 0.5f, v = res[0][i * 3 + 1] / 192 - 0.5f;
            t.mesh_px[i * 3] = t.roi_cx + (u * c - v * s) * t.roi_size;
            t.mesh_px[i * 3 + 1] = t.roi_cy + (u * s + v * c) * t.roi_size;
            t.mesh_px[i * 3 + 2] = res[0][i * 3 + 2] / 192 * t.roi_size;
        }
        return presence;
    };
    {  // always: the mesh is steadier than the finder's six points on every skin tone, in dim rooms most
        for (Track *t : tracks_) {
            if (!t->has_roi) continue;
            // Where the face will be: on a fast move it has gone on since the last look, and a mesh run on a square
            // the face is half out of comes back torn (the user's lion mask "jumps off my face", 0.7 test build 5).
            const double since = time - t->last_at;
            const float was_cx = t->roi_cx, was_cy = t->roi_cy;
            if (t->last_at >= 0 && since > 0 && since < 0.3) {
                t->roi_cx += 0.7f * t->vx * static_cast<float>(since);  // a little short: a head slows to turn back
                t->roi_cy += 0.7f * t->vy * static_cast<float>(since);
            }
            float presence = mesh_in_roi(*t);
            if (presence < 0.5f && (t->roi_cx != was_cx || t->roi_cy != was_cy)) {  // it turned back: where it was
                t->roi_cx = was_cx;
                t->roi_cy = was_cy;
                presence = mesh_in_roi(*t);
            }
            // Still off the middle of its square (a faster move than guessed): once more, on the square it shows.
            for (int again = 0; again < 2 && presence >= 0.5f; ++again) {
                float cx, cy, size, angle;
                roi_from_mesh(t->mesh_px, cx, cy, size, angle);
                if (std::hypot(cx - t->roi_cx, cy - t->roi_cy) <= 0.08f * t->roi_size &&
                    std::abs(size - t->roi_size) <= 0.15f * t->roi_size) {
                    break;
                }
                t->roi_cx = cx;
                t->roi_cy = cy;
                t->roi_size = size;
                (void)angle;  // the tilt a torn mesh shows is wrong too: the square only moves
                presence = mesh_in_roi(*t);
            }
            if (presence < 0.5f) {
                t->has_roi = false;  // (its speed and last place are kept: knowing it again, step 2)
                continue;
            }
            from_mesh(t->mesh_px, W, H, presence, t->raw);
            t->raw.skin = cheeks(rgba, width, height, stride, t->mesh_px, t->roi_size);
            // Twice a second, and every look while in doubt, the finder looks where the mesh is: on its own the mesh
            // can stay on a chair or a wall the person left (the user's "mirage", 0.7 test build 4). Three looks in
            // a row with no face there let it go; a face the finder misses now and then (a dim room) stays.
            if (t->unconfirmed > 0 || !t->confirmed || time - t->checked >= kCheckEvery) {
                t->checked = time;
                const bool face = face_at(rgba, width, height, stride, t->roi_cx, t->roi_cy, t->roi_size,
                                          t->roi_angle, buf);
                t->unconfirmed = face ? 0 : t->unconfirmed + 1;
                t->confirmed = t->confirmed || face;
                if (t->unconfirmed >= 3) {
                    t->has_roi = false;
                    t->seen = -1e9;
                    continue;
                }
            }
            roi_from_mesh(t->mesh_px, t->roi_cx, t->roi_cy, t->roi_size, t->roi_angle);
            if (t->last_at >= 0 && since > 0 && since < 0.3) {
                const float k = 0.6f;  // the newest move counts most: a head changes speed quickly
                t->vx += k * ((t->roi_cx - t->last_cx) / static_cast<float>(since) - t->vx);
                t->vy += k * ((t->roi_cy - t->last_cy) / static_cast<float>(since) - t->vy);
            } else {
                t->vx = t->vy = 0;
            }
            t->last_cx = t->roi_cx;
            t->last_cy = t->roi_cy;
            t->last_at = time;
            // Where it is now, for knowing it again if the mesh loses it (a fast move): the finder's box follows.
            t->det.cx = (t->raw.box[0] + t->raw.box[2] / 2) * W;
            t->det.cy = (t->raw.box[1] + t->raw.box[3] / 2) * H;
            t->det.w = t->raw.box[2] * W;
            t->det.h = t->raw.box[3] * H;
            // Its middle out of the picture: the face left, and what the mesh has is the picture's edge.
            if (t->roi_cx < 0 || t->roi_cy < 0 || t->roi_cx >= W || t->roi_cy >= H) {
                t->has_roi = false;
                continue;
            }
            t->seen = time;
        }
    }

    // 2. The finder looks for faces: always without detail; with it, when a face was lost, or once a second for
    // a new one while fewer than `most` are followed.
    int followed = 0;
    for (Track *t : tracks_) followed += (t->has_roi && t->seen == time) ? 1 : 0;
    const bool search = followed < static_cast<int>(tracks_.size()) || tracks_.empty() ||
                        (followed < most && time - last_detect_ >= 1.0);
    if (search) {
        last_detect_ = time;
        std::vector<Detection> found = detect(rgba, width, height, stride, buf);
        std::vector<bool> taken(found.size(), false);
        // Match each to the face it overlaps most (a meshed face this look keeps its mesh).
        for (Track *t : tracks_) {
            if (t->has_roi && t->seen == time) {
                for (size_t i = 0; i < found.size(); ++i) {
                    Detection box{};
                    box.cx = (t->raw.box[0] + t->raw.box[2] / 2) * W;
                    box.cy = (t->raw.box[1] + t->raw.box[3] / 2) * H;
                    box.w = t->raw.box[2] * W;
                    box.h = t->raw.box[3] * H;
                    if (iou(box, found[i]) > 0.2f) taken[i] = true;
                }
                continue;
            }
            // The face it was: overlapping where it was last, or near it (a fast move leaves little overlap), so it
            // keeps its id and a filter on it doesn't start again.
            float best = 0.3f;
            int pick = -1;
            for (size_t i = 0; i < found.size(); ++i) {
                if (taken[i]) continue;
                // where it would be by now at the speed it last moved
                const float ahead = t->last_at >= 0 ? static_cast<float>(std::min(0.5, time - t->last_at)) : 0.0f;
                Detection there = t->det;
                there.cx += t->vx * ahead;
                there.cy += t->vy * ahead;
                float o = std::max(iou(t->det, found[i]), iou(there, found[i]));
                const float d = std::min(std::hypot(found[i].cx - t->det.cx, found[i].cy - t->det.cy),
                                         std::hypot(found[i].cx - there.cx, found[i].cy - there.cy)) /
                                std::max(1.0f, std::max(t->det.w, t->det.h));
                if (d < 1.2f) o = std::max(o, 0.31f + 0.5f * (1.2f - d));
                if (o > best) {
                    best = o;
                    pick = static_cast<int>(i);
                }
            }
            if (pick >= 0) {
                taken[size_t(pick)] = true;
                t->det = found[size_t(pick)];
                t->seen = time;
                from_detection(t->det, W, H, t->raw);
            }
        }
        for (size_t i = 0; i < found.size() && static_cast<int>(tracks_.size()) < most; ++i) {
            if (taken[i]) continue;
            Track *t = new Track();
            t->id = next_id_++;
            t->det = found[i];
            t->seen = time;
            from_detection(t->det, W, H, t->raw);
            tracks_.push_back(t);
        }
        // A face just found gets the mesh from the next look on (its box turned by the eyes, 1.5x).
        {
            for (Track *t : tracks_) {
                if (t->has_roi || t->seen != time) continue;
                const Detection &d = t->det;
                t->roi_angle = std::atan2(d.kp[3] - d.kp[1], d.kp[2] - d.kp[0]);
                if (d.kp[2] < d.kp[0]) t->roi_angle = std::atan2(d.kp[1] - d.kp[3], d.kp[0] - d.kp[2]);
                t->roi_cx = d.cx;
                t->roi_cy = d.cy;
                t->roi_size = std::max(d.w, d.h) * 1.5f;
                t->has_roi = true;
                t->last_at = -1;  // its speed starts again from here
            }
        }
    }

    // 3. Faces not seen for half a second are let go; those seen now are smoothed and handed out, best first.
    tracks_.erase(std::remove_if(tracks_.begin(), tracks_.end(), [&](Track *t) {
                      const bool gone = time - t->seen > 0.5 || time < t->seen;
                      if (gone) delete t;
                      return gone;
                  }),
                  tracks_.end());
    // Best first, by tenths of score, so two faces about as sure keep their order from look to look.
    auto tenths = [](const Track *t) { return static_cast<int>(t->raw.score * 10.0f); };
    std::stable_sort(tracks_.begin(), tracks_.end(),
                     [&](const Track *a, const Track *b) { return tenths(a) > tenths(b); });
    for (Track *t : tracks_) {
        // Only faces seen in this very picture: one lost a moment ago is kept to know it again (same id) if it comes
        // back within half a second, but not handed out, or a filter would hang where the face was (the "mirage").
        // And only once the finder has seen a face where its mesh is (a body, a shirt or a chair the finder took for
        // a face a moment is never shown: the user's "attached to my body", 0.7 test build 4).
        if (t->seen != time || !t->confirmed) continue;
        float v[FLAT];
        flatten(t->raw, v);
        // A face that just got (or lost) the mesh starts its smoothing again: the two disagree a little.
        if (t->smooth.size() != FLAT || t->smoothed_detail != t->raw.detail) t->smooth.assign(FLAT, Smooth{});
        t->smoothed_detail = t->raw.detail;
        for (int i = 0; i < FLAT; ++i) {
            const bool angle = i >= 20 && i <= 22;  // degrees: a slower filter
            if (angle && t->smooth[size_t(i)].at >= 0) {  // no jump across +-180
                const float prev = t->smooth[size_t(i)].value;
                while (v[i] - prev > 180) v[i] -= 360;
                while (v[i] - prev < -180) v[i] += 360;
            }
            v[i] = t->smooth[size_t(i)].step(v[i], time, angle ? 1.0f : 1.5f, angle ? kAngleBeta : kBeta);
        }
        Found f = t->raw;
        unflatten(v, f);
        f.id = t->id;
        if (detail && t->raw.detail && !t->mesh_px.empty()) {  // the 468 points only when asked
            f.mesh.resize(468 * 3);
            for (size_t i = 0; i < 468; ++i) {
                f.mesh[i * 3] = t->mesh_px[i * 3] / W;
                f.mesh[i * 3 + 1] = t->mesh_px[i * 3 + 1] / H;
                f.mesh[i * 3 + 2] = t->mesh_px[i * 3 + 2] / W;
            }
        }
        out.push_back(std::move(f));
        if (static_cast<int>(out.size()) >= most) break;
    }
    ms_ = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - started).count();
    return true;
}

// ---------------------------------------------------------------------------------------------------------------
// The engine's side: who wants faces, the finder's thread, and what Python reads.

double now_seconds() {
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

namespace {

using Key = std::pair<uint64_t, uint64_t>;  // source, live bloom

struct Want {
    double until = 0;
    int rate = 10, most = 1;
    bool detail = false;
};

struct Leaf {
    float room = -1;  // how light the camera's picture is (sc_faces_room)
    std::shared_ptr<Finder> finder;  // shared: a look in progress keeps it when the leaf goes
    // the newest look
    std::vector<Found> faces;
    double time = -1;
    float corners[8] = {0, 0, 1, 0, 0, 1, 1, 1};
    uint64_t parent = 0;
    // the copy waiting for the thread
    std::vector<uint8_t> pixels;
    int width = 0, height = 0;
    double pixels_time = 0;
    float pixels_corners[8] = {};
    uint64_t pixels_parent = 0;
    bool waiting = false;
    double offered = -1e9;  // when the last copy came (the rate)
    // for each face, how fast it moves
    std::map<uint32_t, std::pair<double, std::array<float, 4>>> motion;
};

struct State {
    std::mutex lock;
    std::condition_variable wake;
    std::map<uint64_t, Want> wants;  // by source
    std::vector<uint64_t> live;      // the blooms going out
    struct Place {
        uint64_t parent = 0;
        float corners[8] = {};
        double at = 0;
    };
    std::map<Key, Place> places;     // (live bloom, sprig) -> where the sprig's picture lands
    std::map<Key, Leaf> leaves;
    std::thread thread;
    bool running = false;
    uint64_t generation = 0;  // sc_faces_stop moves it on: the thread it ends sees a new number
    float ms = 0, looks_per_second = 0;
    double rate_window = -1;
    int rate_count = 0;
};

State &state() {
    static State *s = new State();  // never destroyed: the thread may still be ending at exit
    return *s;
}

std::atomic<double> g_active_until{0};  // the latest want's end: faces_active without the lock

// (u, v) of a picture placed at `c` (top left, top right, bottom left, bottom right) in its parent.
void through(const float (&c)[8], float u, float v, float &x, float &y) {
    x = (1 - u) * (1 - v) * c[0] + u * (1 - v) * c[2] + (1 - u) * v * c[4] + u * v * c[6];
    y = (1 - u) * (1 - v) * c[1] + u * (1 - v) * c[3] + (1 - u) * v * c[5] + u * v * c[7];
}

const Want *want_for(State &s, uint64_t source, double now) {
    auto it = s.wants.find(source);
    return it != s.wants.end() && it->second.until > now ? &it->second : nullptr;
}

// How fast each face's middle moves (smoothed a little), from look to look.
void update_motion(Leaf &leaf) {
    std::map<uint32_t, std::pair<double, std::array<float, 4>>> next;
    for (const Found &f : leaf.faces) {
        const float cx = f.box[0] + f.box[2] / 2, cy = f.box[1] + f.box[3] / 2;
        std::array<float, 4> v = {cx, cy, 0, 0};
        auto it = leaf.motion.find(f.id);
        if (it != leaf.motion.end()) {
            const double dt = leaf.time - it->second.first;
            if (dt > 0 && dt < 1) {
                const float vx = static_cast<float>((cx - it->second.second[0]) / dt);
                const float vy = static_cast<float>((cy - it->second.second[1]) / dt);
                v[2] = it->second.second[2] * 0.5f + vx * 0.5f;
                v[3] = it->second.second[3] * 0.5f + vy * 0.5f;
            }
        }
        next[f.id] = {leaf.time, v};
    }
    leaf.motion.swap(next);
}

void thread_main() {
    sc::name_thread(L"sprigcore face finder");
    calm_this_thread();
    State &s = state();
    std::unique_lock<std::mutex> lk(s.lock);
    const uint64_t generation = s.generation;
    double idle_since = now_seconds();
    while (s.generation == generation) {
        Leaf *job = nullptr;
        Key key{};
        for (auto &[k, leaf] : s.leaves) {
            if (leaf.waiting && (!job || leaf.pixels_time < job->pixels_time)) {
                job = &leaf;
                key = k;
            }
        }
        if (!job) {
            if (now_seconds() - idle_since > 10.0) break;
            s.wake.wait_for(lk, std::chrono::seconds(2));
            continue;
        }
        const double now = now_seconds();
        const Want *w = want_for(s, key.first, now);
        const bool detail = w && w->detail;
        const int most = w ? w->most : 1;
        std::vector<uint8_t> pixels;
        pixels.swap(job->pixels);
        const int width = job->width, height = job->height;
        const double t = job->pixels_time;
        float corners[8];
        std::memcpy(corners, job->pixels_corners, sizeof corners);
        const uint64_t parent = job->pixels_parent;
        job->waiting = false;
        if (!job->finder) job->finder = std::make_shared<Finder>();
        std::shared_ptr<Finder> finder = job->finder;
        lk.unlock();
        std::vector<Found> faces;
        const bool ok = finder->look(pixels.data(), width, height, width * 4, t, detail, most, faces);
        lk.lock();
        idle_since = now_seconds();
        auto it = s.leaves.find(key);
        if (it != s.leaves.end()) {
            Leaf &leaf = it->second;
            leaf.faces = std::move(faces);
            leaf.time = t;
            update_motion(leaf);
            std::memcpy(leaf.corners, corners, sizeof corners);
            leaf.parent = parent;
            leaf.pixels.swap(pixels);  // kept for the next copy: no allocation per look
            s.ms = s.ms == 0 ? static_cast<float>(finder->last_ms())
                             : s.ms * 0.9f + 0.1f * static_cast<float>(finder->last_ms());
            if (s.rate_window < 0 || idle_since - s.rate_window > 2.0) {
                if (s.rate_window >= 0) {
                    s.looks_per_second = static_cast<float>(s.rate_count / (idle_since - s.rate_window));
                }
                s.rate_window = idle_since;
                s.rate_count = 0;
            }
            ++s.rate_count;
        }
        if (!ok) {
            log_line(SC_LOG_ERROR, "face finder: its models couldn't be made, so it stops");
            break;
        }
    }
    // Let go of everything: the models, each leaf's finder and copies.
    if (s.generation == generation) {
        s.leaves.clear();
        s.running = false;
    }
    s.looks_per_second = 0;
    lk.unlock();
    std::lock_guard<std::mutex> hold(g_models_lock);
    models_release();
}

void fill(const Found &f, const Leaf &leaf, sc_face &o) {
    std::memset(&o, 0, sizeof o);
    o.id = f.id;
    o.flags = (f.ears_seen ? SC_FACE_EARS : 0) | (f.detail ? SC_FACE_DETAIL : 0);
    o.score = f.score;
    std::memcpy(o.box, f.box, sizeof o.box);
    std::memcpy(o.eyes, f.eyes, sizeof o.eyes);
    std::memcpy(o.nose, f.nose, sizeof o.nose);
    std::memcpy(o.mouth, f.mouth, sizeof o.mouth);
    std::memcpy(o.ears, f.ears, sizeof o.ears);
    std::memcpy(o.top, f.top, sizeof o.top);
    std::memcpy(o.chin, f.chin, sizeof o.chin);
    o.roll = f.roll;
    o.yaw = f.yaw;
    o.pitch = f.pitch;
    o.size = f.size;
    o.mouth_open = f.mouth_open;
    o.eye_open[0] = f.eye_open[0];
    o.eye_open[1] = f.eye_open[1];
    o.skin = f.skin;
    o.time = leaf.time;
    auto m = leaf.motion.find(f.id);
    if (m != leaf.motion.end()) {
        o.speed[0] = m->second.second[2];
        o.speed[1] = m->second.second[3];
    }
}

// Where sprig `part` lands on canvas `scene`, for a look taken while canvas `own` was drawn: a sprig both canvases show is
// drawn once, for the first of them, so what is inside it is only known there. Null when it's on neither.
const State::Place *place_of(const State &s, uint64_t scene, uint64_t own, uint64_t part) {
    auto p = s.places.find({scene, part});
    if (p != s.places.end() && (scene == own || now_seconds() - p->second.at < 1.0)) return &p->second;
    if (scene == own) return nullptr;
    p = s.places.find({own, part});
    return p != s.places.end() ? &p->second : nullptr;
}

// The corners `c` of a look in sprig `in` taken up through its sprigs to canvas `scene`: whether they got there.
bool up_to(const State &s, uint64_t scene, uint64_t own, uint64_t in, float (&c)[8]) {
    for (int depth = 0; depth < 16 && in != scene; ++depth) {
        const State::Place *p = place_of(s, scene, own, in);
        if (!p) return false;
        float out[8];
        for (int i = 0; i < 4; ++i) through(p->corners, c[2 * i], c[2 * i + 1], out[2 * i], out[2 * i + 1]);
        std::memcpy(c, out, sizeof c);
        in = p->parent;
    }
    return in == scene;
}

struct Look {
    const Leaf *leaf = nullptr;
    uint64_t scene = 0;  // the canvas that was being drawn when it was taken
};

// `source`'s look on canvas `scene`, or with scene 0 its newest on any (sc_faces_look's own are on 0). A camera in a
// sprig that canvas shares with another has the other's.
Look leaf_of(const State &s, uint64_t source, uint64_t scene) {
    Look best;
    if (scene) {
        auto it = s.leaves.find({source, scene});
        if (it != s.leaves.end() && it->second.time >= 0) best = {&it->second, scene};
    }
    for (auto it = s.leaves.lower_bound({source, 0}); it != s.leaves.end() && it->first.first == source; ++it) {
        const Leaf &leaf = it->second;
        const uint64_t own = it->first.second;
        if (leaf.time < 0 || (scene && own == scene)) continue;
        if (!scene) {
            if (!best.leaf || leaf.time > best.leaf->time) best = {&leaf, own};
            continue;
        }
        if (leaf.parent == own || (best.leaf && leaf.time < best.leaf->time + 0.5)) continue;
        float c[8] = {};
        if (up_to(s, scene, own, leaf.parent, c)) best = {&leaf, own};
    }
    return best;
}

}  // namespace

// How light the camera's room is, 0 to 1, from a few hundred points of its picture: those lighter than half of it, but
// for the lightest fifth. So a lamp or a screen in a dark room doesn't count as light, and deep skin or dark clothes
// filling a lit picture don't count as dark.
float room_light(const uint8_t *rgba, int width, int height, int stride) {
    constexpr int ACROSS = 24, DOWN = 14, COUNT = ACROSS * DOWN, FROM = COUNT / 2, TO = COUNT * 4 / 5;
    std::array<int, COUNT> lights;
    for (int i = 0; i < COUNT; ++i) {
        const uint8_t *p = rgba + size_t((2 * (i / ACROSS) + 1) * height / (2 * DOWN)) * stride +
                           size_t((2 * (i % ACROSS) + 1) * width / (2 * ACROSS)) * 4;
        lights[size_t(i)] = p[0] * 2 + p[1] * 5 + p[2];
    }
    std::sort(lights.begin(), lights.end());
    int sum = 0;
    for (int i = FROM; i < TO; ++i) sum += lights[size_t(i)];
    return static_cast<float>(sum) / (8.0f * 255.0f * (TO - FROM));
}

bool faces_active() { return g_active_until.load(std::memory_order_relaxed) > now_seconds(); }

void faces_place(uint64_t scene, uint64_t part, uint64_t parent, const std::array<float, 8> &corners) {
    State &s = state();
    std::lock_guard<std::mutex> hold(s.lock);
    if (std::find(s.live.begin(), s.live.end(), scene) == s.live.end()) return;
    if (s.places.size() > 256) s.places.clear();
    State::Place &p = s.places[{scene, part}];
    p.parent = parent;
    std::copy(corners.begin(), corners.end(), p.corners);
    p.at = now_seconds();
}

int faces_due(uint64_t source, uint64_t scene) {
    State &s = state();
    std::lock_guard<std::mutex> hold(s.lock);
    if (s.wants.empty() || std::find(s.live.begin(), s.live.end(), scene) == s.live.end()) return 0;
    const double now = now_seconds();
    const Want *w = want_for(s, source, now);
    if (!w) return 0;
    auto it = s.leaves.find({source, scene});
    if (it != s.leaves.end()) {
        if (it->second.waiting) return 0;
        if (now - it->second.offered < 1.0 / w->rate - 0.004) return 0;
    }
    return 480;  // the mesh follows faces either way: smaller copies shook more in dim rooms
}

void faces_offer(uint64_t source, uint64_t scene, uint64_t parent, const uint8_t *rgba, int width, int height,
                 int stride, const std::array<float, 8> &corners, double time) {
    if (!rgba || width < 16 || height < 16 || width > 4096 || height > 4096 || stride < width * 4) return;
    State &s = state();
    std::lock_guard<std::mutex> hold(s.lock);
    const double now = now_seconds();
    if (!want_for(s, source, now)) return;
    Leaf &leaf = s.leaves[{source, scene}];
    leaf.pixels.resize(size_t(width) * height * 4);
    for (int y = 0; y < height; ++y) {
        std::memcpy(leaf.pixels.data() + size_t(y) * width * 4, rgba + size_t(y) * stride, size_t(width) * 4);
    }
    leaf.width = width;
    leaf.height = height;
    leaf.pixels_time = time;
    const float light = room_light(rgba, width, height, stride);
    leaf.room = leaf.room < 0 ? light : leaf.room + (light - leaf.room) * 0.1f;  // (a flash on a screen behind: hardly)
    std::copy(corners.begin(), corners.end(), leaf.pixels_corners);
    leaf.pixels_parent = parent;
    leaf.waiting = true;
    leaf.offered = now;
    if (!s.running) {
        if (s.thread.joinable()) s.thread.join();
        s.running = true;
        s.thread = std::thread(thread_main);
    }
    s.wake.notify_one();
}

}  // namespace sc::face

using namespace sc::face;

extern "C" SC_API int sc_faces_want(uint64_t source, double seconds, int rate, int most, int detail) {
    return sc::guarded("sc_faces_want", [&]() -> int {
        State &s = state();
        std::lock_guard<std::mutex> hold(s.lock);
        const double now = now_seconds();
        // Wants that ran out are dropped, so an old one never widens a new one.
        for (auto it = s.wants.begin(); it != s.wants.end();)
            it = it->second.until <= now ? s.wants.erase(it) : std::next(it);
        Want &w = s.wants[source];
        const bool fresh = w.until <= now;
        w.until = std::max(w.until, now + std::clamp(seconds, 0.0, 60.0));
        rate = std::clamp(rate, 1, 30);
        most = std::clamp(most, 1, 8);
        w.rate = fresh ? rate : std::max(w.rate, rate);
        w.most = fresh ? most : std::max(w.most, most);
        w.detail = fresh ? detail != 0 : (w.detail || detail != 0);
        if (w.until > g_active_until.load()) g_active_until.store(w.until);
        return SC_OK;
    });
}

extern "C" SC_API int sc_faces_live(const uint64_t *scenes, int count) {
    return sc::guarded("sc_faces_live", [&]() -> int {
        if (count < 0 || (count > 0 && !scenes)) return sc::fail(SC_ERR_ARGUMENT, "sc_faces_live: no list");
        State &s = state();
        std::lock_guard<std::mutex> hold(s.lock);
        s.live.assign(scenes, scenes + std::min(count, 16));
        return SC_OK;
    });
}

extern "C" SC_API int sc_faces_where(uint64_t source, uint64_t scene, uint64_t *parent, float *corners) {
    return sc::guarded("sc_faces_where", [&]() -> int {
        State &s = state();
        std::lock_guard<std::mutex> hold(s.lock);
        const Look look = leaf_of(s, source, scene);
        if (!look.leaf) return 0;
        if (parent) *parent = look.leaf->parent;
        if (corners) std::memcpy(corners, look.leaf->corners, sizeof look.leaf->corners);
        // Up through the sprigs it sits in to the bloom itself: 2 when the corners are on the canvas.
        float c[8];
        std::memcpy(c, look.leaf->corners, sizeof c);
        if (!up_to(s, scene ? scene : look.scene, look.scene, look.leaf->parent, c)) return 1;
        if (corners) std::memcpy(corners, c, sizeof c);
        return 2;
    });
}

extern "C" SC_API int sc_faces_look(uint64_t source, const uint8_t *rgba, int width, int height, int stride,
                                    double time, int detail, sc_face *out, int max) {
    return sc::guarded("sc_faces_look", [&]() -> int {
        if (!rgba || width < 16 || height < 16 || stride < width * 4 || max < 0 || (max > 0 && !out)) {
            return sc::fail(SC_ERR_ARGUMENT, "sc_faces_look: no picture, or nowhere to put the faces");
        }
        State &s = state();
        std::unique_lock<std::mutex> lk(s.lock);
        Leaf &leaf = s.leaves[{source, 0}];
        if (!leaf.finder) leaf.finder = std::make_shared<Finder>();
        std::shared_ptr<Finder> finder = leaf.finder;
        lk.unlock();
        std::vector<Found> faces;
        if (!finder->look(rgba, width, height, stride, time, detail != 0, std::max(1, std::min(max, 8)), faces)) {
            return sc::fail(SC_ERR_INTERNAL, "sc_faces_look: the face models couldn't be made");
        }
        lk.lock();
        auto it = s.leaves.find({source, 0});
        if (it == s.leaves.end()) return 0;
        Leaf &l = it->second;
        l.faces = std::move(faces);
        l.time = time;
        update_motion(l);
        const int n = std::min(max, static_cast<int>(l.faces.size()));
        for (int i = 0; i < n; ++i) fill(l.faces[size_t(i)], l, out[i]);
        return n;
    });
}

extern "C" SC_API float sc_faces_room(uint64_t source) {
    State &s = state();
    std::lock_guard<std::mutex> hold(s.lock);
    const Leaf *leaf = leaf_of(s, source, 0).leaf;
    return leaf ? leaf->room : -1.0f;
}

extern "C" SC_API int sc_faces_get(uint64_t source, uint64_t scene, double max_age, sc_face *out, int max,
                                   double *time) {
    return sc::guarded("sc_faces_get", [&]() -> int {
        if (max < 0 || (max > 0 && !out)) return sc::fail(SC_ERR_ARGUMENT, "sc_faces_get: nowhere to put the faces");
        State &s = state();
        std::lock_guard<std::mutex> hold(s.lock);
        const double now = now_seconds();
        const Leaf *best = leaf_of(s, source, scene).leaf;
        if (best && now - best->time > max_age) best = nullptr;
        if (time) *time = best ? best->time : 0;
        if (!best) return 0;
        const int n = std::min(max, static_cast<int>(best->faces.size()));
        for (int i = 0; i < n; ++i) fill(best->faces[size_t(i)], *best, out[i]);
        return n;
    });
}

extern "C" SC_API int sc_faces_sources(double max_age, uint64_t *out, uint64_t *scenes, int max) {
    return sc::guarded("sc_faces_sources", [&]() -> int {
        if (max < 0 || (max > 0 && !out)) return sc::fail(SC_ERR_ARGUMENT, "sc_faces_sources: nowhere to put them");
        State &s = state();
        std::lock_guard<std::mutex> hold(s.lock);
        const double now = now_seconds();
        int n = 0;
        for (auto &[k, leaf] : s.leaves) {  // sorted by source, then canvas
            if (leaf.time < 0 || now - leaf.time > max_age || n >= max) continue;
            out[n] = k.first;
            if (scenes) scenes[n] = k.second;
            ++n;
        }
        for (auto &[k, leaf] : s.leaves) {  // then the canvases that show it in a sprig drawn for another
            if (leaf.time < 0 || now - leaf.time > max_age || leaf.parent == k.second) continue;
            for (uint64_t scene : s.live) {
                if (n >= max || scene == k.second || leaf_of(s, k.first, scene).leaf != &leaf) continue;
                out[n] = k.first;
                if (scenes) scenes[n] = scene;
                ++n;
            }
        }
        return n;
    });
}

extern "C" SC_API int sc_faces_mesh(uint64_t source, uint64_t scene, int index, float *out, int max) {
    return sc::guarded("sc_faces_mesh", [&]() -> int {
        if (max < 0 || (max > 0 && !out)) return sc::fail(SC_ERR_ARGUMENT, "sc_faces_mesh: nowhere to put it");
        State &s = state();
        std::lock_guard<std::mutex> hold(s.lock);
        const Leaf *best = leaf_of(s, source, scene).leaf;
        if (!best || index < 0 || index >= static_cast<int>(best->faces.size())) return 0;
        const std::vector<float> &m = best->faces[size_t(index)].mesh;
        const int n = std::min(max, static_cast<int>(m.size()));
        if (n > 0) std::memcpy(out, m.data(), sizeof(float) * size_t(n));
        return n;
    });
}

extern "C" SC_API double sc_faces_clock(void) { return now_seconds(); }

extern "C" SC_API int sc_faces_info(sc_faces_status *out) {
    return sc::guarded("sc_faces_info", [&]() -> int {
        if (!out) return sc::fail(SC_ERR_ARGUMENT, "sc_faces_info: nowhere to put it");
        State &s = state();
        std::lock_guard<std::mutex> hold(s.lock);
        out->running = s.running ? 1 : 0;
        out->ms = s.ms;
        out->looks_per_second = s.running ? s.looks_per_second : 0;
        return SC_OK;
    });
}

extern "C" SC_API int sc_faces_stop(void) {
    return sc::guarded("sc_faces_stop", [&]() -> int {
        State &s = state();
        std::thread ending;
        {
            std::lock_guard<std::mutex> hold(s.lock);
            s.wants.clear();
            s.places.clear();
            g_active_until.store(0);
            ++s.generation;
            ending.swap(s.thread);
            s.wake.notify_all();
        }
        if (ending.joinable()) ending.join();
        std::lock_guard<std::mutex> hold(s.lock);
        s.leaves.clear();
        s.running = false;
        std::lock_guard<std::mutex> models(g_models_lock);
        models_release();
        return SC_OK;
    });
}
