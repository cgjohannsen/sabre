"""SABRe C code generation for c2po formulas."""
from pathlib import Path
from typing import cast

from c2po import cpt

TAB = "    "
BUFSZ2 = True # force buffer size to be a power of 2 (modulo operations become bitwise-ands)

# The monitor runtime (temporal operators and I/O helpers), copied into every generated monitor so
# that it compiles on its own. It is configured by the SABRE_* macros defined before it.
RUNTIME = (Path(__file__).parent / "runtime.h").read_text()

def line(s: str, indent: int = 0) -> str:
    return f"{TAB*indent}{s}\n"

def gen_code(
    formula: cpt.Expression,
    context: cpt.Context,
    word_size: int,
    nsigs: int,
    raw_bytes: bool,
    profile: bool,
) -> str:
    """
    Generate the Sabre code for the program.
    `formula` is the formula to generate the Sabre code for.
    `context` is the context of the program.
    `word_size` is the word size to use for the code.
    `nsigs` is the number of signals to use for the code.
    `raw_bytes` is whether to use raw bytes mode.
    `profile` is whether to profile the code.

    Returns:
        The Sabre code for the formula.
    """
    if word_size not in [8, 16, 32, 64]:
        raise ValueError("Word size must be 8, 16, 32, or 64")
    
    def gen_compute_expr_code_func(
            expr: cpt.Expression,
            fid: dict[cpt.Expression, str],
            size: dict[cpt.Expression, int],
            word_wpd: dict[cpt.Expression, int],
            buffer_size: dict[cpt.Expression, int],
            tau: str,
            indent: int = 2,
        ) -> str:
        """
        Generates the code for computing the expression `expr` at time `tau`.
        """
        nonlocal word_size
        # check if expr is a constant true/false
        if isinstance(expr, cpt.Constant) and expr.value in [True, False]:
            return line(
                f"{fid[expr]}[({tau} - {word_wpd[expr]}) % {size[expr]}] = {int(expr.value)};", indent
            )
        if cpt.is_operator(expr, cpt.OperatorKind.LOGICAL_NEGATE):
            return line(
                f"{fid[expr]}[({tau} - {word_wpd[expr]}) % {size[expr]}] = "
                f"~ {fid[expr.children[0]]}[({tau} - {word_wpd[expr]}) % {size[expr]}];", indent
            )
        elif cpt.is_operator(expr, cpt.OperatorKind.LOGICAL_AND):
            return line(
                f"{fid[expr]}[({tau} - {word_wpd[expr]}) % {size[expr]}] = "
                f"{' & '.join([f'{fid[c]}[({tau} - {word_wpd[expr]}) % {size[c]}]' for c in expr.children])};", indent
            )
        elif cpt.is_operator(expr, cpt.OperatorKind.LOGICAL_OR):
            return line(
                f"{fid[expr]}[({tau} - {word_wpd[expr]}) % {size[expr]}] = "
                f"{' | '.join([f'{fid[c]}[({tau} - {word_wpd[expr]}) % {size[c]}]' for c in expr.children])};", indent
            )
        elif cpt.is_operator(expr, cpt.OperatorKind.LOGICAL_IMPLIES):
            lhs = expr.children[0]
            rhs = expr.children[1]
            return line(
                f"{fid[expr]}[({tau} - {word_wpd[expr]}) % {size[expr]}] = "
                f"(~ {fid[lhs]}[({tau} - {word_wpd[expr]}) % {size[expr]}]) | {fid[rhs]}[({tau} - {word_wpd[expr]}) % {size[expr]}];", indent
            )
        elif cpt.is_operator(expr, cpt.OperatorKind.LOGICAL_EQUIV):
            lhs = expr.children[0]
            rhs = expr.children[1]
            return line(
                f"{fid[expr]}[({tau} - {word_wpd[expr]}) % {size[expr]}] = "
                f"~({fid[lhs]}[({tau} - {word_wpd[expr]}) % {size[expr]}] ^ {fid[rhs]}[({tau} - {word_wpd[expr]}) % {size[expr]}]);", indent
            )
        elif cpt.is_operator(expr, cpt.OperatorKind.LOGICAL_XOR):
            lhs = expr.children[0]
            rhs = expr.children[1]
            return line(
                f"{fid[expr]}[({tau} - {word_wpd[expr]}) % {size[expr]}] = "
                f"({fid[lhs]}[({tau} - {word_wpd[expr]}) % {size[expr]}] ^ {fid[rhs]}[({tau} - {word_wpd[expr]}) % {size[expr]}]);", indent
            )
        elif cpt.is_operator(expr, cpt.OperatorKind.FUTURE):
            interval = cast(cpt.TemporalOperator, expr).interval
            lb = interval.lb
            ub = interval.ub
            child = expr.children[0]
            return line(
                f"{fid[expr]}[({tau} - {word_wpd[expr]}) % {size[expr]}] = "
                f"future({fid[child]}, {fid[expr]}_buf, {buffer_size[expr]}, {tau}, {word_wpd[expr]}, {lb}, {ub}, end);", indent
            )
        elif cpt.is_operator(expr, cpt.OperatorKind.GLOBAL):
            interval = cast(cpt.TemporalOperator, expr).interval
            lb = interval.lb
            ub = interval.ub
            child = expr.children[0]
            return line(
                f"{fid[expr]}[({tau} - {word_wpd[expr]}) % {size[expr]}] = "
                f"global({fid[child]}, {fid[expr]}_buf, {buffer_size[expr]}, {tau}, {word_wpd[expr]}, {lb}, {ub}, end);", indent
            )
        elif cpt.is_operator(expr, cpt.OperatorKind.UNTIL):
            interval = cast(cpt.TemporalOperator, expr).interval
            lb = interval.lb
            ub = interval.ub
            lhs = expr.children[0]
            rhs = expr.children[1]
            return line(
                f"{fid[expr]}[({tau} - {word_wpd[expr]}) % {size[expr]}] = "
                f"until({fid[lhs]}, {fid[rhs]}, {fid[expr]}_buf_1, {fid[expr]}_buf_2, {buffer_size[expr]}, {tau}, {word_wpd[expr]}, {lb}, {ub}, end);", indent
            )
        elif cpt.is_operator(expr, cpt.OperatorKind.RELEASE):
            interval = cast(cpt.TemporalOperator, expr).interval
            lb = interval.lb
            ub = interval.ub
            lhs = expr.children[0]
            rhs = expr.children[1]
            return line(
                f"{fid[expr]}[({tau} - {word_wpd[expr]}) % {size[expr]}] = "
                f"release({fid[lhs]}, {fid[rhs]}, {fid[expr]}_buf_1, {fid[expr]}_buf_2, {buffer_size[expr]}, {tau}, {word_wpd[expr]}, {lb}, {ub}, end);", indent
            )
        
        raise NotImplementedError(f"Operator '{expr.symbol}' not implemented")

    fid: dict[cpt.Expression, str] = {}
    size: dict[cpt.Expression, int] = {}
    word_wpd: dict[cpt.Expression, int] = {} # how many words to wait until all children are computed
    buffer_size: dict[cpt.Expression, int] = {} 

    total_bytes = 0

    cnt = 0
    for expr in cpt.postorder(formula, context):
        if isinstance(expr, cpt.Signal):
            # Signal IDs come from the program's signal mapping (`aN` maps to N for MLTL input).
            aid = expr.signal_id if expr.signal_id >= 0 else int(str(expr)[1:])
            fid[expr] = f"atomics[{aid}]"
        else:
            fid[expr] = f"f_{cnt}"
            cnt += 1
        size[expr] = 1

        if isinstance(expr, cpt.TemporalOperator):
            lb = expr.interval.lb
            ub = expr.interval.ub
            size[expr] = max(((word_size - 1) + ub) // word_size - (lb // word_size) + 1, size[expr]) + 1
        
        max_child_word_wpd = max([word_wpd[c] for c in expr.children] + [0])
        ub = (expr.interval.ub if isinstance(expr, cpt.TemporalOperator) else 0)
        word_wpd[expr] = (((word_size - 1) + ub) // word_size) + max_child_word_wpd

    for expr in cpt.postorder(formula, context):
        # For now, force all sub-formulas to be at least of size word_wpd[formula] + 1
        # Also nice if it's a power of two, then modulo operations become *much* faster
        if BUFSZ2:
            size[expr] = 1 << (word_wpd[formula]).bit_length()
        else:
            size[expr] = word_wpd[formula]
        total_bytes += size[expr] * (word_size // 8)

    code = f"""/* SABRe monitor generated by the sabre c2po plugin. */
#define SABRE_WORD_BITS {word_size}
#define SABRE_RING_SIZE {size[formula]}
"""
    if raw_bytes:
        code += "#define SABRE_RAW_BYTES\n"
    if profile:
        code += "#define SABRE_PROFILE\n"
    code += "\n" + RUNTIME

    code += """
/*
 * Usage: monitor [length] < trace
 * Prints the formula's verdicts as one hex word per line until the end of the trace. If `length`
 * is given, the trace ends after `length` timesteps; use it when the trace was padded to a whole
 * number of words.
 */
int main(int argc, char const *argv[]) 
{
    uint64_t max_len = NO_END;
    if (argc > 2) {
        fprintf(stderr, "Usage: %s [length] < trace\\n", argv[0]);
        return 1;
    }
    if (argc == 2) {
        char *e;
        max_len = strtoull(argv[1], &e, 10);
        if (e == argv[1] || *e != '\\0') {
            fprintf(stderr, "Error: length must be a non-negative integer\\n");
            return 1;
        }
    }
"""

    code += line(f"word_t atomics[{nsigs}][RING_SIZE] = {{0}};", 1)

    for expr in cpt.postorder(formula, context):
        if isinstance(expr, cpt.Signal):
            continue
        code += line(f"word_t {fid[expr]}[RING_SIZE] = {{0}};", 1)
    code += "\n"

    for expr in cpt.postorder(formula, context):
        if not cpt.is_temporal_operator(expr):
            continue
        expr = cast(cpt.TemporalOperator, expr)
        lb = expr.interval.lb
        ub = expr.interval.ub
        buffer_size[expr] = (((word_size - 1) + ub) // word_size) -  (lb // word_size) + 1
        if cpt.is_operator(expr, cpt.OperatorKind.UNTIL) or cpt.is_operator(expr, cpt.OperatorKind.RELEASE):
            code += line(f"word_t {fid[expr]}_buf_1[{buffer_size[expr]}];", 1)
            code += line(f"word_t {fid[expr]}_buf_2[{buffer_size[expr]}];", 1)
            total_bytes += buffer_size[expr] * 2 * (word_size // 8)
        else:
            code += line(f"word_t {fid[expr]}_buf[{buffer_size[expr]}];", 1)
            total_bytes += buffer_size[expr] * (word_size // 8)

    root_wpd = word_wpd[formula]
    code += f"""
    uint64_t word = 0;
    uint64_t end = max_len; /* trace length in timesteps, once known */
    int eof = 0;
    {f'struct timeval stop[RING_SIZE], start[RING_SIZE];' if profile else ''}
    while(1) {{
        if (word * WORD_BITS >= end) {{
            eof = 1;
        }}
        if (!eof) {{"""

    if raw_bytes:
        # In raw bytes mode, we read the input as a stream of bytes, with each signal providing one word at a time. 
        # For example, if there are 2 signals and the word size is 8, the input would be a stream of words like:
        # 0x01 0x02 0x03 0x04 0x05 0x06 0x07 0x08
        # This would be interpreted as:
        #   T=0: a0 = 0x01, a1 = 0x02
        #   T=1: a0 = 0x03, a1 = 0x04
        #   T=2: a0 = 0x05, a1 = 0x06
        #   T=3: a0 = 0x07, a1 = 0x08
        code += f"""
            for (int s = 0; s < {nsigs}; ++s) {{
                if (read_full(&atomics[s][word % RING_SIZE], sizeof(word_t)) != 0) {{
                    eof = 1;
                    if (word * WORD_BITS < end) {{
                        end = word * WORD_BITS;
                    }}
                    break;
                }}
            }}"""
    else:
        code += (f"""
            int abuf[{nsigs}];
            int t;
            for (t = 0; t < WORD_BITS; ++t) {{
                if(fscanf(stdin, "{','.join(['%d' for _ in range(nsigs)])}\\n", {', '.join([f'&abuf[{i}]' for i in range(nsigs)])}) != {nsigs}) {{
                    break;
                }}
                """ + 
                f'\n{TAB*4}'.join([f'atomics[{i}][word % RING_SIZE] = (atomics[{i}][word % RING_SIZE] << 1) | (abuf[{i}] == 1);' for i in range(nsigs)]) + f"""
            }}
            if (t < WORD_BITS) {{
                eof = 1;
                if (word * WORD_BITS + t < end) {{
                    end = word * WORD_BITS + t;
                }}
                if (t > 0) {{
                    /* Align the partial word's timesteps to its most significant bits. */
                    """ +
                    f'\n{TAB*5}'.join([f'atomics[{i}][word % RING_SIZE] <<= (WORD_BITS - t);' for i in range(nsigs)]) + """
                }
            }""")

    code += f"""
        }}
        /* Stop once the verdicts for every word of the trace have been printed. */
        if (eof && word >= {root_wpd} && (word - {root_wpd}) * WORD_BITS >= end) {{
            break;
        }}
"""

    if profile:
         code += line(f"gettimeofday(&start[word % RING_SIZE], NULL);", 0)

    for expr in cpt.postorder(formula, context):
        if isinstance(expr, cpt.Signal):
            continue
        code += gen_compute_expr_code_func(expr, fid, size, word_wpd, buffer_size, "word", 1)

    code += f"\n{TAB*2}if (word >= {word_wpd[formula]}) {{"
    if profile:
        code += f"""
            gettimeofday(&stop[(word - {word_wpd[formula]}) % RING_SIZE], NULL);
            fprintf(stderr, "%llu 0.%06d\\n", word - {word_wpd[formula]}, 
                    stop[(word - {word_wpd[formula]}) % RING_SIZE].tv_usec - start[(word - {word_wpd[formula]}) % RING_SIZE].tv_usec
            );"""
    code += f"""
            print_word({fid[formula]}[(word - {word_wpd[formula]}) % RING_SIZE]);
        }}
"""

    for expr in cpt.postorder(formula, context):
        code += f"{TAB*2}{fid[expr]}[(word + 1) % {size[expr]}] = 0;\n"

    code += """
        word++;
    }
    flush_output();
    return 0;
}
"""

    context.stats.set_stat("sabre_total_bytes", total_bytes)

    return code
