/*
 * SABRe monitor runtime.
 *
 * The code generator (codegen.py) copies this file into every generated monitor, after defining:
 *   SABRE_WORD_BITS   word size in bits: 8, 16, 32, or 64
 *   SABRE_RING_SIZE   number of words kept for each subformula (a power of two)
 *   SABRE_RAW_BYTES   (optional) read the trace as raw bytes instead of CSV
 *   SABRE_PROFILE     (optional) time each word
 *
 * Each subformula's values are kept in a ring buffer of SABRE_RING_SIZE words; bit b (counting from
 * the most significant bit) of word w holds the value at timestep w * SABRE_WORD_BITS + b.
 *
 * Finite-trace semantics: the trace length `end` (in timesteps) is known either from the monitor's
 * optional length argument or once it reaches the end of its input. After the end of input, the
 * monitor keeps computing words to flush the verdicts still pending. Each temporal operator reads
 * its operand as false (F, and the right-hand side of U) or true (G, and the right-hand side of R)
 * at every timestep >= `end`, so that a formula is evaluated over the remainder of the trace only.
 * While `end` is unknown it is NO_END and nothing is masked.
 */
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#ifdef SABRE_PROFILE
#include <sys/time.h>
#endif

#if SABRE_WORD_BITS == 8
typedef uint8_t word_t;
#define LOG_WORD_BITS 3
#elif SABRE_WORD_BITS == 16
typedef uint16_t word_t;
#define LOG_WORD_BITS 4
#elif SABRE_WORD_BITS == 32
typedef uint32_t word_t;
#define LOG_WORD_BITS 5
#elif SABRE_WORD_BITS == 64
typedef uint64_t word_t;
#define LOG_WORD_BITS 6
#else
#error "SABRE_WORD_BITS must be 8, 16, 32, or 64"
#endif

#define WORD_BITS SABRE_WORD_BITS
#define WORD_MASK (WORD_BITS - 1)
#define RING_SIZE SABRE_RING_SIZE

#define NO_END UINT64_MAX

/* A formula need not use every temporal operator. Gets rid of clang warning */
#define SABRE_OPERATOR static inline __attribute__((unused))

/* Print a word of verdicts as zero-padded hex, one word per line. */
static inline void print_word(word_t w)
{
    printf("%0*" PRIx64 "\n", WORD_BITS / 4, (uint64_t) w);
}

/* Mask of the bits of a word, starting at timestep `start`, that are before the trace end. */
static inline word_t valid_mask(int64_t start, uint64_t end)
{
    if (end == NO_END) {
        return (word_t) ~UINT64_C(0);
    }
    int64_t rem = (int64_t) end - start;
    if (rem >= WORD_BITS) {
        return (word_t) ~UINT64_C(0);
    }
    if (rem <= 0) {
        return 0;
    }
    return (word_t) (~UINT64_C(0) << (WORD_BITS - rem));
}

/*
 * Word `i` of the multi-word bit string `buf` (of `nbuf` words) shifted left by `s` bits, which may
 * be more than a word. Bits shifted in from past the end of `buf` are 0.
 */
static inline word_t shift_words(const word_t *buf, uint64_t nbuf, uint64_t i, uint64_t s)
{
    uint64_t q = s >> LOG_WORD_BITS, r = s & WORD_MASK;
    word_t hi = (i + q < nbuf) ? buf[i + q] : 0;
    if (r == 0) {
        return hi;
    }
    word_t lo = (i + q + 1 < nbuf) ? buf[i + q + 1] : 0;
    return (word_t) (((uint64_t) hi << r) | ((uint64_t) lo >> (WORD_BITS - r)));
}

/*
 * Word `k` of ring buffer `a`, shifted left by `lb` bits (pulling in bits from the following
 * words): the operand's values starting `lb` timesteps after the start of word `k`.
 */
static inline word_t load_shifted(const word_t *a, uint64_t k, uint64_t lb)
{
    uint64_t w = k + (lb >> LOG_WORD_BITS), r = lb & WORD_MASK;
    if (r == 0) {
        return a[w % RING_SIZE];
    }
    return (word_t) ((a[w % RING_SIZE] << r) | (a[(w + 1) % RING_SIZE] >> (WORD_BITS - r)));
}

