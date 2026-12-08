/**
 * Pretty-prints the output of a sabre monitor.
 *
 * The monitor prints one hex word per line, where each bit is the formula's verdict at one
 * timestep and the most significant bit is the earliest timestep. This tool prints one
 * '<timestep>:<verdict>' line per bit.
 */
#define _POSIX_C_SOURCE 200809L

#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const char *usage = "Usage: ppsabre <file> <word_size>\n"
                           "  file: sabre monitor output, or '-' for stdin\n"
                           "  word_size: 8, 16, 32, or 64 (as the monitor was compiled with)\n";

int main(int argc, char const *argv[]) {
    if (argc != 3) {
        fprintf(stderr, "%s", usage);
        return 1;
    }

    FILE *f = strcmp(argv[1], "-") == 0 ? stdin : fopen(argv[1], "r");
    if (f == NULL) {
        fprintf(stderr, "Error: could not open file %s\n", argv[1]);
        return 1;
    }

    int word_size = atoi(argv[2]);
    if (word_size != 8 && word_size != 16 && word_size != 32 && word_size != 64) {
        fprintf(stderr, "Error: word size must be 8, 16, 32, or 64\n");
        return 1;
    }

    uint64_t timestep = 0;
    unsigned long lineno = 0;
    char *line = NULL;
    size_t cap = 0;
    int status = 0;

    while (getline(&line, &cap, f) != -1) {
        lineno++;
        line[strcspn(line, "\r\n")] = '\0';
        if (line[0] == '\0') {
            continue;
        }

        char *end;
        uint64_t value = strtoull(line, &end, 16);
        if (end == line || *end != '\0' || strlen(line) > (size_t) word_size / 4) {
            fprintf(stderr, "Error: line %lu: expected a %d-bit hex word\n", lineno, word_size);
            status = 1;
            break;
        }

        for (int j = word_size - 1; j >= 0; j--) {
            printf("%" PRIu64 ":%u\n", timestep++, (unsigned) ((value >> j) & 1));
        }
    }

    free(line);
    if (f != stdin) {
        fclose(f);
    }
    return status;
}
