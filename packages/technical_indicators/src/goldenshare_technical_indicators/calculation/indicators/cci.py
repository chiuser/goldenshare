"""Commodity Channel Index over one complete typical-price window."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, Dependency, OutputField, ParameterSpec, SqlStep
from ..derived_window import WINDOW_STEPS, build_window, prepare_tail, retain_tail
from ..history import HistoryRequirement
from ..smoothing import release_smoothing_tables
from ..sql_templates import render_sql
from .atr import STOCK_DAILY_SOURCES
from .keltner_channel import TYPICAL_PRICE_DEFINITION

DEFINITION = CalculationDefinition(
    calculation_id="cci", algorithm_version="1.0.0", description="典型价相对同窗均值的偏离",
    parameter_specs=(ParameterSpec("period", "positive_integer", 14),),
    input_fields=TYPICAL_PRICE_DEFINITION.input_fields,
    output_fields=(OutputField("value", "value", "DOUBLE", True, "完整窗口后出值，平价返回零"),),
    initialization="首个完整典型价窗口", history_rule="周期减一根前置行情",
    units=(("value", "dimensionless"),), supported_periods=(), additional_sources=STOCK_DAILY_SOURCES,
)


@dataclass(frozen=True, slots=True)
class CCICalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ("cci_window.sql",)
    TABLE_ROLES: ClassVar = MappingProxyType({
        "tail": ("ti_cci_tail", "state"),
        "window_input": ("ti_cci_window", "batch"),
        "output": ("ti_cci_output", "batch"),
    })
    FIXED_SQL_STEPS: ClassVar = WINDOW_STEPS

    def dependencies(self):
        typical = TYPICAL_PRICE_DEFINITION
        return (Dependency("typical", typical.calculation_id, typical.algorithm_version, ()),)

    def input_requirement(self, session, max_input_rows):
        preceding = dict(self.parameters)["period"] - 1
        return HistoryRequirement(DEFINITION.input_fields, 0, preceding, False, ("value",), DEFINITION.initialization)

    def prepare(self, session):
        prepare_tail(session)

    def consume(self, batch, session):
        preceding = dict(self.parameters)["period"] - 1
        input_rows = batch.new_row_count + min(preceding, batch.new_first_seq - 1)
        source = session.dependencies["typical"].table_name
        window = build_window(session, source, "value", input_rows)
        output = session.declare_owned_table("output")
        sql = render_sql(session.sql_templates["cci_window.sql"], tables={"window": window, "output": output},
                         integers={"preceding": preceding})
        session.execute(SqlStep("cci_window", sql, (batch.new_first_seq, batch.new_last_seq),
                                (window,), (output,), input_rows))
        retain_tail(session, window, preceding, input_rows)
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        release_smoothing_tables(session)
