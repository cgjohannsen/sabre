#!/bin/bash

# Compile a SABRe monitor from a specification and run it over a trace.
# Usage: ./monitor.sh <spec_file> <trace_file> [options]

set -euo pipefail

usage() {
    cat <<EOF
Usage: $0 <spec_file> <trace_file> [options]

Compiles a SABRe monitor for spec_file, runs it over trace_file, and prints the formula's verdict
at each timestep.

Arguments:
  spec_file        Specification file (.c2po or .mltl)
  trace_file       Trace file in CSV, event-timestamped, or raw bytes format, or '-' for stdin
                   (stdin requires --format)

Options:
  -h, --help       Show this help message and exit
  --format <f>     Trace format: csv, ts (event-timestamped), or raw (raw bytes)
                   (default: inferred from the file extension (.csv, .ts, .raw/.bin) or contents)
  --raw-output     Print the monitor's output words (one hex word per line) instead of one
                   '<timestep>:<verdict>' line per timestep
  --word-size <b>  Word size (8, 16, 32, or 64) (default: 64). For raw traces, this must match the
                   word size the trace was written with.
  --nsigs <n>      Number of signals in the trace (default: the number of columns for csv and ts
                   traces, or the number of signals in the spec for raw traces)
  --length <n>     Length of a raw trace in timesteps, if it was padded to a whole number of
                   words (default: the whole trace)
  --decompose      Decompose temporal operators into power-of-two-sized intervals
  --cc <compiler>  C compiler to use (default: gcc)

Trace formats are described in README.md and tools/README.md.

Examples:
  $0 example/spec.mltl example/trace.csv
  $0 example/spec.mltl trace.ts --word-size 32
  $0 example/spec.mltl trace.raw --word-size 64 --raw-output
EOF
    exit "${1:-1}"
}

error() {
    echo "Error: $*" >&2
    exit 1
}

SPEC_FILE=""
TRACE_FILE=""
FORMAT=""
RAW_OUTPUT=false
WORD_SIZE=64
NSIGS=""
LENGTH=""
DECOMPOSE=false
CC="gcc"

while [[ $# -gt 0 ]]; do
    case $1 in
        -h|--help) usage 0 ;;
        --format)
            [ $# -ge 2 ] || error "--format requires an argument"
            FORMAT="$2"; shift 2 ;;
        --raw-output) RAW_OUTPUT=true; shift ;;
        --word-size)
            [ $# -ge 2 ] || error "--word-size requires an argument"
            WORD_SIZE="$2"; shift 2 ;;
        --nsigs)
            [ $# -ge 2 ] || error "--nsigs requires an argument"
            NSIGS="$2"; shift 2 ;;
        --length)
            [ $# -ge 2 ] || error "--length requires an argument"
            LENGTH="$2"; shift 2 ;;
        --decompose) DECOMPOSE=true; shift ;;
        --cc)
            [ $# -ge 2 ] || error "--cc requires an argument"
            CC="$2"; shift 2 ;;
        -?*) error "unknown option '$1' (see --help)" ;;
        *)
            if [ -z "$SPEC_FILE" ]; then
                SPEC_FILE="$1"
            elif [ -z "$TRACE_FILE" ]; then
                TRACE_FILE="$1"
            else
                error "too many arguments (see --help)"
            fi
            shift ;;
    esac
done

[ -n "$SPEC_FILE" ] && [ -n "$TRACE_FILE" ] || { echo "Error: missing required arguments" >&2; echo >&2; usage >&2; }
[ -f "$SPEC_FILE" ] || error "specification file '$SPEC_FILE' does not exist"
[[ "$WORD_SIZE" =~ ^(8|16|32|64)$ ]] || error "word size must be 8, 16, 32, or 64"
[ -z "$NSIGS" ] || [[ "$NSIGS" =~ ^[1-9][0-9]*$ ]] || error "--nsigs must be a positive integer"
[ -z "$LENGTH" ] || [[ "$LENGTH" =~ ^[0-9]+$ ]] || error "--length must be a non-negative integer"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT

# Read the trace into the work directory so stdin can be inspected and used like a file.
TRACE="$WORK_DIR/trace"
if [ "$TRACE_FILE" = "-" ]; then
    [ -n "$FORMAT" ] || error "--format is required when reading the trace from stdin"
    cat > "$TRACE"
else
    [ -f "$TRACE_FILE" ] || error "trace file '$TRACE_FILE' does not exist"
    cp "$TRACE_FILE" "$TRACE"
fi

# First non-empty line of a text trace, with any trailing CR removed.
first_line() {
    grep -m 1 -v '^[[:space:]]*$' "$TRACE" | tr -d '\r' || true
}

if [ -z "$FORMAT" ]; then
    case "$TRACE_FILE" in
        *.csv) FORMAT=csv ;;
        *.ts) FORMAT=ts ;;
        *.raw|*.bin) FORMAT=raw ;;
        *)
            LINE="$(first_line)"
            if [[ "$LINE" =~ ^@ ]]; then
                FORMAT=ts
            elif [[ "$LINE" =~ ^[01](,[01])*$ ]]; then
                FORMAT=csv
            else
                error "could not infer the format of '$TRACE_FILE'; use --format"
            fi ;;
    esac