/*
 * The temporal operators compute word `word - word_wpd` of their result from the words of their
 * operands, using `buf` (of `nbuf` words) as scratch space:
 *   1. Load the operands' words, shifted by the lower bound `lb`, into `buf`, masking the
 *      timesteps past the end of the trace.
 *   2. Combine windows of length 1, 2, 4, ... up to the largest power of two that fits in the
 *      interval's length ub - lb + 1, first by shifting within words, then by whole words.
 *   3. Combine with a final shift by the remaining length of the interval.
 */

/* F[lb,ub] a */
SABRE_OPERATOR word_t future(word_t *a, word_t *buf, uint64_t nbuf, uint64_t word, uint64_t word_wpd,
                              uint64_t lb, uint64_t ub, uint64_t end)
{
    uint64_t i, j;
    for (i = 0; i < nbuf; ++i) {
        buf[i] = load_shifted(a, word - word_wpd + i, lb);
        buf[i] &= valid_mask((int64_t) (word - word_wpd + i) * WORD_BITS + (int64_t) lb, end);
    }

    for (j = 1; j <= ((WORD_BITS / 2 < ((ub - lb + 1) >> 1)) ? WORD_BITS / 2 : (ub - lb + 1) >> 1); j <<= 1) {
        for (i = 0; i < nbuf - 1; ++i) {
            buf[i] |= (buf[i] << j) | (buf[i + 1] >> (WORD_BITS - j));
        }
        buf[i] |= buf[i] << j;
    }

    for (; j <= (ub - lb + 1) >> 1; j <<= 1) {
        for (i = 0; (i + (j >> LOG_WORD_BITS)) < nbuf; ++i) {
            buf[i] |= buf[i + (j >> LOG_WORD_BITS)];
        }
    }

    if (((ub - lb + 1) & (j - 1)) != 0) {
        uint64_t leftover_shift = (ub - lb + 1) & (j - 1);
        for (i = 0; i < nbuf; ++i) {
            buf[i] |= shift_words(buf, nbuf, i, leftover_shift);
        }
    }

    return buf[0];
}

/* G[lb,ub] a */
SABRE_OPERATOR word_t global(word_t *a, word_t *buf, uint64_t nbuf, uint64_t word, uint64_t word_wpd,
                              uint64_t lb, uint64_t ub, uint64_t end)
{
    uint64_t i, j;
    for (i = 0; i < nbuf; ++i) {
        buf[i] = load_shifted(a, word - word_wpd + i, lb);
        buf[i] |= ~valid_mask((int64_t) (word - word_wpd + i) * WORD_BITS + (int64_t) lb, end);
    }

    for (j = 1; j <= ((WORD_BITS / 2 < ((ub - lb + 1) >> 1)) ? WORD_BITS / 2 : (ub - lb + 1) >> 1); j <<= 1) {
        for (i = 0; i < nbuf - 1; ++i) {
            buf[i] &= (buf[i] << j) | (buf[i + 1] >> (WORD_BITS - j));
        }
        buf[i] &= buf[i] << j;
    }

    for (; j <= (ub - lb + 1) >> 1; j <<= 1) {
        for (i = 0; (i + (j >> LOG_WORD_BITS)) < nbuf; ++i) {
            buf[i] &= buf[i + (j >> LOG_WORD_BITS)];
        }
    }

    if (((ub - lb + 1) & (j - 1)) != 0) {
        uint64_t leftover_shift = (ub - lb + 1) & (j - 1);
        for (i = 0; i < nbuf; ++i) {
            buf[i] &= shift_words(buf, nbuf, i, leftover_shift);
        }
    }

    return buf[0];
}

