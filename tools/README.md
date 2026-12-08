# Tools

Standalone C utilities for converting traces into SABRe's raw bytes input format and for reading
monitor output. See the [top-level README](../README.md#trace-formats) for a description of the
CSV and raw bytes trace formats.

| Tool                       | Input                         | Output                              |
|----------------------------|-------------------------------|-------------------------------------|
| [`csv2raw`](csv2raw.c)     | CSV trace                     | Raw bytes trace                     |
| [`ts2raw`](ts2raw.c)       | Event-timestamped trace       | Raw bytes trace                     |
| [`ppsabre`](ppsabre.c)     | SABRe monitor output          | One `<timestep>:<verdict>` per line |

All tools write to stdout, and read from stdin when the file is `-`.

The `word_size` argument is 8, 16, 32, or 64. It must match the `--word-size` the monitor was
compiled with (default 8). The `nsigs` argument is the number of signals in the trace and must
match the number of signals the monitor expects.

## Building

Each tool is a single C file with no dependencies:

    $ cc -O2 -o csv2raw tools/csv2raw.c
    $ cc -O2 -o ts2raw tools/ts2raw.c
    $ cc -O2 -o ppsabre tools/ppsabre.c

## csv2raw

    csv2raw <file> <word_size> <nsigs>

Converts a CSV trace (one line per timestep, one comma-separated `0`/`1` value per signal) to the
raw bytes format. Use it with a monitor compiled with `--raw-bytes`:

    $ ./compile.sh example/spec.mltl monitor --raw-bytes
    $ ./csv2raw example/trace.csv 8 2 > trace.raw
    $ ./monitor < trace.raw

- If the trace doesn't fill the last word, the word is padded by repeating the last timestep's
  values, so the output always covers whole words.
- Signal words are written in native byte order, so a raw trace is only portable between machines
  with the same endianness.
- Malformed lines and signal counts other than `nsigs` are reported with their line number, and
  conversion stops.

## ts2raw

    ts2raw <file> <word_size> <nsigs>

Converts an event-timestamped trace to the raw bytes format. Each line has the form

    @<timestamp>:<signal1>,<signal2>,...,<signalN>

with timestamps strictly increasing and each signal `0` or `1`. For example:

    @0:0,1,0
    @3:0,1,0
    @4:1,0,1

- A timestamp missing from the file repeats the values of the previous event. Before the first
  event, all signals are 0.
- The trace ends at the last event. If that doesn't fill the last word, the word is padded by
  repeating the last event's values, so the output always covers whole words. To extend a trace
  past its last change, add a final event at the last timestep you want.
- Signal words are written in native byte order, as with `csv2raw`.
- Malformed lines, signal counts other than `nsigs`, and timestamps that don't increase are
  reported with their line number, and conversion stops.

## ppsabre

    ppsabre <file> <word_size>

Pretty-prints SABRe monitor output. The monitor prints one hex word per line, where each bit is
the formula's verdict at one timestep and the most significant bit is the earliest timestep.
`ppsabre` prints one `<timestep>:<verdict>` line per bit:

    $ ./monitor < example/trace.csv | ./ppsabre - 8
    0:1
    1:1
    ...
    9:1
    10:0
    ...
