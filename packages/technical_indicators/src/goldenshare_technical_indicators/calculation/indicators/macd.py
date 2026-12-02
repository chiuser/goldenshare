"""MACD composes close-price EMA, DIF, and signal EMA."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters, _freeze_parameters
from ...errors import CalculationExecutionError
from ..calculation import (
    CalculationDefinition, CalculationOutput, ControlReadStep, Dependency, OutputField,
    ParameterSpec, SeriesInput, SqlStep,
)
from ..history import HistoryRequirement, PRICE_ABSOLUTE_BOUND
from ..smoothing import WARMUP_CONTROL, release_smoothing_tables
from ..sql_templates import render_sql
from .ema import ema_dependency

DEFINITION = CalculationDefinition(
    calculation_id="macd", algorithm_version="2.0.0", description="两EMA、DIF、DEA及两倍差值柱",
    parameter_specs=(ParameterSpec("fast", "positive_integer", 12), ParameterSpec("slow", "positive_integer", 26), ParameterSpec("signal", "positive_integer", 9)),
    input_fields=frozenset({"close"}),
    output_fields=tuple(OutputField(name, name, "DOUBLE", False, "首条DIF/DEA/柱严格0") for name in ("dif", "dea", "hist")),
    initialization="首个close初始化两EMA，DEA为0", history_rule="首输出前按参数求有限预热；达到来源真实起点时采用原初始化；批次不重置",
    units=tuple((name, "source_price_unit") for name in ("dif", "dea", "hist")),
    parameter_relations=(("fast", "slow"),),
)
DIF_DEFINITION = CalculationDefinition(
    calculation_id="macd_dif", algorithm_version="1.0.0", public=False,
    description="快慢均线在同一价格坐标下的差", parameter_specs=DEFINITION.parameter_specs,
    input_fields=DEFINITION.input_fields, output_fields=DEFINITION.output_fields[:1],
    initialization="首根两线偏移均为0", history_rule="使用 MACD 组合的预热",
    units=DEFINITION.units[:1], parameter_relations=DEFINITION.parameter_relations,
)


@dataclass(frozen=True, slots=True)
class MACDDIFCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_macd_dif_output", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "difference": """CREATE TEMP TABLE {{output}} AS
            SELECT f.seq, (f.offset_value-s.offset_value)::DOUBLE AS dif
            FROM {{fast}} f JOIN {{slow}} s USING (seq)""",
    })

    def dependencies(self):
        params = dict(self.parameters)
        periods = tuple(params[key] for key in ("fast", "slow", "signal"))
        series = SeriesInput("close", centered=True, segment_periods=periods)
        return (ema_dependency("fast", params["fast"], series),
                ema_dependency("slow", params["slow"], series))

    def prepare(self, session):
        pass

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(frozenset(), 0, 0, False, (), DIF_DEFINITION.initialization)

    def consume(self, batch, session):
        fast, slow = (session.dependencies[role].table_name for role in ("fast", "slow"))
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["difference"], tables={"fast": fast, "slow": slow, "output": output})
        session.execute(SqlStep("difference", sql, (), (fast, slow), (output,), 2 * batch.new_row_count))
        return CalculationOutput(output, DIF_DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        release_smoothing_tables(session)


@dataclass(frozen=True, slots=True)
class MACDCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    TABLE_ROLES: ClassVar = MappingProxyType({
        "parameters": ("ti_macd_parameters", "state"),
        "warmup": ("ti_macd_warmup", "state"),
        "output": ("ti_macd_output", "batch"),
    })
    SQL_FILES: ClassVar = ("smoothing_parameters.sql", "macd_warmup.sql")
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "create_parameters": """CREATE TEMP TABLE {{parameters}} AS
            WITH f AS ({{smoothing}}), s AS ({{smoothing}}), g AS ({{smoothing}})
            SELECT f.beta AS bf, s.beta AS bslow, g.alpha AS ag, g.beta AS bg,
                   CASE WHEN f.safe_rows IS NULL OR s.safe_rows IS NULL OR g.safe_rows IS NULL
                        THEN NULL ELSE least(f.safe_rows,s.safe_rows,g.safe_rows) END::INTEGER AS segment_rows
            FROM f CROSS JOIN s CROSS JOIN g""",
        "read_warmup_rows": WARMUP_CONTROL,
        "read_smoothing_limits": ControlReadStep(
            "SELECT segment_rows AS safe_rows FROM {{parameters}}",
            ("parameters",), (), (("safe_rows", "INTEGER"),), 1),
        "compose": """CREATE TEMP TABLE {{output}} AS
            SELECT d.seq, d.dif, a.value AS dea, (2.0 * (d.dif - a.value))::DOUBLE AS hist
            FROM {{dif}} d JOIN {{signal}} a USING (seq)""",
    })

    def __post_init__(self):
        object.__setattr__(self, "parameters", _freeze_parameters(self.parameters))

    def dependencies(self):
        params = dict(self.parameters)
        periods = tuple(params[key] for key in ("fast", "slow", "signal"))
        dif = Dependency("dif", DIF_DEFINITION.calculation_id, DIF_DEFINITION.algorithm_version, self.parameters)
        return (dif, ema_dependency("signal", params["signal"], SeriesInput("dif", dif, segment_periods=periods)))

    def prepare(self, session):
        parameters = session.declare_owned_table("parameters")
        smoothing = session.sql_templates["smoothing_parameters.sql"].rstrip().removesuffix(";")
        sql = self.FIXED_SQL_STEPS["create_parameters"].replace("{{smoothing}}", smoothing)
        values = dict(self.parameters)
        bindings = (values["fast"], "ema", values["slow"], "ema", values["signal"], "ema")
        session.execute(SqlStep("create_parameters", render_sql(sql, tables={"parameters": parameters}),
                                bindings, (), (parameters,), 3))
        session.read_control_row("read_smoothing_limits")

    def input_requirement(self, session, max_input_rows):
        warmup = session.declare_owned_table("warmup")
        parameters = session.table_roles["parameters"][0]
        try:
            stats = session.execute(SqlStep("macd_warmup",
                render_sql(session.sql_templates["macd_warmup.sql"],
                           tables={"parameters": parameters, "warmup": warmup}),
                (*session.recursive_warmup, PRICE_ABSOLUTE_BOUND, max_input_rows), (parameters,), (warmup,), 1))
            if stats.output_rows != 1:
                raise CalculationExecutionError("MACD warmup did not produce one result")
        except CalculationExecutionError as exc:
            if "warmup_search_not_terminated" in str(exc.__cause__):
                exc.reason, exc.step_name = "warmup_search_not_terminated", "macd_warmup"
            raise
        rows, origin = session.read_control_row("read_warmup_rows")
        if not origin and rows > max_input_rows:
            session._control_error("read_warmup_rows", "control_bounds")
        return HistoryRequirement(DEFINITION.input_fields, 0, rows, origin, (), DEFINITION.initialization)

    def consume(self, batch, session):
        dif, signal = (session.dependencies[role].table_name for role in ("dif", "signal"))
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["compose"], tables={"dif": dif, "signal": signal, "output": output})
        session.execute(SqlStep("compose", sql, (), (dif, signal), (output,), 2 * batch.new_row_count))
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        release_smoothing_tables(session)