/* a1 U[lb,ub] a2 */
SABRE_OPERATOR word_t until(word_t *a1, word_t *a2, word_t *buf1, word_t *buf2, uint64_t nbuf, uint64_t word,
                             uint64_t word_wpd, uint64_t lb, uint64_t ub, uint64_t end)
{
    uint64_t i, j;
    for (i = 0; i < nbuf; ++i) {
        buf1[i] = load_shifted(a1, word - word_wpd + i, lb);
        buf2[i] = load_shifted(a2, word - word_wpd + i, lb);
        buf2[i] &= valid_mask((int64_t) (word - word_wpd + i) * WORD_BITS + (int64_t) lb, end);
    }

    for (j = 1; j <= ((WORD_BITS / 2 < ((ub - lb + 1) >> 1)) ? WORD_BITS / 2 : (ub - lb + 1) >> 1); j <<= 1) {
        for (i = 0; i < nbuf - 1; ++i) {
            buf2[i] |= buf1[i] & ((buf2[i] << j) | (buf2[i + 1] >> (WORD_BITS - j)));
            buf1[i] &= (buf1[i] << j) | (buf1[i + 1] >> (WORD_BITS - j));
        }
        buf2[nbuf - 1] |= buf1[nbuf - 1] & (buf2[nbuf - 1] << j);
        buf1[nbuf - 1] &= buf1[nbuf - 1] << j;
    }

    for (; j <= (ub - lb + 1) >> 1; j <<= 1) {
        for (i = 0; (i + (j >> LOG_WORD_BITS)) < nbuf; ++i) {
            buf2[i] |= buf1[i] & buf2[i + (j >> LOG_WORD_BITS)];
            buf1[i] &= buf1[i + (j >> LOG_WORD_BITS)];
        }
    }

    if (((ub - lb + 1) & (j - 1)) != 0) {
        uint64_t leftover_shift = (ub - lb + 1) & (j - 1);
        for (i = 0; i < nbuf; ++i) {
            buf2[i] |= buf1[i] & shift_words(buf2, nbuf, i, leftover_shift);
            buf1[i] &= shift_words(buf1, nbuf, i, leftover_shift);
        }
    }

    return buf2[0];
}

/*
 * a1 R[lb,ub] a2, the dual of until: a1 R a2 = !(!a1 U !a2). This is until() with every value
 * complemented, so & and | swap and a2 reads as true (rather than false) past the end of the trace.
 */
SABRE_OPERATOR word_t release(word_t *a1, word_t *a2, word_t *buf1, word_t *buf2, uint64_t nbuf, uint64_t word,
                               uint64_t word_wpd, uint64_t lb, uint64_t ub, uint64_t end)
{
    uint64_t i, j;
    for (i = 0; i < nbuf; ++i) {
        buf1[i] = load_shifted(a1, word - word_wpd + i, lb);
        buf2[i] = load_shifted(a2, word - word_wpd + i, lb);
        buf2[i] |= ~valid_mask((int64_t) (word - word_wpd + i) * WORD_BITS + (int64_t) lb, end);
    }

    for (j = 1; j <= ((WORD_BITS / 2 < ((ub - lb + 1) >> 1)) ? WORD_BITS / 2 : (ub - lb + 1) >> 1); j <<= 1) {
        for (i = 0; i < nbuf - 1; ++i) {
            buf2[i] &= buf1[i] | ((buf2[i] << j) | (buf2[i + 1] >> (WORD_BITS - j)));
            buf1[i] |= (buf1[i] << j) | (buf1[i + 1] >> (WORD_BITS - j));
        }
        buf2[nbuf - 1] &= buf1[nbuf - 1] | (buf2[nbuf - 1] << j);
        buf1[nbuf - 1] |= buf1[nbuf - 1] << j;
    }

    for (; j <= (ub - lb + 1) >> 1; j <<= 1) {
        for (i = 0; (i + (j >> LOG_WORD_BITS)) < nbuf; ++i) {
            buf2[i] &= buf1[i] | buf2[i + (j >> LOG_WORD_BITS)];
            buf1[i] |= buf1[i + (j >> LOG_WORD_BITS)];
        }
    }

    if (((ub - lb + 1) & (j - 1)) != 0) {
        uint64_t leftover_shift = (ub - lb + 1) & (j - 1);
        for (i = 0; i < nbuf; ++i) {
            buf2[i] &= buf1[i] | shift_words(buf2, nbuf, i, leftover_shift);
            buf1[i] |= shift_words(buf1, nbuf, i, leftover_shift);
        }
    }

    return buf2[0];
}

#ifdef SABRE_RAW_BYTES
/* Read exactly `n` bytes, retrying short reads. Returns 0 on success, -1 on EOF or error. */
static int read_full(void *dst, size_t n)
{
    char *p = (char *) dst;
    while (n > 0) {
        ssize_t r = read(STDIN_FILENO, p, n);
        if (r <= 0) {
            return -1;
        }
        p += r;
        n -= (size_t) r;
    }
    return 0;
}
#endif
