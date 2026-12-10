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

}  // namespace sc
