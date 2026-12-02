"""Wilder ATR seeds over valid true ranges and retains its last value."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters, _freeze_parameters
from ...errors import CalculationExecutionError, ResourceCleanupError
from ..calculation import CalculationDefinition, CalculationOutput, ControlReadStep, Dependency, OutputField, ParameterSpec, SqlStep
from ..history import HistoryRequirement, PRICE_ABSOLUTE_BOUND, PRICE_LINE_INITIALIZATION_ERROR_BUDGET
from ..sql_templates import render_sql
from . import true_range

STOCK_DAILY_SOURCES = (("stock", "day", "none"), ("stock", "day", "qfq"))
DEFINITION = CalculationDefinition(
    calculation_id="atr", algorithm_version="1.0.0", description="Wilder 平滑的平均真实波幅",
    parameter_specs=(ParameterSpec("period", "positive_integer", 20),),
    input_fields=true_range.DEFINITION.input_fields,
    output_fields=(OutputField("value", "value", "DOUBLE", True, "首个完整真实波幅窗口前为空"),),
    initialization="前 N 个有效真实波幅的简单均值",
    history_rule="构造完整种子后按 Wilder 初值误差决定预热",
    units=(("value", "source_price_unit"),),
    supported_periods=(), additional_sources=STOCK_DAILY_SOURCES,
)


@dataclass(frozen=True, slots=True)
class ATRCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ("smoothing_parameters.sql", "smoothing_warmup.sql", "atr_first.sql", "atr_segment.sql")
    TABLE_ROLES: ClassVar = MappingProxyType({
        "parameters": ("ti_atr_parameters", "state"),
        "warmup": ("ti_atr_warmup", "state"),
        "state": ("ti_atr_state", "state"),
        "work": ("ti_atr_work", "batch"),
        "output": ("ti_atr_output", "batch"),
    })
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "create_parameters": "CREATE TEMP TABLE {{parameters}} AS {{smoothing}}",
        "create_output": "CREATE TEMP TABLE {{output}} (seq BIGINT, value DOUBLE)",
        "append_segment": "INSERT INTO {{output}} SELECT seq,value FROM {{work}}",
        "update_state": """UPDATE {{state}} SET
            last_seq=w.seq, seed_count=w.seed_count, seed_total=w.seed_total, atr=w.value
            FROM (SELECT * FROM {{work}} ORDER BY seq DESC LIMIT 1) w""",
        "read_smoothing_limits": ControlReadStep(
            "SELECT safe_rows FROM {{parameters}}",
            ("parameters",), (), (("safe_rows", "INTEGER"),), 1),
        "read_warmup_rows": ControlReadStep(
            "SELECT warmup_rows, requires_source_origin FROM {{warmup}}",
            ("warmup",), (), (("warmup_rows", "BIGINT"), ("requires_source_origin", "BOOLEAN")), 1),
        "read_segment_bounds": ControlReadStep(
            """WITH endpoint AS (SELECT CAST(? AS BIGINT) AS new_last_seq), bounds AS (
                SELECT s.last_seq,least(s.last_seq+p.safe_rows,e.new_last_seq)::BIGINT AS next_end
                FROM {{state}} s CROSS JOIN {{parameters}} p CROSS JOIN endpoint e)
                SELECT last_seq,next_end,(next_end-last_seq)::INTEGER AS segment_rows FROM bounds""",
            ("state", "parameters"), (int,),
            (("last_seq", "BIGINT"), ("next_end", "BIGINT"), ("segment_rows", "INTEGER")), 2),
    })

    def __post_init__(self):
        object.__setattr__(self, "parameters", _freeze_parameters(self.parameters))

    def dependencies(self):
        definition = true_range.DEFINITION
        return (Dependency("range", definition.calculation_id, definition.algorithm_version, ()),)

    def prepare(self, session):
        period = dict(self.parameters)["period"]
        parameters = session.declare_owned_table("parameters")
        smoothing = session.sql_templates["smoothing_parameters.sql"].rstrip().removesuffix(";")
        sql = self.FIXED_SQL_STEPS["create_parameters"].replace("{{smoothing}}", smoothing)
        session.execute(SqlStep("create_parameters", render_sql(sql, tables={"parameters": parameters}),
                                (period, "wilder"), (), (parameters,), 1))
        session.read_control_row("read_smoothing_limits")
        if period != 1:
            state = session.declare_owned_table("state")
            sql = render_sql(session.sql_templates["atr_first.sql"], tables={"state": state})
            session.execute(SqlStep("atr_first", sql, (), (), (state,), 1))

    def input_requirement(self, session, max_input_rows):
        period = dict(self.parameters)["period"]
        parameters = session.table_roles["parameters"][0]
        warmup = session.declare_owned_table("warmup")
        sql = render_sql(session.sql_templates["smoothing_warmup.sql"],
                         tables={"parameters": parameters, "warmup": warmup})
        session.execute(SqlStep("smoothing_warmup", sql,
                                (period, PRICE_LINE_INITIALIZATION_ERROR_BUDGET,
                                 2 * PRICE_ABSOLUTE_BOUND, max_input_rows),
                                (parameters,), (warmup,), 1))
        rows, origin = session.read_control_row("read_warmup_rows")
        session.drop_owned_table(warmup)
        return HistoryRequirement(DEFINITION.input_fields, 1, rows, origin,
                                  ("last_seq", "seed_count", "seed_total", "atr"), DEFINITION.initialization)

    def consume(self, batch, session):
        ranges = session.dependencies["range"].table_name
        if dict(self.parameters)["period"] == 1:
            return CalculationOutput(ranges, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

        output = session.declare_owned_table("output")
        state = session.table_roles["state"][0]
        parameters = session.table_roles["parameters"][0]
        sql = render_sql(self.FIXED_SQL_STEPS["create_output"], tables={"output": output})
        session.execute(SqlStep("create_output", sql, (), (), (output,), 0))
        expected_last = batch.new_first_seq - 1
        while expected_last < batch.new_last_seq:
            last, end, size = session.read_control_row("read_segment_bounds", (batch.new_last_seq,))
            if last != expected_last or size == 0:
                session._control_error("read_segment_bounds", "control_bounds")
            work = session.declare_owned_table("work")
            sql = render_sql(session.sql_templates["atr_segment.sql"], tables={
                "range": ranges, "state": state, "parameters": parameters, "work": work,
            })
            stats = session.execute(SqlStep("atr_segment", sql, (end,), (ranges, state, parameters),
                                            (work,), batch.new_row_count + 2))
            if stats.output_rows != size:
                raise CalculationExecutionError("ATR segment did not produce the expected positions")
            sql = render_sql(self.FIXED_SQL_STEPS["append_segment"], tables={"output": output, "work": work})
            session.execute(SqlStep("append_segment", sql, (), (work,), (output,), size))
            sql = render_sql(self.FIXED_SQL_STEPS["update_state"], tables={"work": work, "state": state})
            session.execute(SqlStep("update_state", sql, (), (work, state), (state,), size + 1))
            session.drop_owned_table(work)
            expected_last = end
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        errors = []
        for name in tuple(reversed((*session.state_tables, *session.batch_tables))):
            try:
                session.drop_owned_table(name, cleanup=True)
            except BaseException as exc:
                errors.append(exc)
        if errors:
            error = ResourceCleanupError("ATR resources could not all be released")
            for exc in errors:
                error.add_note(f"{type(exc).__name__}: {exc}")
            raise error from errors[0]
