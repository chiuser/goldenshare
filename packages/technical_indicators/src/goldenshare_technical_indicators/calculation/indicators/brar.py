"""Stock AR and BR from complete windows around the open and previous close."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, Dependency, OutputField, ParameterSpec, SqlStep
from ..history import HistoryRequirement
from ..sql_templates import render_sql
from . import close_lag
from .atr import STOCK_DAILY_SOURCES
from .rolling_sum import rolling_sum_dependency

MOVEMENT_COLUMNS = ("ar_up", "ar_down", "br_up", "br_down")
MOVEMENT_DEFINITION = CalculationDefinition(
    calculation_id="brar_movement", algorithm_version="1.0.0", public=False,
    description="相对开盘价和前收盘价的当根上下幅度",
    parameter_specs=(), input_fields=frozenset({"open", "high", "low"}),
    output_fields=(
        OutputField("ar_up", "ar_up", "DOUBLE", False, "最高减开盘"),
        OutputField("ar_down", "ar_down", "DOUBLE", False, "开盘减最低"),
        OutputField("br_up", "br_up", "DOUBLE", True, "最高减前收后取非负值，缺前收时为空"),
        OutputField("br_down", "br_down", "DOUBLE", True, "前收减最低后取非负值，缺前收时为空"),
    ),
    initialization="AR 使用当前根，BR 需要实际前收盘价", history_rule="由前收依赖提供一根历史",
    units=tuple((name, "source_price_unit") for name in MOVEMENT_COLUMNS),
)
DEFINITION = CalculationDefinition(
    calculation_id="brar", algorithm_version="1.0.0", description="以开盘和前收为基准的上下幅度比率",
    parameter_specs=(ParameterSpec("period", "positive_integer", 26),), input_fields=MOVEMENT_DEFINITION.input_fields,
    output_fields=tuple(OutputField(name, name, "DOUBLE", True, "本线窗口完整且向下幅度非零时出值")
                        for name in ("ar", "br")),
    initialization="AR 和 BR 分别按各自窗口和分母出值", history_rule="AR 前置周期减一根，BR 前置周期根",
    units=(("ar", "dimensionless"), ("br", "dimensionless")),
    supported_periods=(), additional_sources=STOCK_DAILY_SOURCES,
)


@dataclass(frozen=True, slots=True)
class BRARMovementCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_brar_movement", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "brar_movement": """CREATE TEMP TABLE {{output}} AS
            SELECT c.seq, p.high - p.open AS ar_up, p.open - p.low AS ar_down,
              CASE WHEN c.previous IS NOT NULL THEN greatest(p.high - c.previous, 0.0) END AS br_up,
              CASE WHEN c.previous IS NOT NULL THEN greatest(c.previous - p.low, 0.0) END AS br_down
            FROM {{lag}} c JOIN {{price}} p USING (seq)""",
    })

    def dependencies(self):
        lag = close_lag.DEFINITION
        return (Dependency("lag", lag.calculation_id, lag.algorithm_version, (("period", 1),)),)

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(MOVEMENT_DEFINITION.input_fields, 0, 0, False, (),
                                  MOVEMENT_DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        lag = session.dependencies["lag"].table_name
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["brar_movement"],
                         tables={"lag": lag, "price": batch.table_name, "output": output})
        session.execute(SqlStep("brar_movement", sql, (), (lag, batch.table_name), (output,),
                                2 * batch.new_row_count + batch.history_rows))
        return CalculationOutput(output, MOVEMENT_DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)


@dataclass(frozen=True, slots=True)
class BRARCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_brar", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "brar": """CREATE TEMP TABLE {{output}} AS
            SELECT au.seq, 100.0 * au.value / NULLIF(ad.value, 0.0) AS ar,
                           100.0 * bu.value / NULLIF(bd.value, 0.0) AS br
            FROM {{ar_up}} au JOIN {{ar_down}} ad USING (seq)
            JOIN {{br_up}} bu USING (seq) JOIN {{br_down}} bd USING (seq)""",
    })

    def dependencies(self):
        period = dict(self.parameters)["period"]
        movement = Dependency("movement", MOVEMENT_DEFINITION.calculation_id, MOVEMENT_DEFINITION.algorithm_version, ())
        return tuple(rolling_sum_dependency(role, period, movement, role) for role in MOVEMENT_COLUMNS)

    def input_requirement(self, session, max_input_rows):
        period = dict(self.parameters)["period"]
        return HistoryRequirement(DEFINITION.input_fields, 0, period, False, (), DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        tables = {role: session.dependencies[role].table_name for role in MOVEMENT_COLUMNS}
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["brar"], tables={**tables, "output": output})
        session.execute(SqlStep("brar", sql, (), tuple(tables.values()), (output,), 4 * batch.new_row_count))
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)
