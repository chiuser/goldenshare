"""Shared price-line warmup and state cleanup for segmented smoothing."""

from math import ceil, log1p

from .calculation import ControlReadStep, SqlStep
from .history import PRICE_ABSOLUTE_BOUND, PRICE_LINE_INITIALIZATION_ERROR_BUDGET
from .sql_templates import render_sql
from ..errors import ResourceCleanupError

WARMUP_CONTROL = ControlReadStep(
    "SELECT warmup_rows, requires_source_origin FROM {{warmup}}",
    ("warmup",), (), (("warmup_rows", "BIGINT"), ("requires_source_origin", "BOOLEAN")), 1,
)


def wilder_warmup(seed_history, period, reference_steps, capacity):
    """Scale the 14-period warmup using the same Wilder decay."""
    if period == 1:
        updates = 0
    elif period == 14:
        updates = reference_steps
    else:
        updates = ceil(reference_steps * log1p(-1 / 14) / log1p(-1 / period))
    rows = seed_history + updates
    return (None, True) if rows > capacity else (rows, False)


def read_price_warmup(session, seed_history, capacity, tolerance=PRICE_LINE_INITIALIZATION_ERROR_BUDGET,
                      *, parameter_role="parameters"):
    parameters = session.table_roles[parameter_role][0]
    warmup = session.declare_owned_table("warmup")
    sql = render_sql(session.sql_templates["smoothing_warmup.sql"],
                     tables={"parameters": parameters, "warmup": warmup})
    session.execute(SqlStep("smoothing_warmup", sql, (seed_history, tolerance, 2 * PRICE_ABSOLUTE_BOUND, capacity),
                            (parameters,), (warmup,), 1))
    result = session.read_control_row("read_warmup_rows")
    session.drop_owned_table(warmup)
    return result


def release_smoothing_tables(session):
    errors = []
    for name in tuple(reversed((*session.state_tables, *session.batch_tables))):
        try:
            session.drop_owned_table(name, cleanup=True)
        except BaseException as exc:
            errors.append(exc)
    if errors:
        error = ResourceCleanupError("Smoothing resources could not all be released")
        for exc in errors:
            error.add_note(f"{type(exc).__name__}: {exc}")
        raise error from errors[0]
