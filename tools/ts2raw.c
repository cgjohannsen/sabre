/**
 * Converts an event-timestamped trace file to the raw bytes format digestible by sabre.
 *
 * The event-timestamped trace file has one event per line, in the format
 *   @<timestamp>:<signal1>,<signal2>,...,<signalN>
 * where 'timestamp' is strictly increasing from line to line. For example:
 *   @0:0,1,0
 *   @3:0,1,0
 *   @4:1,0,1
 * A missing timestamp takes the signal values of the previous event (all signals are 0 before
 * the first event). The trace ends at the last event's timestamp; if that does not complete a
 * word, the last word is padded by repeating the last event's values.
 *
 * Output is written to stdout as, for each word of 'word_size' timesteps, one word per signal in
 * signal order. The earliest timestep of a word is its most significant bit, and words are
 * written in native byte order.
 */
#define _POSIX_C_SOURCE 200809L

#include <errno.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const char *usage = "Usage: ts2raw <file> <word_size> <nsigs>\n"
                           "  file: event-timestamped trace, or '-' for stdin\n"
                           "  word_size: 8, 16, 32, or 64\n";

static int word_size;
static int nsigs;
static uint64_t *words;  // in-progress word for each signal
static uint8_t *values;  // current value of each signal
static int nbits = 0;    // number of timesteps in the in-progress words

static int write_word(uint64_t w) {
    size_t n;
    switch (word_size) {
        case 8:  { uint8_t v = (uint8_t) w;   n = fwrite(&v, sizeof(v), 1, stdout); break; }
        case 16: { uint16_t v = (uint16_t) w; n = fwrite(&v, sizeof(v), 1, stdout); break; }
        case 32: { uint32_t v = (uint32_t) w; n = fwrite(&v, sizeof(v), 1, stdout); break; }
        default: { uint64_t v = w;            n = fwrite(&v, sizeof(v), 1, stdout); break; }
    }
    return n == 1 ? 0 : -1;
}

// Append one timestep with the current signal values, writing out the words once full.
static int push_timestep(void) {
    for (int i = 0; i < nsigs; i++) {
        words[i] = (words[i] << 1) | values[i];
    }
    if (++nbits < word_size) {
        return 0;
    }
    for (int i = 0; i < nsigs; i++) {
        if (write_word(words[i]) != 0) {
            return -1;
        }
        words[i] = 0;
    }
    nbits = 0;
    return 0;
}

int main(int argc, char const *argv[]) {
    if (argc != 4) {
        fprintf(stderr, "%s", usage);
        return 1;
    }

    FILE *f = strcmp(argv[1], "-") == 0 ? stdin : fopen(argv[1], "r");
    if (f == NULL) {
        fprintf(stderr, "Error: could not open file %s\n", argv[1]);
        return 1;
    }

    word_size = atoi(argv[2]);
    if (word_size != 8 && word_size != 16 && word_size != 32 && word_size != 64) {
        fprintf(stderr, "Error: word size must be 8, 16, 32, or 64\n");
        return 1;
    }

    nsigs = atoi(argv[3]);
    if (nsigs <= 0) {
        fprintf(stderr, "Error: number of signals must be greater than 0\n");
        return 1;
    }

    words = calloc(nsigs, sizeof(uint64_t));
    values = calloc(nsigs, sizeof(uint8_t));
    if (words == NULL || values == NULL) {
        fprintf(stderr, "Error: out of memory\n");
        return 1;
    }

    uint64_t next_ts = 0;  // first timestep not yet output
    int seen_event = 0;
    unsigned long lineno = 0;
    char *line = NULL;
    size_t cap = 0;
    int status = 0;

    while (getline(&line, &cap, f) != -1) {
        lineno++;
        char *p = line;
        p[strcspn(p, "\r\n")] = '\0';
        if (*p == '\0') {
            continue;
        }

        if (*p != '@') {
            fprintf(stderr, "Error: line %lu: expected '@<timestamp>:'\n", lineno);
            status = 1;
            break;
        }
        char *end;
        errno = 0;
        uint64_t ts = strtoull(p + 1, &end, 10);
        if (end == p + 1 || *end != ':' || errno != 0) {
            fprintf(stderr, "Error: line %lu: invalid timestamp\n", lineno);
            status = 1;
            break;
        }
        if (seen_event && ts < next_ts) {
            fprintf(stderr, "Error: line %lu: timestamp %" PRIu64 " is not increasing\n", lineno,
                    ts);
            status = 1;
            break;
        }
        p = end + 1;

        // Fill the timesteps since the previous event with the previous values.
        for (; next_ts < ts; next_ts++) {
            if (push_timestep() != 0) {
                fprintf(stderr, "Error: failed to write output\n");
                status = 1;
                goto done;
            }
        }

        for (int i = 0; i < nsigs; i++) {
            if ((*p != '0' && *p != '1') || p[1] != (i == nsigs - 1 ? '\0' : ',')) {
                fprintf(stderr, "Error: line %lu: expected %d comma-separated 0/1 values\n",
                        lineno, nsigs);
                status = 1;
                goto done;
            }
            values[i] = (uint8_t) (*p - '0');
            p += 2;
        }

        if (push_timestep() != 0) {
            fprintf(stderr, "Error: failed to write output\n");
            status = 1;
            break;
        }
        next_ts = ts + 1;
        seen_event = 1;
    }

    // Pad the last word by holding the last values.
    while (status == 0 && nbits != 0) {
        if (push_timestep() != 0) {
            fprintf(stderr, "Error: failed to write output\n");
            status = 1;
        }
    }

done:
    if (fflush(stdout) != 0 && status == 0) {
        fprintf(stderr, "Error: failed to write output\n");
        status = 1;
    }
    free(line);
    free(words);
    free(values);
    if (f != stdin) {
        fclose(f);
    }
    return status;
}
