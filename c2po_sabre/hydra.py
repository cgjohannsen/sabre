"""Hydra MTL serialization, used by the SABRe benchmarks to compare against Hydra."""
from __future__ import annotations

from typing import Any, cast

from c2po import command, cpt, log


def to_hydra(program: cpt.Program, context: cpt.Context) -> str | None:
    """Serialize the first formula of `program` in Hydra's MTL syntax. The program must be in BNF
    (see the `to_bnf` command). Returns None on error."""
    specs = program.get_specs()
    if len(specs) == 0:
        log.error("no specifications found in program")
        return None

    spec = specs[0]
    if not isinstance(spec, cpt.Formula):
        log.error("cannot express assume-guarantee contracts in Hydra")
        return None

    # Hydra's UNTIL only supports intervals with a lower bound of 0, so rewrite
    # p U[lb,ub] q to true U[lb,lb] (p U[0,ub-lb] q), or to true U[lb,lb] q when lb = ub.
    formula = spec.get_expr().deepcopy(context)

    # Hydra has no release operator, so rewrite p R[lb,ub] q to !(!p U[lb,ub] !q), before the
    # rewrite of UNTIL lower bounds below.
    for expr in cpt.postorder(formula, context):
        if not cpt.is_operator(expr, cpt.OperatorKind.RELEASE):
            continue
        expr = cast(cpt.TemporalOperator, expr)
        lhs, rhs = expr.children[0], expr.children[1]
        expr.replace(
            cpt.Operator.LogicalNegate(
                expr.loc,
                cpt.TemporalOperator.Until(
                    expr.loc,
                    expr.interval.lb,
                    expr.interval.ub,
                    cpt.Operator.LogicalNegate(expr.loc, lhs),
                    cpt.Operator.LogicalNegate(expr.loc, rhs),
                ),
            )
        )
    while formula.replacement is not None:
        formula = formula.replacement

    for expr in cpt.postorder(formula, context):
        if not cpt.is_operator(expr, cpt.OperatorKind.UNTIL):
            continue
        expr = cast(cpt.TemporalOperator, expr)
        lb, ub = expr.interval.lb, expr.interval.ub
        if lb == 0:
            continue
        inner = (
            expr.children[1]
            if lb == ub
            else cpt.TemporalOperator.Until(expr.loc, 0, ub - lb, expr.children[0], expr.children[1])
        )
        expr.replace(
            cpt.TemporalOperator.Until(expr.loc, lb, lb, cpt.Constant(expr.loc, True), inner)
        )

    # `replace` rewires the parents of the replaced node; if the root itself was replaced, follow it.
    while formula.replacement is not None:
        formula = formula.replacement

    out = ""
    stack: list[tuple[int, cpt.Expression]] = [(0, formula)]
    while len(stack) > 0:
        (seen, expr) = stack.pop()

        if isinstance(expr, cpt.Constant):
            out += "true" if expr.value else "false"
        elif isinstance(expr, cpt.Signal):
            out += str(expr)
        elif cpt.is_operator(expr, cpt.OperatorKind.LOGICAL_NEGATE):
            if seen == 0:
                out += "NOT ("
                stack.append((1, expr))
                stack.append((0, expr.children[0]))
            else:
                out += ")"
        elif cpt.is_operator(expr, cpt.OperatorKind.LOGICAL_AND) or cpt.is_operator(
            expr, cpt.OperatorKind.LOGICAL_OR
        ):
            op = "AND" if cpt.is_operator(expr, cpt.OperatorKind.LOGICAL_AND) else "OR"
            if seen == len(expr.children):
                out += ")"
            else:
                out += "(" if seen == 0 else f") {op} ("
                stack.append((seen + 1, expr))
                stack.append((0, expr.children[seen]))
        elif cpt.is_operator(expr, cpt.OperatorKind.UNTIL):
            expr = cast(cpt.TemporalOperator, expr)
            if seen == 0:
                out += "("
                stack.append((1, expr))
                stack.append((0, expr.children[0]))
            elif seen == 1:
                out += f") UNTIL [{expr.interval.lb},{expr.interval.ub}] ("
                stack.append((2, expr))
                stack.append((0, expr.children[1]))
            else:
                out += ")"
        else:
            log.error(f"expression incompatible with Hydra: {expr}")
            return None

    return out


def write_hydra(program: cpt.Program, context: cpt.Context, options: dict[str, Any]) -> command.ReturnCode:
    hydra = to_hydra(program, context)
    if hydra is None:
        return command.ReturnCode.ERROR
    with open(options["output"], "w") as f:
        f.write(hydra)
    return command.ReturnCode.SUCCESS


write_hydra_command = command.Command(
    name="write_hydra",
    description="Write the first formula in Hydra MTL syntax; run to_bnf first (c2po_sabre plugin)",
    options=[
        {
            "name": "output",
            "description": "The path to write the Hydra specification to",
            "required": True,
            "type": str,
            "default": None,
            "choices": None,
        },
    ],
    func=write_hydra,
    guards=[command.WELL_TYPED, command.DESUGARED, command.VALID_PROGRAM, command.PURE_MLTL],
)
