import subprocess
import os
import pathlib
import argparse
import sys
import statistics
import tempfile

from gen_trace import DENSITIES

R2U2_RUST_DIR = "../../r2u2/monitors/rust/r2u2_cli/"
R2U2_RUST = "../../r2u2/monitors/rust/r2u2_cli/target/release/r2u2_cli"
R2U2_RUST_CONFIG = "../../r2u2/monitors/rust/r2u2_cli/.cargo/config.toml"
R2U2_C_DIR = "../../r2u2/monitors/c/"
R2U2_C = "../../r2u2/monitors/c/build/r2u2"
R2U2_C_BOUNDS = "../../r2u2/monitors/c/src/internals/bounds.h"
# c2po comes from the r2u2 submodule (override with the C2PO environment variable); SABRe code
# generation and Hydra output come from the c2po_sabre plugin in this repository.
# The submodule tracks r2u2's 'develop' branch, the only branch with c2po plugin support.
# TODO: Switch the submodule to r2u2's 'main' branch once 'develop' is merged.
C2PO = os.environ.get("C2PO", "../deps/r2u2/compiler/c2po.py")
C2PO_SABRE_PLUGIN = "../c2po_sabre"
HYDRA = "../../hydra/hydra"
HYDRA_FILE = "hydra.mtl"
HYDRA_TRACE = "traces/hydra.log"
HYDRA_OUTPUT = "traces/hydra_output.log"
R2U2_OUTPUT = "traces/r2u2_output.log"
SABRE_OUTPUT = "traces/sabre_output.log"
SABRE_OUTPUT_DECOMPOSED = "traces/sabre_output_decomposed.log"
SABRE_OUTPUT_RAW = "traces/sabre_output_raw.log"
TRACE_DIR = "traces/"
R2U2_TRACE = "traces/r2u2.csv"
SPEC_BIN = "spec.bin"
SPEC_FILE = "spec.mltl"
TIME = "gtime" if sys.platform == "darwin" else "/usr/bin/time"
CC = "gcc"
SABRE_FILE = "sabre.c"
SABRE_BIN = "sabre"
SABRE_FILE_DECOMPOSED = "sabre_decomposed.c"
SABRE_BIN_DECOMPOSED = "sabre_decomposed"
SABRE_FILE_RAW = "sabre_raw.c"
SABRE_BIN_RAW = "sabre_raw"
SABRE_RAW_TRACE = "traces/raw_sabre.txt"
OUTPUT_DIR = "results/"
PATTERN_OUTPUT_DIR = "results/pattern"
FUTURE_OUTPUT_DIR = "results/future"
SABRE_DEFAULT_WORD_SIZE = 64
COMPARE_OUTPUT_SCRIPT = "analysis/compare_output.py"

def run_c2po_script(lines: list[str]) -> subprocess.CompletedProcess:
    """Run c2po commands (one per line) with the c2po_sabre plugin loaded. Paths in `lines` must be
    absolute, since c2po resolves script paths relative to the script file."""
    with tempfile.NamedTemporaryFile("w", suffix=".cmd") as script:
        script.write("\n".join(lines) + "\n")
        script.flush()
        proc = subprocess.run(
            ["python3", C2PO, "--plugin", C2PO_SABRE_PLUGIN, "--script", script.name],
            capture_output=True,
        )
    if proc.returncode != 0:
        print(f"c2po failed:\n{proc.stdout.decode()}{proc.stderr.decode()}")
        sys.exit(1)
    return proc


def get_time_data(time_output: str) -> tuple[float, int]:
    """Extract time and memory data from the output of a `time` command."""
    time: float = 0
    mem: int = 0
    for line in time_output.splitlines():
        if "Elapsed (wall clock) time " in line:
            time = float(line.split(": ")[1].split(":")[1])
        if "Maximum resident set size" in line:
            mem = int(line.split(": ")[1])
    return (time, mem)


