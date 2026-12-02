"""Retain only the derived rows a calculation needs across batches."""

from types import MappingProxyType

from .calculation import SqlStep
from .sql_templates import render_sql

WINDOW_STEPS = MappingProxyType({
    "initialize_tail": "CREATE TEMP TABLE {{tail}} (seq BIGINT, value DOUBLE)",
    "window_input": """CREATE TEMP TABLE {{window}} AS
        SELECT seq,value FROM {{tail}}
        UNION ALL SELECT seq,{{column}} AS value FROM {{source}}""",
    "retain_tail": """CREATE TEMP TABLE {{tail}} AS
        SELECT seq,value FROM {{window}} ORDER BY seq DESC LIMIT ?""",
})


def prepare_tail(session):
    tail = session.declare_owned_table("tail")
    sql = render_sql(WINDOW_STEPS["initialize_tail"], tables={"tail": tail})
    session.execute(SqlStep("initialize_tail", sql, (), (), (tail,), 0))


def build_window(session, source, column, input_rows):
    tail = session.table_roles["tail"][0]
    window = session.declare_owned_table("window_input")
    sql = render_sql(WINDOW_STEPS["window_input"],
                     tables={"tail": tail, "window": window, "source": source},
                     columns={"column": column})
    session.execute(SqlStep("window_input", sql, (), (tail, source), (window,), input_rows))
    return window


def retain_tail(session, window, rows, input_rows):
    tail = session.table_roles["tail"][0]
    session.drop_owned_table(tail)
    tail = session.declare_owned_table("tail")
    sql = render_sql(WINDOW_STEPS["retain_tail"], tables={"tail": tail, "window": window})
    session.execute(SqlStep("retain_tail", sql, (rows,), (window,), (tail,), input_rows))
