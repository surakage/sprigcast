// The layers small models are made of, run on the processor: the face finder's (face_finder.cpp) and, on Macs and
// Linux, the person finder's (person_finder.cpp). Tensors are rows of pixels, each pixel's channels together. An Op
// has cin, cout, h, w, oh, ow, k, stride, pad_t and pad_l.
#pragma once

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstring>

#if defined(__SSE2__) || defined(_M_X64) || defined(_M_AMD64)
#include <emmintrin.h>
#elif defined(__ARM_NEON) || defined(__aarch64__)
#include <arm_neon.h>
#endif

namespace sc::net {

inline float half_to_float(uint16_t h) {
    const uint32_t sign = (h & 0x8000u) << 16;
    uint32_t exp = (h >> 10) & 0x1f, man = h & 0x3ffu, bits;
    if (exp == 0) {
        if (man == 0) {
            bits = sign;
        } else {  // subnormal
            exp = 127 - 15 + 1;
            while (!(man & 0x400u)) {
                man <<= 1;
                --exp;
            }
            bits = sign | (exp << 23) | ((man & 0x3ffu) << 13);
        }
    } else if (exp == 31) {
        bits = sign | 0x7f800000u | (man << 13);
    } else {
        bits = sign | ((exp - 15 + 127) << 23) | (man << 13);
    }
    float f;
    std::memcpy(&f, &bits, 4);
    return f;
}

// Four floats at once: SSE2 (every x64 processor) or NEON (every Apple silicon Mac), else plain C++.
#if defined(__SSE2__) || defined(_M_X64) || defined(_M_AMD64)
struct V4 {
    __m128 v;
    static V4 load(const float *p) { return {_mm_loadu_ps(p)}; }
    static V4 all(float x) { return {_mm_set1_ps(x)}; }
    void store(float *p) const { _mm_storeu_ps(p, v); }
    void add_mul(V4 a, V4 b) { v = _mm_add_ps(v, _mm_mul_ps(a.v, b.v)); }
    friend V4 operator+(V4 a, V4 b) { return {_mm_add_ps(a.v, b.v)}; }
    friend V4 operator*(V4 a, V4 b) { return {_mm_mul_ps(a.v, b.v)}; }
    static V4 least(V4 a, V4 b) { return {_mm_min_ps(a.v, b.v)}; }
    static V4 most(V4 a, V4 b) { return {_mm_max_ps(a.v, b.v)}; }
};
#elif defined(__ARM_NEON) || defined(__aarch64__)
struct V4 {
    float32x4_t v;
    static V4 load(const float *p) { return {vld1q_f32(p)}; }
    static V4 all(float x) { return {vdupq_n_f32(x)}; }
    void store(float *p) const { vst1q_f32(p, v); }
    void add_mul(V4 a, V4 b) { v = vmlaq_f32(v, a.v, b.v); }
    friend V4 operator+(V4 a, V4 b) { return {vaddq_f32(a.v, b.v)}; }
    friend V4 operator*(V4 a, V4 b) { return {vmulq_f32(a.v, b.v)}; }
    static V4 least(V4 a, V4 b) { return {vminq_f32(a.v, b.v)}; }
    static V4 most(V4 a, V4 b) { return {vmaxq_f32(a.v, b.v)}; }
};
#else
struct V4 {
    float v[4];
    static V4 load(const float *p) { return {{p[0], p[1], p[2], p[3]}}; }
    static V4 all(float x) { return {{x, x, x, x}}; }
    void store(float *p) const { for (int i = 0; i < 4; ++i) p[i] = v[i]; }
    void add_mul(V4 a, V4 b) { for (int i = 0; i < 4; ++i) v[i] += a.v[i] * b.v[i]; }
    friend V4 operator+(V4 a, V4 b) { for (int i = 0; i < 4; ++i) a.v[i] += b.v[i]; return a; }
    friend V4 operator*(V4 a, V4 b) { for (int i = 0; i < 4; ++i) a.v[i] *= b.v[i]; return a; }
    static V4 least(V4 a, V4 b) { for (int i = 0; i < 4; ++i) a.v[i] = a.v[i] < b.v[i] ? a.v[i] : b.v[i]; return a; }
    static V4 most(V4 a, V4 b) { for (int i = 0; i < 4; ++i) a.v[i] = a.v[i] > b.v[i] ? a.v[i] : b.v[i]; return a; }
};
#endif

// out (oh x ow x cout) = conv(in) + bias. Weights [ky][kx][cin][cout], so eight outputs are summed at once. The same
// sums in the same order either way.
template <class Op>
void conv(const Op &op, const float *in, float *out, const float *w, const float *bias) {
    const int cin = op.cin, cout = op.cout, k = op.k, s = op.stride;
    for (int oy = 0; oy < op.oh; ++oy) {
        const int iy0 = oy * s - op.pad_t, ky0 = std::max(0, -iy0), ky1 = std::min(k, op.h - iy0);
        for (int ox = 0; ox < op.ow; ++ox) {
            const int ix0 = ox * s - op.pad_l, kx0 = std::max(0, -ix0), kx1 = std::min(k, op.w - ix0);
            float *o = out + (size_t(oy) * op.ow + ox) * cout;
            const int many = (kx1 - kx0) * cin;  // a row of the picture under the filter, its channels in a line
            auto each_row = [&](auto &&add) {
                for (int ky = ky0; ky < ky1; ++ky) {
                    add(in + (size_t(iy0 + ky) * op.w + size_t(ix0 + kx0)) * cin,
                        w + (size_t(ky) * k + kx0) * cin * cout);
                }
            };
            int co = 0;
            for (; co + 8 <= cout; co += 8) {
                V4 a = V4::load(bias + co), b = V4::load(bias + co + 4);
                each_row([&](const float *px, const float *wk) {
                    for (int i = 0; i < many; ++i, wk += cout) {
                        const V4 v = V4::all(px[i]);
                        a.add_mul(v, V4::load(wk + co));
                        b.add_mul(v, V4::load(wk + co + 4));
                    }
                });
                a.store(o + co);
                b.store(o + co + 4);
            }
            for (; co < cout; ++co) {
                float sum = bias[co];
                each_row([&](const float *px, const float *wk) {
                    for (int i = 0; i < many; ++i, wk += cout) sum += px[i] * wk[co];
                });
                o[co] = sum;
            }
        }
    }
}

// 1x1, stride 1: most of these models' work. Blocks of 4 pixels x 8 output channels are summed in 8 registers,
// each weight row read once per block.
inline void conv1x1_block8(const float *const in[4], int cin, const float *w, int cout, int co, const float *bias,
                    float *const o[4], int pixels) {
    V4 acc[4][2];
    for (int p = 0; p < 4; ++p) {
        acc[p][0] = V4::load(bias + co);
        acc[p][1] = V4::load(bias + co + 4);
    }
    for (int ci = 0; ci < cin; ++ci) {
        const float *wr = w + size_t(ci) * cout + co;
        const V4 w0 = V4::load(wr), w1 = V4::load(wr + 4);
        for (int p = 0; p < 4; ++p) {
            const V4 a = V4::all(in[p][ci]);
            acc[p][0].add_mul(a, w0);
            acc[p][1].add_mul(a, w1);
        }
    }
    for (int p = 0; p < pixels; ++p) {
        acc[p][0].store(o[p] + co);
        acc[p][1].store(o[p] + co + 4);
    }
}

inline void conv1x1_block4(const float *const in[4], int cin, const float *w, int cout, int co, const float *bias,
                    float *const o[4], int pixels) {
    V4 acc[4];
    for (int p = 0; p < 4; ++p) acc[p] = V4::load(bias + co);
    for (int ci = 0; ci < cin; ++ci) {
        const V4 w0 = V4::load(w + size_t(ci) * cout + co);
        for (int p = 0; p < 4; ++p) acc[p].add_mul(V4::all(in[p][ci]), w0);
    }
    for (int p = 0; p < pixels; ++p) acc[p].store(o[p] + co);
}

inline void conv1x1_block1(const float *const in[4], int cin, const float *w, int cout, int co, const float *bias,
                    float *const o[4], int pixels) {
    float acc[4] = {bias[co], bias[co], bias[co], bias[co]};
    for (int ci = 0; ci < cin; ++ci) {
        const float wv = w[size_t(ci) * cout + co];
        for (int p = 0; p < 4; ++p) acc[p] += in[p][ci] * wv;
    }
    for (int p = 0; p < pixels; ++p) o[p][co] = acc[p];
}

template <class Op>
void conv1x1(const Op &op, const float *in, float *out, const float *w, const float *bias) {
    const int cin = op.cin, cout = op.cout;
    const size_t n = size_t(op.h) * op.w;
    for (size_t p = 0; p < n; p += 4) {
        const int pixels = static_cast<int>(std::min<size_t>(4, n - p));
        const float *rows[4];
        float *outs[4];
        for (int i = 0; i < 4; ++i) {
            const size_t q = p + size_t(std::min(i, pixels - 1));  // a short last block repeats its last pixel
            rows[i] = in + q * cin;
            outs[i] = out + q * cout;
        }
        int co = 0;
        for (; co + 8 <= cout; co += 8) conv1x1_block8(rows, cin, w, cout, co, bias, outs, pixels);
        for (; co + 4 <= cout; co += 4) conv1x1_block4(rows, cin, w, cout, co, bias, outs, pixels);
        for (; co < cout; ++co) conv1x1_block1(rows, cin, w, cout, co, bias, outs, pixels);
    }
}

// A filter per channel (weights [ky][kx][channel]), four channels at once. Same sums in the same order either way.
template <class Op>
void dwconv(const Op &op, const float *in, float *out, const float *w, const float *bias) {
    const int c = op.cin, k = op.k, s = op.stride;
    for (int oy = 0; oy < op.oh; ++oy) {
        const int iy0 = oy * s - op.pad_t, ky0 = std::max(0, -iy0), ky1 = std::min(k, op.h - iy0);
        for (int ox = 0; ox < op.ow; ++ox) {
            const int ix0 = ox * s - op.pad_l, kx0 = std::max(0, -ix0), kx1 = std::min(k, op.w - ix0);
            float *o = out + (size_t(oy) * op.ow + ox) * c;
            int ch = 0;
            for (; ch + 4 <= c; ch += 4) {
                V4 sum = V4::load(bias + ch);
                for (int ky = ky0; ky < ky1; ++ky) {
                    const float *px = in + (size_t(iy0 + ky) * op.w + size_t(ix0 + kx0)) * c + ch;
                    const float *wk = w + (size_t(ky) * k + kx0) * c + ch;
                    for (int kx = kx0; kx < kx1; ++kx, px += c, wk += c) sum.add_mul(V4::load(px), V4::load(wk));
                }
                sum.store(o + ch);
            }
            for (; ch < c; ++ch) {
                float sum = bias[ch];
                for (int ky = ky0; ky < ky1; ++ky) {
                    for (int kx = kx0; kx < kx1; ++kx) {
                        sum += in[(size_t(iy0 + ky) * op.w + size_t(ix0 + kx)) * c + ch] *
                               w[(size_t(ky) * k + kx) * c + ch];
                    }
                }
                o[ch] = sum;
            }
        }
    }
}

}  // namespace sc::net
