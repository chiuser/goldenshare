"""Public ATR backed by the shared Wilder calculation."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, Dependency, OutputField, ParameterSpec, SqlStep
from ..history import HistoryRequirement
from ..smoothing import WARMUP_CONTROL, read_price_warmup, release_smoothing_tables
from ..sql_templates import render_sql
from . import true_range
from .wilder import wilder_dependency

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
    SQL_FILES: ClassVar = ("smoothing_parameters.sql", "smoothing_warmup.sql")
    TABLE_ROLES: ClassVar = MappingProxyType({
        "parameters": ("ti_atr_parameters", "state"),
        "warmup": ("ti_atr_warmup", "state"),
    })
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "create_parameters": "CREATE TEMP TABLE {{target}} AS {{smoothing}}",
        "read_warmup_rows": WARMUP_CONTROL,
    })

    def dependencies(self):
        definition = true_range.DEFINITION
        ranges = Dependency("range", definition.calculation_id, definition.algorithm_version, ())
        return (wilder_dependency("average", dict(self.parameters)["period"], ranges, "value"),)

    def prepare(self, session):
        parameters = session.declare_owned_table("parameters")
        smoothing = session.sql_templates["smoothing_parameters.sql"].rstrip().removesuffix(";")
        sql = self.FIXED_SQL_STEPS["create_parameters"].replace("{{smoothing}}", smoothing)
        session.execute(SqlStep("create_parameters", render_sql(sql, tables={"target": parameters}),
                                (dict(self.parameters)["period"], "wilder"), (), (parameters,), 1))

    def input_requirement(self, session, max_input_rows):
        rows, origin = read_price_warmup(session, dict(self.parameters)["period"], max_input_rows)
        return HistoryRequirement(DEFINITION.input_fields, 1, rows, origin, (), DEFINITION.initialization)

    def consume(self, batch, session):
        result = session.dependencies["average"]
        return CalculationOutput(result.table_name, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        pass

    def release(self, session):
        release_smoothing_tables(session)
