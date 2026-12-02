"""One segmented EMA for publicly requested and internally bound series."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ...errors import CalculationExecutionError
from ..calculation import (
    CalculationDefinition, CalculationOutput, ControlReadStep, Dependency, OutputField,
    ParameterSpec, SeriesInput, SqlStep,
)
from ..history import HistoryRequirement
from ..smoothing import WARMUP_CONTROL, read_price_warmup, release_smoothing_tables
from ..sql_templates import render_sql
from .atr import STOCK_DAILY_SOURCES

DEFINITION = CalculationDefinition(
    calculation_id="ema", algorithm_version="1.0.0", description="收盘价指数移动平均",
    parameter_specs=(ParameterSpec("period", "positive_integer", 20),),
    input_fields=frozenset({"close"}),
    output_fields=(OutputField("value", "value", "DOUBLE", False, "首值为首根收盘价"),),
    initialization="首个有效输入为初值", history_rule="按周期和初值误差确定预热",
    units=(("value", "source_price_unit"),),
    supported_periods=(), additional_sources=STOCK_DAILY_SOURCES,
)
SERIES_DEFINITION = CalculationDefinition(
    calculation_id="ema_series", algorithm_version="1.0.0", public=False,
    description="内部数值序列的指数移动平均", parameter_specs=DEFINITION.parameter_specs,
    input_fields=frozenset({"close", "high", "low"}),
    output_fields=(*DEFINITION.output_fields,
                   OutputField("offset_value", "offset_value", "DOUBLE", False, "按内部绑定保留计算坐标")),
    initialization=DEFINITION.initialization, history_rule="使用组合指标声明的预热",
    units=(*DEFINITION.units, ("offset_value", "source_price_unit")),
)


def ema_dependency(role, period, series):
    return Dependency(role, SERIES_DEFINITION.calculation_id, SERIES_DEFINITION.algorithm_version,
                      (("period", period),), series)


@dataclass(frozen=True, slots=True)
class EMACalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ("smoothing_parameters.sql", "smoothing_warmup.sql")
    TABLE_ROLES: ClassVar = MappingProxyType({
        "parameters": ("ti_ema_request_parameters", "state"),
        "warmup": ("ti_ema_request_warmup", "state"),
        "output": ("ti_ema_request_output", "batch"),
    })
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "create_parameters": "CREATE TEMP TABLE {{parameters}} AS {{smoothing}}",
        "read_warmup_rows": WARMUP_CONTROL,
        "project_value": "CREATE TEMP TABLE {{output}} AS SELECT seq,value FROM {{input}}",
    })

    def dependencies(self):
        return (ema_dependency("ema", dict(self.parameters)["period"], SeriesInput("close", centered=True)),)

    def prepare(self, session):
        parameters = session.declare_owned_table("parameters")
        smoothing = session.sql_templates["smoothing_parameters.sql"].rstrip().removesuffix(";")
        sql = self.FIXED_SQL_STEPS["create_parameters"].replace("{{smoothing}}", smoothing)
        session.execute(SqlStep("create_parameters", render_sql(sql, tables={"parameters": parameters}),
                                (dict(self.parameters)["period"], "ema"), (), (parameters,), 1))

    def input_requirement(self, session, max_input_rows):
        rows, origin = read_price_warmup(session, 0, max_input_rows)
        return HistoryRequirement(DEFINITION.input_fields, 0, rows, origin, (), DEFINITION.initialization)

    def consume(self, batch, session):
        source = session.dependencies["ema"].table_name
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["project_value"], tables={"output": output, "input": source})
        session.execute(SqlStep("project_value", sql, (), (source,), (output,), batch.new_row_count))
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        release_smoothing_tables(session)


@dataclass(frozen=True, slots=True)
class EMASeriesCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ("smoothing_parameters.sql", "ema_first.sql", "ema_segment.sql")
    TABLE_ROLES: ClassVar = MappingProxyType({
        "parameters": ("ti_ema_parameters", "state"),
        "state": ("ti_ema_state", "state"),
        "work": ("ti_ema_work", "batch"),
        "output": ("ti_ema_output", "batch"),
    })
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "create_parameters": """CREATE TEMP TABLE {{parameters}} AS
            WITH p AS ({{smoothing}}), a AS ({{smoothing}}), b AS ({{smoothing}}), c AS ({{smoothing}})
            SELECT p.n, p.alpha, p.beta,
              CASE WHEN p.safe_rows IS NOT NULL AND a.safe_rows IS NOT NULL
                     AND b.safe_rows IS NOT NULL AND c.safe_rows IS NOT NULL
                   THEN least(p.safe_rows,a.safe_rows,b.safe_rows,c.safe_rows) END::INTEGER AS safe_rows
            FROM p CROSS JOIN a CROSS JOIN b CROSS JOIN c""",
        "create_output": "CREATE TEMP TABLE {{output}} (seq BIGINT, value DOUBLE, offset_value DOUBLE)",
        "append_first": """INSERT INTO {{output}} SELECT last_seq,
            CASE WHEN origin_price = 0 THEN offset_value ELSE origin_price END, offset_value FROM {{state}}""",
        "append_segment": "INSERT INTO {{output}} SELECT seq,value,offset_value FROM {{work}}",
        "update_state": """UPDATE {{state}} SET last_seq=w.seq, offset_value=w.offset_value
            FROM (SELECT seq,offset_value FROM {{work}} ORDER BY seq DESC LIMIT 1) w""",
        "read_smoothing_limits": ControlReadStep(
            "SELECT safe_rows FROM {{parameters}}",
            ("parameters",), (), (("safe_rows", "INTEGER"),), 1),
        "read_segment_bounds": ControlReadStep(
            """WITH endpoint AS (SELECT CAST(? AS BIGINT) AS new_last_seq), bounds AS (
                SELECT s.last_seq,least(s.last_seq+p.safe_rows,e.new_last_seq)::BIGINT AS next_end
                FROM {{state}} s CROSS JOIN {{parameters}} p CROSS JOIN endpoint e)
                SELECT last_seq,next_end,(next_end-last_seq)::INTEGER AS segment_rows FROM bounds""",
            ("state", "parameters"), (int,),
            (("last_seq", "BIGINT"), ("next_end", "BIGINT"), ("segment_rows", "INTEGER")), 2),
    })

    def dependencies(self):
        return ()

    def input_requirement(self, session, max_input_rows):
        series = session.series_input
        fields = frozenset({series.column}) if series.producer is None else frozenset()
        return HistoryRequirement(fields, 0, 0, False, ("last_seq", "origin_price", "offset_value"),
                                  SERIES_DEFINITION.initialization)

    def prepare(self, session):
        period = dict(self.parameters)["period"]
        limits = session.series_input.segment_periods
        group = (*limits, *((period,) * (3 - len(limits))))
        bindings = tuple(item for n in (period, *group) for item in (n, "ema"))
        parameters = session.declare_owned_table("parameters")
        smoothing = session.sql_templates["smoothing_parameters.sql"].rstrip().removesuffix(";")
        sql = self.FIXED_SQL_STEPS["create_parameters"].replace("{{smoothing}}", smoothing)
        session.execute(SqlStep("create_parameters", render_sql(sql, tables={"parameters": parameters}),
                                bindings, (), (parameters,), 4))
        session.read_control_row("read_smoothing_limits")

    def consume(self, batch, session):
        series = session.series_input
        upstream = session.dependencies.get("_series")
        source = batch.table_name if upstream is None else upstream.table_name
        source_rows = batch.new_row_count + (batch.history_rows if upstream is None else 0)
        column = {"column": series.column}
        output = session.declare_owned_table("output")
        parameters = session.table_roles["parameters"][0]
        state = session.table_roles["state"][0]
        sql = render_sql(self.FIXED_SQL_STEPS["create_output"], tables={"output": output})
        session.execute(SqlStep("create_output", sql, (), (), (output,), 0))
        expected_last = batch.new_first_seq - 1
        if not session.initialized:
            session.declare_owned_table("state")
            sql = render_sql(session.sql_templates["ema_first.sql"], tables={"state": state, "input": source},
                             columns=column)
            session.execute(SqlStep("ema_first", sql, (series.centered, series.centered, batch.new_first_seq),
                                    (source,), (state,), source_rows))
            sql = render_sql(self.FIXED_SQL_STEPS["append_first"], tables={"state": state, "output": output})
            session.execute(SqlStep("append_first", sql, (), (state,), (output,), 1))
            session.initialized = True
            expected_last = batch.new_first_seq

        while expected_last < batch.new_last_seq:
            last, end, size = session.read_control_row("read_segment_bounds", (batch.new_last_seq,))
            if last != expected_last or size == 0:
                session._control_error("read_segment_bounds", "control_bounds")
            work = session.declare_owned_table("work")
            sql = render_sql(session.sql_templates["ema_segment.sql"], tables={
                "input": source, "state": state, "parameters": parameters, "work": work,
            }, columns=column)
            stats = session.execute(SqlStep("ema_segment", sql, (end,), (source, state, parameters),
                                            (work,), source_rows + 2))
            if stats.output_rows != size:
                raise CalculationExecutionError("EMA segment did not produce the expected positions")
            sql = render_sql(self.FIXED_SQL_STEPS["append_segment"], tables={"output": output, "work": work})
            session.execute(SqlStep("append_segment", sql, (), (work,), (output,), size))
            sql = render_sql(self.FIXED_SQL_STEPS["update_state"], tables={"work": work, "state": state})
            session.execute(SqlStep("update_state", sql, (), (work, state), (state,), size + 1))
            session.drop_owned_table(work)
            expected_last = end
        return CalculationOutput(output, SERIES_DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        release_smoothing_tables(session)
