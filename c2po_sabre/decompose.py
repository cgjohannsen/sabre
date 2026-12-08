"""Interval decomposition used by `generate_sabre_code --decompose`.

This is SABRe's own decomposition and intentionally differs from c2po's `cpt.decompose_intervals`:
the lower bound is folded into the first (largest) interval rather than split off into a separate
[lb,lb] operator, which saves one operator (and one word of latency) per decomposed operator.
"""
from __future__ import annotations

from typing import cast

from c2po import cpt


def _power_of_two_intervals(lb: int, ub: int) -> list[tuple[int, int]]:
    """Split [lb,ub] into intervals of size 2^n - 1, largest first, with `lb` added to the first."""
    size = ub - lb
    intervals: list[tuple[int, int]] = []
    for n in reversed(range(1, (ub - lb + 1).bit_length())):
        while size >= (2**n - 1):
            intervals.append((0, 2**n - 1))
            size -= 2**n - 1
    intervals[0] = (intervals[0][0] + lb, intervals[0][1] + lb)
    return intervals


def decompose_intervals(expr: cpt.Expression, context: cpt.Context) -> cpt.Expression:
    """Decompose temporal operators in `expr` into nested operators whose intervals are powers of
    two. For example: F[2,22] p ==> F[2,17] F[0,3] F[0,1] F[0,1] p."""
    new = expr.deepcopy(context)

    def decompose(expr: cpt.Expression) -> cpt.Expression:
        if not (
            cpt.is_operator(expr, cpt.OperatorKind.FUTURE)
            or cpt.is_operator(expr, cpt.OperatorKind.GLOBAL)
            or cpt.is_operator(expr, cpt.OperatorKind.UNTIL)
            or cpt.is_operator(expr, cpt.OperatorKind.RELEASE)
        ):
            return expr

        expr = cast(cpt.TemporalOperator, expr)
        lb, ub = expr.interval.lb, expr.interval.ub
        if lb == ub:
            return expr

        intervals = _power_of_two_intervals(lb, ub)
        if cpt.is_operator(expr, cpt.OperatorKind.UNTIL) or cpt.is_operator(expr, cpt.OperatorKind.RELEASE):
            make_binary = (
                cpt.TemporalOperator.Until
                if cpt.is_operator(expr, cpt.OperatorKind.UNTIL)
                else cpt.TemporalOperator.Release
            )
            lhs = expr.children[0]
            repl = expr.children[1]
            for new_lb, new_ub in reversed(intervals):
                repl = make_binary(expr.loc, new_lb, new_ub, lhs, repl)
        else:
            make = (
                cpt.TemporalOperator.Future
                if cpt.is_operator(expr, cpt.OperatorKind.FUTURE)
                else cpt.TemporalOperator.Global
            )
            repl = expr.children[0]
            for new_lb, new_ub in reversed(intervals):
                repl = make(expr.loc, new_lb, new_ub, repl)
        return repl

    for subexpr in cpt.postorder(new, context):
        new = decompose(subexpr)
        subexpr.replace(new)

    return new
