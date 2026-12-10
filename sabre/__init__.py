"""SABRe plugin for c2po.

Loading this plugin registers the `generate_sabre_code` command and the `%sabrebytes` statistic
with c2po. Load it with either:

    python3 c2po.py --plugin path/to/c2po_sabre --script spec.cmd

or, from within a c2po script or the REPL:

    load_plugin path/to/c2po_sabre
"""
from __future__ import annotations

from typing import Any, cast

from c2po import command, cpt, log, stats

from c2po_sabre.codegen import gen_code
from c2po_sabre.decompose import decompose_intervals

stats.register_stat("sabrebytes", "sabre_total_bytes", 0)


def _select_formula(program: cpt.Program, formula: Any) -> cpt.Formula | None:
    """Return the formula named by `formula` (a symbol or index), or the first FT formula if None."""
    if formula is None:
        for spec in program.ft_spec_set.get_specs():
            if isinstance(spec, cpt.Formula):
                return cast(cpt.Formula, spec)
        log.error("no FT formulas found")
        return None

    try:
        index = int(formula)
    except ValueError:
        spec = program.get_spec(formula)
        if spec is None:
            log.error(f"formula symbol '{formula}' not found")
            return None
        if not isinstance(spec, cpt.Formula):
            log.error(f"formula symbol '{formula}' is a contract")
            return None
        return spec

    if index < 0 or index >= len(program.get_specs()):
        log.error(f"formula index '{index}' is out of bounds")
        return None
    spec = program.get_specs()[index]
    if not isinstance(spec, cpt.Formula):
        log.error(f"formula index '{index}' is not a formula")
        return None
    return spec


def generate_sabre_code(
    program: cpt.Program, context: cpt.Context, options: dict[str, Any]
) -> command.ReturnCode:
    """Generate SABRe C code for one formula of the program and write it to `options["output"]`."""
    nsigs = options["nsigs"]
    if nsigs == -1:
        nsigs = program.get_num_signals(context)

    spec = _select_formula(program, options["formula"])
    if spec is None:
        return command.ReturnCode.ERROR

    expr = spec.get_expr()
    if options["decompose"]:
        expr = decompose_intervals(expr, context)

    code = gen_code(
        expr, context, options["word_size"], nsigs, options["raw_bytes"], options["profile"]
    )
    if code is None:
        log.error(f"failed to generate SABRe code for {spec.symbol}")
        return command.ReturnCode.ERROR

    with open(options["output"], "w") as f:
        f.write(code)

    return command.ReturnCode.SUCCESS


generate_sabre_code_command = command.Command(
    name="generate_sabre_code",
    description="Generate SABRe C monitor code for a formula (c2po_sabre plugin)",
    options=[
        {
            "name": "output",
            "description": "The path to write the SABRe C code to",
            "required": True,
            "type": str,
            "default": None,
            "choices": None,
        },
        {
            "name": "formula",
            "description": "The formula symbol or index to generate code for. If not provided, the first FT formula is used.",
            "required": False,
            "type": str,
            "default": None,
            "choices": None,
        },
        {
            "name": "word-size",
            "description": "The word size to use for the code",
            "required": False,
            "type": int,
            "default": 64,
            "choices": [8, 16, 32, 64],
        },
        {
            "name": "nsigs",
            "description": "The number of signals. If not provided, it is inferred from the formula.",
            "required": False,
            "type": int,
            "default": -1,
            "choices": None,
        },
        {
            "name": "decompose",
            "description": "Decompose temporal operators into power-of-two-sized intervals",
            "required": False,
            "type": bool,
            "default": False,
            "choices": None,
        },
        {
            "name": "raw-bytes",
            "description": "Read input as raw bytes instead of CSV",
            "required": False,
            "type": bool,
            "default": False,
            "choices": None,
        },
        {
            "name": "profile",
            "description": "Instrument the generated code with per-word timing",
            "required": False,
            "type": bool,
            "default": False,
            "choices": None,
        },
    ],
    func=generate_sabre_code,
    guards=[command.WELL_TYPED, command.DESUGARED, command.VALID_PROGRAM, command.PURE_MLTL],
)

if not command.CommandRegistry.register(generate_sabre_code_command):
    raise ImportError("a command named 'generate_sabre_code' is already registered")

# Benchmark-only helper for comparing against Hydra.
from c2po_sabre import hydra as _hydra  # noqa: E402

if not command.CommandRegistry.register(_hydra.write_hydra_command):
    raise ImportError("a command named 'write_hydra' is already registered")