def run_command_n(command: list[str], n: int, input: bytes = bytes()) -> tuple[float, float]:
    """Run a command `n` times and collect median time and memory data."""
    times = []
    mems = []

    for _ in range(n):
        proc = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, input=input)
        time, mem = get_time_data(proc.stderr.decode())
        times.append(time)
        mems.append(mem)

    return (statistics.median(times), statistics.median(mems))


def recompile_r2u2_c(spec: str, scq_const: int = 0) -> None:
    print("Compiling r2u2 spec (C)")
    command = ["python3", C2PO, "--spec", spec, "-o", SPEC_BIN, "--write-bounds", R2U2_C_BOUNDS, "--scq-constant", str(scq_const)]
    subprocess.run(command, capture_output=True)

    print("Rebuilding r2u2 (C)")
    curdir = pathlib.Path(__file__).parent
    os.chdir(R2U2_C_DIR)
    command = ["make", "clean"]
    subprocess.run(command, capture_output=True)
    command = ["make"]
    subprocess.run(command, capture_output=True)
    os.chdir(curdir)


def benchmark_r2u2_c(n: int) -> tuple[float, float]:
    print("Checking number verdicts computed by r2u2 (C)")
    command = [R2U2_C, SPEC_BIN, R2U2_TRACE]
    proc = subprocess.run(command, capture_output=True)
    num_verdicts = int(proc.stdout.decode().splitlines()[-1].split(":")[1].split(",")[0])

    print("Benchmarking r2u2 (C)")
    command = [TIME, "-v", R2U2_C, SPEC_BIN, R2U2_TRACE]
    time_avg, mem_avg = run_command_n(command, n)
    throughput_avg = num_verdicts / time_avg
    return (throughput_avg, mem_avg)


def recompile_r2u2_rust(spec: str, scq_const: int = 0) -> None:
    print("Compiling r2u2 spec (Rust)")
    command = ["python3", C2PO, "--spec", spec, "-o", "spec.bin", "--write-bounds", R2U2_RUST_CONFIG, "--scq-constant", str(scq_const)]
    subprocess.run(command, capture_output=True)

    print("Rebuilding r2u2 (Rust)")
    curdir = pathlib.Path(__file__).parent
    os.chdir(R2U2_RUST_DIR)
    command = ["cargo", "clean"]
    subprocess.run(command, capture_output=True)
    command = ["cargo", "build", "--release"]
    subprocess.run(command, capture_output=True)
    os.chdir(curdir)


def benchmark_r2u2_rust(n: int) -> tuple[float, float]:
    print("Checking number verdicts computed by r2u2 (Rust)")
    command = [R2U2_RUST, "run", SPEC_BIN, R2U2_TRACE]
    proc = subprocess.run(command, capture_output=True)
    num_verdicts = int(proc.stdout.decode().splitlines()[-1].split(":")[1].split(",")[0])

    print("Benchmarking r2u2 (Rust)")
    command = [TIME, "-v", R2U2_RUST, "run", SPEC_BIN, R2U2_TRACE]
    time_avg, mem_avg = run_command_n(command, n)
    throughput_avg = num_verdicts / time_avg
    return (throughput_avg, mem_avg)


def recompile_hydra(spec: str) -> None:
    print("Generating hydra spec")
    run_c2po_script([
        f"parse_mltl {os.path.abspath(spec)}",
        "type_check",
        "desugar",
        "optimize_rewrites",
        "optimize_cse",
        "to_bnf",
        f"write_hydra {os.path.abspath(HYDRA_FILE)}",
    ])


def benchmark_hydra(n: int) -> tuple[float, float]:
    print("Checking number verdicts computed by hydra")
    command = [HYDRA, HYDRA_FILE, HYDRA_TRACE]
    proc = subprocess.run(command, capture_output=True)
    num_verdicts = int(proc.stdout.decode().splitlines()[-1].split(":")[0])

    print("Benchmarking hydra")
    command = [TIME, "-v", HYDRA, HYDRA_FILE, HYDRA_TRACE]
    time_avg, mem_avg = run_command_n(command, n)
    throughput_avg = num_verdicts / time_avg
    return (throughput_avg, mem_avg)


