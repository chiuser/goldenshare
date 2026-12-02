"""Money Flow Index using signed typical-price turnover."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, Dependency, OutputField, ParameterSpec, SqlStep
from ..history import HistoryRequirement
from ..sql_templates import render_sql
from . import adjacent_typical_price
from .atr import STOCK_DAILY_SOURCES
from .rolling_sum import rolling_sum_dependency

FLOW_DEFINITION = CalculationDefinition(
    calculation_id="money_flow", algorithm_version="1.0.0", public=False,
    description="按典型价方向分组的单根量价",
    parameter_specs=(), input_fields=frozenset({"volume"}),
    output_fields=tuple(OutputField(name, name, "DOUBLE", True, "缺前典型价或成交量时为空")
                        for name in ("positive_flow", "negative_flow")),
    initialization="首根或缺量时为空", history_rule="上一根典型价由依赖提供",
    units=tuple((name, "CNY") for name in ("positive_flow", "negative_flow")),
)
DEFINITION = CalculationDefinition(
    calculation_id="mfi", algorithm_version="1.0.0", description="上涨方向量价占两组量价和的比例",
    parameter_specs=(ParameterSpec("period", "positive_integer", 14),), input_fields=FLOW_DEFINITION.input_fields,
    output_fields=(OutputField("value", "value", "DOUBLE", True, "完整方向窗口且总量价非零后出值"),),
    initialization="完整方向窗口后可计算", history_rule="周期根前置行情",
    units=(("value", "dimensionless"),), supported_periods=(), additional_sources=STOCK_DAILY_SOURCES,
)


@dataclass(frozen=True, slots=True)
class MoneyFlowCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_money_flow", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "money_flow": """CREATE TEMP TABLE {{output}} AS
            SELECT t.seq,
              CASE WHEN t.previous IS NULL OR p.volume IS NULL THEN NULL
                   WHEN t.value > t.previous THEN t.value * p.volume ELSE 0.0 END AS positive_flow,
              CASE WHEN t.previous IS NULL OR p.volume IS NULL THEN NULL
                   WHEN t.value < t.previous THEN t.value * p.volume ELSE 0.0 END AS negative_flow
            FROM {{pair}} t JOIN {{price}} p USING (seq)""",
    })

    def dependencies(self):
        pair = adjacent_typical_price.DEFINITION
        return (Dependency("pair", pair.calculation_id, pair.algorithm_version, ()),)

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(FLOW_DEFINITION.input_fields, 0, 0, False, (), FLOW_DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        pair = session.dependencies["pair"].table_name
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["money_flow"],
                         tables={"pair": pair, "price": batch.table_name, "output": output})
        session.execute(SqlStep("money_flow", sql, (), (pair, batch.table_name), (output,),
                                2 * batch.new_row_count + batch.history_rows))
        return CalculationOutput(output, FLOW_DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)


@dataclass(frozen=True, slots=True)
class MFICalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_mfi", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "mfi": """CREATE TEMP TABLE {{output}} AS
            SELECT p.seq, CASE WHEN p.value + n.value <> 0
                THEN 100.0 * p.value / (p.value + n.value) END::DOUBLE AS value
            FROM {{positive}} p JOIN {{negative}} n USING (seq)""",
    })

    def dependencies(self):
        period = dict(self.parameters)["period"]
        flow = Dependency("flow", FLOW_DEFINITION.calculation_id, FLOW_DEFINITION.algorithm_version, ())
        return (rolling_sum_dependency("positive", period, flow, "positive_flow"),
                rolling_sum_dependency("negative", period, flow, "negative_flow"))

    def input_requirement(self, session, max_input_rows):
        period = dict(self.parameters)["period"]
        return HistoryRequirement(DEFINITION.input_fields, 0, period, False, (), DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        positive, negative = (session.dependencies[role].table_name for role in ("positive", "negative"))
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["mfi"],
                         tables={"positive": positive, "negative": negative, "output": output})
        session.execute(SqlStep("mfi", sql, (), (positive, negative), (output,), 2 * batch.new_row_count))
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)