fi

# Number of columns in a text trace, from its first non-empty line.
case "$FORMAT" in
    csv) TRACE_NSIGS=$(first_line | awk -F, '{print NF}') ;;
    ts) TRACE_NSIGS=$(first_line | sed 's/^[^:]*://' | awk -F, '{print NF}') ;;
    raw) TRACE_NSIGS="" ;;
    *) error "unknown format '$FORMAT' (expected csv, ts, or raw)" ;;
esac
if [ "$FORMAT" != raw ] && [ -n "$LENGTH" ]; then
    error "--length only applies to raw traces"
fi
if [ "$FORMAT" != raw ] && [ -z "$TRACE_NSIGS" ]; then
    error "trace '$TRACE_FILE' is empty"
fi
if [ -n "$NSIGS" ] && [ -n "$TRACE_NSIGS" ] && [ "$NSIGS" != "$TRACE_NSIGS" ]; then
    error "--nsigs is $NSIGS but the trace has $TRACE_NSIGS columns"
fi

# Compile the monitor (with raw bytes input) and return the number of signals it reads.
compile_monitor() {
    local args=("$SPEC_FILE" "$WORK_DIR/monitor" --word-size "$WORD_SIZE" --raw-bytes
                --cc "$CC" --keep-c)
    [ -z "${1:-}" ] || args+=(--nsigs "$1")
    [ "$DECOMPOSE" = false ] || args+=(--decompose)
    # Only show compiler output if compilation fails; stdout is reserved for the verdicts.
    if ! bash "$SCRIPT_DIR/compile.sh" "${args[@]}" > "$WORK_DIR/compile.log" 2>&1; then
        cat "$WORK_DIR/compile.log" >&2
        error "failed to compile the monitor"
    fi
    sed -n 's/^ *word_t atomics\[\([0-9]*\)\].*/\1/p' "$WORK_DIR/monitor.c" | head -n 1
}

SPEC_NSIGS="$(compile_monitor "")"
[ -n "$SPEC_NSIGS" ] || error "could not determine the number of signals the monitor reads"

NSIGS="${NSIGS:-${TRACE_NSIGS:-$SPEC_NSIGS}}"
if [ "$NSIGS" -lt "$SPEC_NSIGS" ]; then
    error "the spec uses $SPEC_NSIGS signals but the trace has $NSIGS"
elif [ "$NSIGS" -gt "$SPEC_NSIGS" ]; then
    compile_monitor "$NSIGS" > /dev/null
fi

# Build the trace tools.
for tool in csv2raw ts2raw ppsabre; do
    "$CC" -O2 -o "$WORK_DIR/$tool" "$SCRIPT_DIR/tools/$tool.c" >&2 \
        || error "failed to compile tools/$tool.c"
done

# Convert the trace to raw bytes and find its length in timesteps. The raw trace always covers
# whole words, so the monitor is given the length to evaluate formulas up to the true end of the
# trace, and verdicts past the end are dropped from the pretty-printed output.
RAW="$WORK_DIR/trace.raw"
case "$FORMAT" in
    csv)
        "$WORK_DIR/csv2raw" "$TRACE" "$WORD_SIZE" "$NSIGS" > "$RAW"
        LENGTH=$(grep -c -v '^[[:space:]]*$' "$TRACE" || true) ;;
    ts)
        "$WORK_DIR/ts2raw" "$TRACE" "$WORD_SIZE" "$NSIGS" > "$RAW"
        LENGTH=$(awk -F'[@:]' 'NF > 1 { t = $2 } END { print t + 1 }' "$TRACE") ;;
    raw)
        RAW="$TRACE"
        WORD_BYTES=$(( NSIGS * WORD_SIZE / 8 ))
        SIZE=$(wc -c < "$RAW")
        [ $(( SIZE % WORD_BYTES )) -eq 0 ] || echo "Warning: raw trace size ($SIZE bytes) is not a multiple of $NSIGS signals x $WORD_SIZE bits; the trailing bytes are ignored" >&2
        FULL_LENGTH=$(( SIZE / WORD_BYTES * WORD_SIZE ))
        if [ -z "$LENGTH" ]; then
            LENGTH=$FULL_LENGTH
        elif [ "$LENGTH" -gt "$FULL_LENGTH" ]; then
            error "--length is $LENGTH but the raw trace has only $FULL_LENGTH timesteps"
        fi ;;
esac

if [ "$RAW_OUTPUT" = true ]; then
    "$WORK_DIR/monitor" "$LENGTH" < "$RAW"
else
    "$WORK_DIR/monitor" "$LENGTH" < "$RAW" | "$WORK_DIR/ppsabre" - "$WORD_SIZE" \
        | awk -v n="$LENGTH" 'NR <= n'
fi