def recompile_sabre(spec: str, nsigs: int, word_size: int, decompose: bool, raw_bytes: bool) -> None:
    print("Generating sabre monitor")
    if raw_bytes:
        output, c_file = SABRE_BIN_RAW, SABRE_FILE_RAW
    elif decompose:
        output, c_file = SABRE_BIN_DECOMPOSED, SABRE_FILE_DECOMPOSED
    else:
        output, c_file = SABRE_BIN, SABRE_FILE

    flags = f"--nsigs {nsigs} --word-size {word_size}"
    if decompose:
        flags += " --decompose"
    if raw_bytes:
        flags += " --raw-bytes"
    run_c2po_script([
        f"parse_mltl {os.path.abspath(spec)}",
        "type_check",
        "desugar",
        "multi_operators_to_binary",
        "optimize_cse",
        f"generate_sabre_code {flags} {os.path.abspath(c_file)}",
    ])

    print("Compiling sabre monitor")
    command = [CC, "-O3", "-DOUTPUT", "-o", output, c_file]
    subprocess.run(command, capture_output=True)


def benchmark_sabre(n: int, word_size: int, decompose: bool, raw_bytes: bool) -> tuple[float, float]:
    print("Checking number verdicts computed by sabre")
    if raw_bytes:
        bin = SABRE_BIN_RAW
        command = [f"./{SABRE_BIN_RAW}"]
        with open(SABRE_RAW_TRACE, "rb") as f:
            input = f.read()
    elif decompose:
        bin = SABRE_BIN_DECOMPOSED
        command = [f"./{SABRE_BIN_DECOMPOSED}"]
        with open(R2U2_TRACE, "rb") as f:
            input = f.read()
    else:
        bin = SABRE_BIN
        command = [f"./{SABRE_BIN}"]
        with open(R2U2_TRACE, "rb") as f:
            input = f.read()
    proc = subprocess.run(command, capture_output=True, input=input)
    num_verdicts = len(proc.stdout.decode().splitlines()) * word_size

    print("Benchmarking sabre")
    command = [TIME, "-v", f"./{bin}"]
    time_avg, mem_avg = run_command_n(command, n, input)
    throughput_avg = num_verdicts / time_avg
    return (throughput_avg, mem_avg)


def compare_output() -> None:
    print("Comparing outputs")
    command = [R2U2_C, SPEC_BIN, R2U2_TRACE]
    proc = subprocess.run(command, capture_output=True)
    with open(R2U2_OUTPUT, "w") as f:
        f.write(proc.stdout.decode())

    command = [HYDRA, HYDRA_FILE, HYDRA_TRACE]
    proc = subprocess.run(command, capture_output=True)
    with open(HYDRA_OUTPUT, "w") as f:
        f.write(proc.stdout.decode())

    command = [f"./{SABRE_BIN}"]
    with open(R2U2_TRACE, "rb") as f:
        input = f.read()
    proc = subprocess.run(command, capture_output=True, input=input)
    with open(SABRE_OUTPUT, "w") as f:
        f.write(proc.stdout.decode())

    command = [f"./{SABRE_BIN_RAW}"]
    with open(SABRE_RAW_TRACE, "rb") as f:
        input = f.read()
    proc = subprocess.run(command, capture_output=True, input=input)
    with open(SABRE_OUTPUT_RAW, "w") as f:
        f.write(proc.stdout.decode())

    command = ["python3", COMPARE_OUTPUT_SCRIPT, R2U2_OUTPUT, HYDRA_OUTPUT, SABRE_OUTPUT, SABRE_OUTPUT_RAW]
    proc = subprocess.run(command) 
    if proc.returncode != 0:
        print("Outputs do not match")
        sys.exit(1)
    else:
        print("Outputs match")


parser = argparse.ArgumentParser(description="Benchmarking r2u2, hydra and sabre")
parser.add_argument(
    "benchmark",
    choices=["pattern", "future", "interval", "word-size"],
    help="Benchmark to run",
)
args = parser.parse_args()

