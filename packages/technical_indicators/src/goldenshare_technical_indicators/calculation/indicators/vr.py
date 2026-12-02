"""Volume ratio using rising, falling, and unchanged closes."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, Dependency, OutputField, ParameterSpec, SqlStep
from ..history import HistoryRequirement
from ..sql_templates import render_sql
from .atr import STOCK_DAILY_SOURCES
from .rolling_sum import rolling_sum_dependency
from .rsi import CHANGE_DEFINITION

VOLUME_COLUMNS = ("up_volume", "down_volume", "flat_volume")
VOLUME_DEFINITION = CalculationDefinition(
    calculation_id="volume_by_direction", algorithm_version="1.0.0", public=False,
    description="按收盘涨跌和平盘分组的单根成交量",
    parameter_specs=(), input_fields=frozenset({"volume"}),
    output_fields=tuple(OutputField(name, name, "DOUBLE", True, "缺前收或成交量时为空")
                        for name in VOLUME_COLUMNS),
    initialization="首根或缺量时为空", history_rule="收盘涨跌由依赖提供",
    units=tuple((name, "shares") for name in VOLUME_COLUMNS),
)
DEFINITION = CalculationDefinition(
    calculation_id="vr", algorithm_version="1.0.0", description="上涨与下跌成交量的比率，平盘量各分一半",
    parameter_specs=(ParameterSpec("period", "positive_integer", 26),), input_fields=VOLUME_DEFINITION.input_fields,
    output_fields=(OutputField("value", "value", "DOUBLE", True, "完整方向窗口且分母非零时出值"),),
    initialization="完整方向窗口后可计算", history_rule="周期根前置行情",
    units=(("value", "dimensionless"),), supported_periods=(), additional_sources=STOCK_DAILY_SOURCES,
)


@dataclass(frozen=True, slots=True)
class VolumeByDirectionCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_volume_by_direction", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "volume_by_direction": """CREATE TEMP TABLE {{output}} AS
            SELECT c.seq,
              CASE WHEN c.gain IS NOT NULL AND c.loss IS NOT NULL AND p.volume IS NOT NULL
                   THEN CASE WHEN c.gain > 0 THEN p.volume ELSE 0.0 END END AS up_volume,
              CASE WHEN c.gain IS NOT NULL AND c.loss IS NOT NULL AND p.volume IS NOT NULL
                   THEN CASE WHEN c.loss > 0 THEN p.volume ELSE 0.0 END END AS down_volume,
              CASE WHEN c.gain IS NOT NULL AND c.loss IS NOT NULL AND p.volume IS NOT NULL
                   THEN CASE WHEN c.gain = 0 AND c.loss = 0 THEN p.volume ELSE 0.0 END END AS flat_volume
            FROM {{changes}} c JOIN {{price}} p USING (seq)""",
    })

    def dependencies(self):
        return (Dependency("changes", CHANGE_DEFINITION.calculation_id, CHANGE_DEFINITION.algorithm_version, ()),)

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(VOLUME_DEFINITION.input_fields, 0, 0, False, (), VOLUME_DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        changes = session.dependencies["changes"].table_name
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["volume_by_direction"],
                         tables={"changes": changes, "price": batch.table_name, "output": output})
        session.execute(SqlStep("volume_by_direction", sql, (), (changes, batch.table_name), (output,),
                                2 * batch.new_row_count + batch.history_rows))
        return CalculationOutput(output, VOLUME_DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)


@dataclass(frozen=True, slots=True)
class VRCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_vr", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "vr": """CREATE TEMP TABLE {{output}} AS
            SELECT u.seq, CASE WHEN d.value + f.value / 2.0 <> 0
                THEN 100.0 * (u.value + f.value / 2.0) / (d.value + f.value / 2.0) END::DOUBLE AS value
            FROM {{up_volume}} u JOIN {{down_volume}} d USING (seq) JOIN {{flat_volume}} f USING (seq)""",
    })

    def dependencies(self):
        period = dict(self.parameters)["period"]
        volume = Dependency("volume", VOLUME_DEFINITION.calculation_id, VOLUME_DEFINITION.algorithm_version, ())
        return tuple(rolling_sum_dependency(role, period, volume, role) for role in VOLUME_COLUMNS)

    def input_requirement(self, session, max_input_rows):
        period = dict(self.parameters)["period"]
        return HistoryRequirement(DEFINITION.input_fields, 0, period, False, (), DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        tables = {role: session.dependencies[role].table_name for role in VOLUME_COLUMNS}
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["vr"], tables={**tables, "output": output})
        session.execute(SqlStep("vr", sql, (), tuple(tables.values()), (output,), 3 * batch.new_row_count))
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)
