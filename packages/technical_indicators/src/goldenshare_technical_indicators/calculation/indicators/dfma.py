"""Difference of two shared close means and its simple-average signal."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, Dependency, OutputField, ParameterSpec, SqlStep
from ..history import HistoryRequirement
from ..sql_templates import render_sql
from .atr import STOCK_DAILY_SOURCES
from .moving_average import WINDOW_MEAN_DEFINITION
from .series_sma import ValueAndSignalCalculation

VALUE_DEFINITION = CalculationDefinition(
    calculation_id="dfma_difference", algorithm_version="1.0.0", public=False,
    description="短收盘均线减长收盘均线",
    parameter_specs=(ParameterSpec("fast", "positive_integer", 10), ParameterSpec("slow", "positive_integer", 50)),
    input_fields=frozenset(),
    output_fields=(OutputField("value", "value", "DOUBLE", True, "两条均线均有效时出值"),),
    initialization="长均线窗口完整后出值", history_rule="长均线周期减一根前置行情",
    units=(("value", "source_price_unit"),), parameter_relations=(("fast", "slow"),),
)
DEFINITION = CalculationDefinition(
    calculation_id="dfma", algorithm_version="1.0.0", description="长短简单均线差及其简单平均",
    parameter_specs=(*VALUE_DEFINITION.parameter_specs, ParameterSpec("signal", "positive_integer", 10)),
    input_fields=VALUE_DEFINITION.input_fields,
    output_fields=(*VALUE_DEFINITION.output_fields, OutputField("signal", "signal", "DOUBLE", True, "完整窗口后出值")),
    initialization="主线与伴随线在各自窗口完整时出值",
    history_rule="长均线周期加伴随周期减二根前置行情",
    units=(*VALUE_DEFINITION.units, ("signal", "source_price_unit")),
    parameter_relations=VALUE_DEFINITION.parameter_relations,
    supported_periods=(), additional_sources=STOCK_DAILY_SOURCES,
)


@dataclass(frozen=True, slots=True)
class DFMADifferenceCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_dfma_difference", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "dfma_difference": """CREATE TEMP TABLE {{output}} AS
            SELECT f.seq, (f.value - s.value)::DOUBLE AS value
            FROM {{fast}} f JOIN {{slow}} s USING (seq)""",
    })

    def dependencies(self):
        mean = WINDOW_MEAN_DEFINITION
        return tuple(Dependency(name, mean.calculation_id, mean.algorithm_version, (("period", period),))
                     for name, period in self.parameters)

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(VALUE_DEFINITION.input_fields, 0, dict(self.parameters)["slow"] - 1,
                                  False, (), VALUE_DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        fast, slow = (session.dependencies[role].table_name for role in ("fast", "slow"))
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["dfma_difference"], tables={"fast": fast, "slow": slow, "output": output})
        session.execute(SqlStep("dfma_difference", sql, (), (fast, slow), (output,), 2 * batch.new_row_count))
        return CalculationOutput(output, VALUE_DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name, cleanup=True)


def create_calculation(parameters):
    return ValueAndSignalCalculation(parameters, DEFINITION, VALUE_DEFINITION, dict(parameters)["slow"] - 1)