for dir in [TRACE_DIR, OUTPUT_DIR, PATTERN_OUTPUT_DIR, FUTURE_OUTPUT_DIR]:
    try:
        os.mkdir(dir)
    except FileExistsError:
        pass

if args.benchmark == "pattern":
    trace_len = 5_000_000

    for spec,nsigs in [
        ("patterns/future.mltl", 1),
        ("patterns/until.mltl", 2),
        ("patterns/global_btwn_q_r.mltl", 3),
        ("patterns/min_duration.mltl", 1),
        ("patterns/prec_chain.mltl", 5),
    ]:
        print(f"Running spec {spec}")
        print(f"Generating random trace of len={trace_len}, density=.5")
        command = ["python3", "gen_trace.py", str(trace_len), str(nsigs), "0.5", str(SABRE_DEFAULT_WORD_SIZE), TRACE_DIR]
        proc = subprocess.run(command, capture_output=True)

        if spec == "patterns/prec_chain.mltl":
            recompile_r2u2_c(spec, 10)
            # recompile_r2u2_rust(spec, 10)
        else:
            recompile_r2u2_c(spec)
            # recompile_r2u2_rust(spec)
        recompile_hydra(spec)
        recompile_sabre(spec, nsigs, SABRE_DEFAULT_WORD_SIZE, decompose=False, raw_bytes=False)
        recompile_sabre(spec, nsigs, SABRE_DEFAULT_WORD_SIZE, decompose=False, raw_bytes=True)
        compare_output()
        data_r2u2_c = benchmark_r2u2_c(10)
        # data_r2u2_rust = benchmark_r2u2_rust(10)
        data_hydra = benchmark_hydra(10)
        data_sabre = benchmark_sabre(10, SABRE_DEFAULT_WORD_SIZE, decompose=False, raw_bytes=False)
        data_sabre_raw = benchmark_sabre(10, SABRE_DEFAULT_WORD_SIZE, decompose=False, raw_bytes=True)
        print(f"r2u2 (C): {data_r2u2_c}")
        # print(f"r2u2 (Rust): {data_r2u2_rust}")
        print(f"hydra: {data_hydra}")
        print(f"sabre: {data_sabre}")
        print(f"sabre raw: {data_sabre_raw}")
        with open(f"{PATTERN_OUTPUT_DIR}/{pathlib.Path(spec).stem}.csv", "w") as f:
            f.write("tool,throughput,mem\n")
            f.write(f"r2u2_c,{data_r2u2_c[0]},{data_r2u2_c[1]}\n")
            # f.write(f"r2u2_rust,{data_r2u2_rust[0]},{data_r2u2_rust[1]}\n")
            f.write(f"hydra,{data_hydra[0]},{data_hydra[1]}\n")
            f.write(f"sabre,{data_sabre[0]},{data_sabre[1]}\n")
            f.write(f"sabre_raw,{data_sabre_raw[0]},{data_sabre_raw[1]}\n")
elif args.benchmark == "future":
    trace_len = 1_000_000
    nsigs = 1

    future_data: dict[int, tuple[float, float, float]]  = {}
 
    for ub in [
        1_000,
        1_024,
        5_000,
        10_000
    ]:
        spec = f"F[0,{ub}] a0\n"
        with open(SPEC_FILE, "w") as f:
            f.write(spec)

        recompile_r2u2_c(SPEC_FILE)
        recompile_hydra(SPEC_FILE)
        recompile_sabre(SPEC_FILE, nsigs, SABRE_DEFAULT_WORD_SIZE, decompose=False, raw_bytes=False)

        for density in DENSITIES:
            print(f"Generating random trace of len={trace_len}, density={density}")
            command = ["python3", "gen_trace.py", str(trace_len), str(nsigs), str(density), TRACE_DIR]
            proc = subprocess.run(command, capture_output=True)
            compare_output()

            time_avg_r2u2_c, _ = benchmark_r2u2_c(10)
            time_avg_hydra, _ = benchmark_hydra(10)
            time_avg_sabre, _ = benchmark_sabre(10, SABRE_DEFAULT_WORD_SIZE, decompose=False, raw_bytes=False)

            future_data[density] = (
                time_avg_r2u2_c,
                time_avg_hydra,
                time_avg_sabre,
            )
            
        with open(f"{FUTURE_OUTPUT_DIR}/{ub}.csv", "w") as f:
            f.write("density,r2u2_c,hydra,sabre\n")
            for density, times in future_data.items():
                f.write(f"{density},{times[0]},{times[1]},{times[2]}\n")
