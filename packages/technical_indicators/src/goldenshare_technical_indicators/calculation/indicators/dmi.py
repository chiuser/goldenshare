"""Directional movement and trend strength from shared Wilder calculations."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, Dependency, OutputField, ParameterSpec, SqlStep
from ..history import HistoryRequirement
from ..smoothing import wilder_warmup
from ..sql_templates import render_sql
from . import atr
from .wilder import wilder_dependency

MOVEMENT_DEFINITION = CalculationDefinition(
    calculation_id="directional_movement", algorithm_version="1.0.0", public=False,
    description="相邻最高、最低价的方向变动",
    parameter_specs=(), input_fields=frozenset({"high", "low"}),
    output_fields=tuple(OutputField(name, name, "DOUBLE", True, "首根缺前值时为空")
                        for name in ("plus_dm", "minus_dm")),
    initialization="缺上一根行情时为空", history_rule="保留一根前置行情",
    units=tuple((name, "source_price_unit") for name in ("plus_dm", "minus_dm")),
)
_DIRECTIONAL_FIELDS = tuple(OutputField(name, name, "DOUBLE", True, "完整方向变动与 ATR 种子后出值")
                            for name in ("plus_di", "minus_di"))
INDEX_DEFINITION = CalculationDefinition(
    calculation_id="directional_index", algorithm_version="1.0.0", public=False,
    description="基于平滑方向变动与 ATR 的两条 DI 和 DX",
    parameter_specs=(ParameterSpec("period", "positive_integer", 14),), input_fields=frozenset(),
    output_fields=(*_DIRECTIONAL_FIELDS, OutputField("dx", "dx", "DOUBLE", True, "两条 DI 出值后计算")),
    initialization="完整方向变动和 ATR 种子后出值", history_rule="同周期 ATR 及调用算子共同声明",
    units=tuple((name, "dimensionless") for name in ("plus_di", "minus_di", "dx")),
)
DEFINITION = CalculationDefinition(
    calculation_id="dmi", algorithm_version="1.0.0", description="方向指标与 Wilder 平滑的趋势强度",
    parameter_specs=(ParameterSpec("di_period", "positive_integer", 14),
                     ParameterSpec("adx_period", "positive_integer", 14)),
    input_fields=atr.DEFINITION.input_fields,
    output_fields=(*_DIRECTIONAL_FIELDS, OutputField("adx", "adx", "DOUBLE", True, "DX 平滑种子完成后出值")),
    initialization="DI 在方向变动和 ATR 种子完成后出值，ADX 等待 DX 种子",
    history_rule="合并两层 Wilder 前置与现有同周期 ATR 的历史",
    units=tuple((name, "dimensionless") for name in ("plus_di", "minus_di", "adx")),
    supported_periods=(), additional_sources=atr.STOCK_DAILY_SOURCES,
)


@dataclass(frozen=True, slots=True)
class DirectionalMovementCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_directional_movement", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "directional_movement": """CREATE TEMP TABLE {{output}} AS
            WITH movement AS (
                SELECT seq, high - lag(high) OVER by_seq AS upward,
                       lag(low) OVER by_seq - low AS downward
                FROM {{price}} WINDOW by_seq AS (ORDER BY seq)
            )
            SELECT seq, CASE WHEN upward IS NULL THEN NULL
                        WHEN upward > downward AND upward > 0 THEN upward ELSE 0.0 END AS plus_dm,
                   CASE WHEN downward IS NULL THEN NULL
                        WHEN downward > upward AND downward > 0 THEN downward ELSE 0.0 END AS minus_dm
            FROM movement WHERE seq BETWEEN ? AND ?""",
    })

    def dependencies(self):
        return ()

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(MOVEMENT_DEFINITION.input_fields, 1, 1, False, (),
                                  MOVEMENT_DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["directional_movement"],
                         tables={"price": batch.table_name, "output": output})
        session.execute(SqlStep("directional_movement", sql, (batch.new_first_seq, batch.new_last_seq),
                                (batch.table_name,), (output,), batch.new_row_count + batch.history_rows))
        return CalculationOutput(output, MOVEMENT_DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)


@dataclass(frozen=True, slots=True)
class DirectionalIndexCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_directional_index", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "directional_index": """CREATE TEMP TABLE {{output}} AS
            WITH ratios AS (
                SELECT p.seq,
                    CASE WHEN p.value IS NULL OR a.value IS NULL THEN NULL
                         WHEN a.value = 0 THEN 0.0 ELSE 100.0 * p.value / a.value END AS plus_di,
                    CASE WHEN m.value IS NULL OR a.value IS NULL THEN NULL
                         WHEN a.value = 0 THEN 0.0 ELSE 100.0 * m.value / a.value END AS minus_di
                FROM {{plus_dm}} p JOIN {{minus_dm}} m USING (seq) JOIN {{atr}} a USING (seq)
            )
            SELECT seq, plus_di, minus_di,
                CASE WHEN plus_di + minus_di = 0 THEN 0.0
                     ELSE 100.0 * abs(plus_di - minus_di) / (plus_di + minus_di) END AS dx
            FROM ratios""",
    })

    def dependencies(self):
        period = dict(self.parameters)["period"]
        movement = Dependency("movement", MOVEMENT_DEFINITION.calculation_id, MOVEMENT_DEFINITION.algorithm_version, ())
        ranges = Dependency("atr", atr.DEFINITION.calculation_id, atr.DEFINITION.algorithm_version, (("period", period),))
        return (wilder_dependency("plus_dm", period, movement, "plus_dm"),
                wilder_dependency("minus_dm", period, movement, "minus_dm"), ranges)

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(INDEX_DEFINITION.input_fields, 0, 0, False, (), INDEX_DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        output = session.declare_owned_table("output")
        roles = {role: session.dependencies[role].table_name for role in ("plus_dm", "minus_dm", "atr")}
        sql = render_sql(self.FIXED_SQL_STEPS["directional_index"], tables={**roles, "output": output})
        session.execute(SqlStep("directional_index", sql, (), tuple(roles.values()), (output,), 3 * batch.new_row_count))
        return CalculationOutput(output, INDEX_DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)


@dataclass(frozen=True, slots=True)
class DMICalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_dmi", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "dmi": """CREATE TEMP TABLE {{output}} AS
            SELECT d.seq, d.plus_di, d.minus_di, a.value AS adx
            FROM {{di}} d JOIN {{adx}} a USING (seq)""",
    })

    def dependencies(self):
        parameters = dict(self.parameters)
        index = Dependency("di", INDEX_DEFINITION.calculation_id, INDEX_DEFINITION.algorithm_version,
                           (("period", parameters["di_period"]),))
        return (index, wilder_dependency("adx", parameters["adx_period"], index, "dx"))

    def input_requirement(self, session, max_input_rows):
        parameters = dict(self.parameters)
        di, adx = parameters["di_period"], parameters["adx_period"]
        seed_history = di + adx - 1
        rows, origin = wilder_warmup(seed_history, max(di, adx), 270 - (14 + 14 - 1), max_input_rows)
        return HistoryRequirement(DEFINITION.input_fields, 0, rows, origin, (), DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        di, adx = (session.dependencies[role].table_name for role in ("di", "adx"))
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["dmi"], tables={"di": di, "adx": adx, "output": output})
        session.execute(SqlStep("dmi", sql, (), (di, adx), (output,), 2 * batch.new_row_count))
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)
