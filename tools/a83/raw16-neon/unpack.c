#include <arm_neon.h>
#include <stdint.h>

static inline uint16x8_t eight(const uint8_t *src) {
    const uint8x16_t index = {0, 1, 1, 2, 2, 3, 3, 4, 5, 6, 6, 7, 7, 8, 8, 9};
    const int16x8_t shift = {0, -2, -4, -6, 0, -2, -4, -6};
    uint16x8_t windows = vreinterpretq_u16_u8(vqtbl1q_u8(vld1q_u8(src), index));
    return vandq_u16(vshlq_u16(windows, shift), vdupq_n_u16(1023));
}

void neon_unpack(const uint8_t *src, uint16_t *dst) {
    for (unsigned y = 0; y < 3136; ++y) {
        const uint8_t *in = src + y * 5280;
        uint16_t *out = dst + y * 4224;
        for (unsigned x = 0; x < 4216; x += 8, in += 10) {
            vst1q_u16(out + x, eight(in));
        }
        // The final 10-byte pair must not load beyond the end of the row.
        for (unsigned group = 0; group < 2; ++group, in += 5) {
            uint64_t bits = (uint64_t)in[0] | (uint64_t)in[1] << 8 |
                (uint64_t)in[2] << 16 | (uint64_t)in[3] << 24 | (uint64_t)in[4] << 32;
            for (unsigned i = 0; i < 4; ++i)
                out[4216 + 4 * group + i] = (bits >> (10 * i)) & 1023;
        }
    }
}