elif args.benchmark == "interval":
    trace_len = 5_000_000
    nsigs = 1

    data_r2u2_c_int: dict[int, tuple[float, float]] = {}
    data_r2u2_rust_int: dict[int, tuple[float, float]] = {}
    data_hydra_int: dict[int, tuple[float, float]] = {}
    data_sabre_int: dict[int, tuple[float, float]] = {}

    print(f"Generating random trace of len={trace_len}, density=.5")
    command = ["python3", "gen_trace.py", str(trace_len), str(nsigs), "0.5", TRACE_DIR]
    proc = subprocess.run(command, capture_output=True)

    for ub in range(1,100):
        spec = f"F[0,{ub}] a0\n"
        with open(SPEC_FILE, "w") as f:
            f.write(spec)
            
        recompile_r2u2_c(SPEC_FILE)
        recompile_r2u2_rust(SPEC_FILE)
        recompile_hydra(SPEC_FILE)
        recompile_sabre(SPEC_FILE, nsigs, SABRE_DEFAULT_WORD_SIZE, decompose=False, raw_bytes=False)

        data_r2u2_c_int[ub] = benchmark_r2u2_c(25)
        data_r2u2_rust_int[ub] = benchmark_r2u2_rust(25)
        data_hydra_int[ub] = benchmark_hydra(25)
        data_sabre_int[ub] = benchmark_sabre(25, SABRE_DEFAULT_WORD_SIZE, decompose=False, raw_bytes=False)
    
    with open(f"{OUTPUT_DIR}/interval.csv", "w") as f:
        f.write("tool,ub,time_avg,mem_avg\n")
        for ub, data in data_r2u2_c_int.items():
            f.write(f"r2u2_c,{ub},{data[0]},{data[1]}\n")
        for ub, data in data_r2u2_rust_int.items():
            f.write(f"r2u2_rust,{ub},{data[0]},{data[1]}\n")
        for ub, data in data_hydra_int.items():
            f.write(f"hydra,{ub},{data[0]},{data[1]}\n")
        for ub, data in data_sabre_int.items():
            f.write(f"sabre,{ub},{data[0]},{data[1]}\n")
elif args.benchmark == "word-size":
    trace_len = 5_000_000
    nsigs = 1

    data_sabre = {}

    spec = "F[0,1000] a0\n"
    with open(SPEC_FILE, "w") as f:
        f.write(spec)

    for word_size in [8, 16, 32, 64]:
        print(f"Generating random trace of len={trace_len}, density={0.5}")
        command = ["python3", "gen_trace.py", str(trace_len), str(nsigs), str(0.5), TRACE_DIR]
        proc = subprocess.run(command, capture_output=True)

        recompile_sabre(SPEC_FILE, nsigs, word_size, decompose=False, raw_bytes=False)
        time_avg, mem_avg = benchmark_sabre(10, word_size, decompose=False, raw_bytes=False)
        print(f"sabre ({word_size}): {time_avg}, {mem_avg}")

        data_sabre[word_size] = (
            time_avg,
            mem_avg,
        )

    with open(f"{OUTPUT_DIR}/word_size.csv", "w") as f:
        f.write("word_size,time_avg,mem_avg\n")
        for word_size, data in data_sabre.items():
            f.write(f"{word_size},{data[0]},{data[1]}\n")

            