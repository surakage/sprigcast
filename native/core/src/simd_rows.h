// Next-level engine item 6 (a fast path for weak PCs): row work the CPU does for every picture, sixteen bytes at a
// time where the processor can (SSE2 on every x86-64 PC, NEON on Apple's chips), one at a time elsewhere. Written
// from the instruction sets' own documentation.
#pragma once

#include <cstddef>
#include <cstdint>
#include <cstdlib>

#if defined(__SSE2__) || defined(_M_X64) || (defined(_M_IX86_FP) && _M_IX86_FP >= 2)
#  include <emmintrin.h>
#  define SC_ROWS_SSE2 1
#elif defined(__ARM_NEON) || defined(__ARM_NEON__)
#  include <arm_neon.h>
#  define SC_ROWS_NEON 1
#endif

namespace sc {

// SPRIGCAST_NO_FAST_ROWS=1: the plain loops, one byte at a time.
inline bool fast_rows_on() {
    static const bool on = [] {
#ifdef _MSC_VER  // getenv is a C4996 warning there (an error in our build)
        char *off = nullptr;
        size_t n = 0;
        const bool said = _dupenv_s(&off, &n, "SPRIGCAST_NO_FAST_ROWS") == 0 && off && *off && *off != '0';
        std::free(off);
        return !said;
#else
        const char *off = std::getenv("SPRIGCAST_NO_FAST_ROWS");
        return !(off && *off && *off != '0');
#endif
    }();
    return on;
}

// NV12's chroma row (UVUV..., `count` pairs) split into a U row and a V row.
inline void split_uv(const uint8_t *from, uint8_t *u, uint8_t *v, int count) {
    int x = 0;
    if (fast_rows_on()) {
#if defined(SC_ROWS_SSE2)
        const __m128i low = _mm_set1_epi16(0x00FF);
        for (; x + 16 <= count; x += 16) {
            const __m128i a = _mm_loadu_si128(reinterpret_cast<const __m128i *>(from + 2 * x));
            const __m128i b = _mm_loadu_si128(reinterpret_cast<const __m128i *>(from + 2 * x + 16));
            const __m128i us = _mm_packus_epi16(_mm_and_si128(a, low), _mm_and_si128(b, low));
            const __m128i vs = _mm_packus_epi16(_mm_srli_epi16(a, 8), _mm_srli_epi16(b, 8));
            _mm_storeu_si128(reinterpret_cast<__m128i *>(u + x), us);
            _mm_storeu_si128(reinterpret_cast<__m128i *>(v + x), vs);
        }
#elif defined(SC_ROWS_NEON)
        for (; x + 16 <= count; x += 16) {
            const uint8x16x2_t pair = vld2q_u8(from + 2 * x);
            vst1q_u8(u + x, pair.val[0]);
            vst1q_u8(v + x, pair.val[1]);
        }
#endif
    }
    for (; x < count; ++x) {
        u[x] = from[2 * x];
        v[x] = from[2 * x + 1];
    }
}

#if defined(SC_ROWS_SSE2)
inline __m128i reversed_bytes(__m128i v) {  // sixteen bytes back to front (SSE2 has no byte shuffle)
    v = _mm_or_si128(_mm_slli_epi16(v, 8), _mm_srli_epi16(v, 8));
    v = _mm_shufflehi_epi16(_mm_shufflelo_epi16(v, _MM_SHUFFLE(0, 1, 2, 3)), _MM_SHUFFLE(0, 1, 2, 3));
    return _mm_shuffle_epi32(v, _MM_SHUFFLE(1, 0, 3, 2));
}
#endif

// A row of `count` one-byte values left to right, in place (a mirrored camera's Y, U or V).
inline void flip_bytes(uint8_t *row, int count) {
    int a = 0, b = count;  // still to do: a .. b - 1
    if (fast_rows_on()) {
#if defined(SC_ROWS_SSE2)
        for (; b - a >= 32; a += 16, b -= 16) {
            auto *left = reinterpret_cast<__m128i *>(row + a);
            auto *right = reinterpret_cast<__m128i *>(row + b - 16);
            const __m128i l = reversed_bytes(_mm_loadu_si128(left)), r = reversed_bytes(_mm_loadu_si128(right));
            _mm_storeu_si128(left, r);
            _mm_storeu_si128(right, l);
        }
#elif defined(SC_ROWS_NEON)
        for (; b - a >= 32; a += 16, b -= 16) {
            const uint8x16_t l = vrev64q_u8(vld1q_u8(row + a)), r = vrev64q_u8(vld1q_u8(row + b - 16));
            vst1q_u8(row + a, vextq_u8(r, r, 8));
            vst1q_u8(row + b - 16, vextq_u8(l, l, 8));
        }
#endif
    }
    for (--b; a < b; ++a, --b) {
        const uint8_t kept = row[a];
        row[a] = row[b];
        row[b] = kept;
    }
}

// The same for a row of `count` four-byte pixels (RGBA or BGRA).
inline void flip_pixels(uint8_t *row, int count) {
    int a = 0, b = count;
    if (fast_rows_on()) {
#if defined(SC_ROWS_SSE2)
        for (; b - a >= 8; a += 4, b -= 4) {
            auto *left = reinterpret_cast<__m128i *>(row + 4 * a);
            auto *right = reinterpret_cast<__m128i *>(row + 4 * (b - 4));
            const __m128i l = _mm_shuffle_epi32(_mm_loadu_si128(left), _MM_SHUFFLE(0, 1, 2, 3));
            const __m128i r = _mm_shuffle_epi32(_mm_loadu_si128(right), _MM_SHUFFLE(0, 1, 2, 3));
            _mm_storeu_si128(left, r);
            _mm_storeu_si128(right, l);
        }
#elif defined(SC_ROWS_NEON)
        for (; b - a >= 8; a += 4, b -= 4) {
            const uint32x4_t l = vrev64q_u32(vreinterpretq_u32_u8(vld1q_u8(row + 4 * a)));
            const uint32x4_t r = vrev64q_u32(vreinterpretq_u32_u8(vld1q_u8(row + 4 * (b - 4))));
            vst1q_u8(row + 4 * a, vreinterpretq_u8_u32(vextq_u32(r, r, 2)));
            vst1q_u8(row + 4 * (b - 4), vreinterpretq_u8_u32(vextq_u32(l, l, 2)));
        }
#endif
    }
    for (--b; a < b; ++a, --b) {
        for (int i = 0; i < 4; ++i) {
            const uint8_t kept = row[4 * a + i];
            row[4 * a + i] = row[4 * b + i];
            row[4 * b + i] = kept;
        }
    }
}

}  // namespace sc
