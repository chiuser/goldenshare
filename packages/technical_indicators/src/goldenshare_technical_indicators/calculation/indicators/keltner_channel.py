"""Keltner channels composed from typical-price EMA and Wilder ATR."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, Dependency, OutputField, ParameterSpec, SeriesInput, SqlStep
from ..history import HistoryRequirement, PRICE_LINE_INITIALIZATION_ERROR_BUDGET
from ..smoothing import WARMUP_CONTROL, read_price_warmup, release_smoothing_tables
from ..sql_templates import render_sql
from . import atr
from .ema import ema_dependency

TYPICAL_PRICE_DEFINITION = CalculationDefinition(
    calculation_id="typical_price", algorithm_version="1.0.0", public=False,
    description="最高、最低和收盘价的均值", parameter_specs=(),
    input_fields=frozenset({"high", "low", "close"}),
    output_fields=(OutputField("value", "value", "DOUBLE", False, "每根行情均有典型价"),),
    initialization="从首根行情计算", history_rule="无前置历史",
    units=(("value", "source_price_unit"),),
)
DEFINITION = CalculationDefinition(
    calculation_id="ktn", algorithm_version="1.0.0", description="典型价 EMA 与 Wilder ATR 肯特纳通道",
    parameter_specs=(ParameterSpec("ema_period", "positive_integer", 20),
                     ParameterSpec("atr_period", "positive_integer", 10),
                     ParameterSpec("multiplier", "finite_nonnegative", 2)),
    input_fields=TYPICAL_PRICE_DEFINITION.input_fields,
    output_fields=(
        OutputField("middle", "middle", "DOUBLE", False, "典型价 EMA 从首根起算"),
        OutputField("upper", "upper", "DOUBLE", True, "ATR 有值时出值"),
        OutputField("lower", "lower", "DOUBLE", True, "ATR 有值时出值"),
    ),
    initialization="中轨从首根起算，上下轨等待 ATR 出值",
    history_rule="合并 EMA 和经倍数缩放的 ATR 的预热",
    units=tuple((name, "source_price_unit") for name in ("middle", "upper", "lower")),
    supported_periods=(), additional_sources=atr.STOCK_DAILY_SOURCES,
)


@dataclass(frozen=True, slots=True)
class TypicalPriceCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_typical_price", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "typical_price": """CREATE TEMP TABLE {{output}} AS
            SELECT seq, ((high+low+close)/3)::DOUBLE AS value
            FROM {{price}} WHERE seq BETWEEN ? AND ?""",
    })

    def dependencies(self):
        return ()

    def prepare(self, session):
        pass

    def input_requirement(self, session, max_input_rows):
        definition = TYPICAL_PRICE_DEFINITION
        return HistoryRequirement(definition.input_fields, 0, 0, False, (), definition.initialization)

    def consume(self, batch, session):
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["typical_price"], tables={"price": batch.table_name, "output": output})
        session.execute(SqlStep("typical_price", sql, (batch.new_first_seq, batch.new_last_seq),
                                (batch.table_name,), (output,), batch.new_row_count + batch.history_rows))
        return CalculationOutput(output, TYPICAL_PRICE_DEFINITION.output_fields,
                                 batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        release_smoothing_tables(session)


@dataclass(frozen=True, slots=True)
class KeltnerChannelCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ("smoothing_parameters.sql", "smoothing_warmup.sql")
    TABLE_ROLES: ClassVar = MappingProxyType({
        "ema_parameters": ("ti_ktn_ema_parameters", "state"),
        "atr_parameters": ("ti_ktn_atr_parameters", "state"),
        "warmup": ("ti_ktn_warmup", "state"),
        "output": ("ti_ktn_output", "batch"),
    })
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "create_parameters": "CREATE TEMP TABLE {{target}} AS {{smoothing}}",
        "read_warmup_rows": WARMUP_CONTROL,
        "compose": """CREATE TEMP TABLE {{output}} AS
            SELECT e.seq, e.value AS middle, (e.value+?*a.value)::DOUBLE AS upper,
                   (e.value-?*a.value)::DOUBLE AS lower
            FROM {{ema}} e JOIN {{atr}} a USING (seq)""",
    })

    def dependencies(self):
        params = dict(self.parameters)
        typical = TYPICAL_PRICE_DEFINITION
        price = Dependency("typical", typical.calculation_id, typical.algorithm_version, ())
        average = ema_dependency("ema", params["ema_period"], SeriesInput("value", price, centered=True))
        width = Dependency("atr", atr.DEFINITION.calculation_id, atr.DEFINITION.algorithm_version,
                           (("period", params["atr_period"]),))
        return average, width

    def prepare(self, session):
        params = dict(self.parameters)
        smoothing = session.sql_templates["smoothing_parameters.sql"].rstrip().removesuffix(";")
        template = self.FIXED_SQL_STEPS["create_parameters"].replace("{{smoothing}}", smoothing)
        for role, period, method in (
            ("ema_parameters", params["ema_period"], "ema"),
            ("atr_parameters", params["atr_period"], "wilder"),
        ):
            table = session.declare_owned_table(role)
            sql = render_sql(template, tables={"target": table})
            session.execute(SqlStep("create_parameters", sql, (period, method), (), (table,), 1))

    def input_requirement(self, session, max_input_rows):
        params = dict(self.parameters)
        tolerance = PRICE_LINE_INITIALIZATION_ERROR_BUDGET / (1 + params["multiplier"])
        middle, middle_origin = read_price_warmup(session, 0, max_input_rows, tolerance,
                                                  parameter_role="ema_parameters")
        width, width_origin = read_price_warmup(session, params["atr_period"], max_input_rows, tolerance,
                                                parameter_role="atr_parameters")
        origin = middle_origin or width_origin
        return HistoryRequirement(DEFINITION.input_fields, 0, None if origin else max(middle, width),
                                  origin, (), DEFINITION.initialization)

    def consume(self, batch, session):
        mid, width = (session.dependencies[role].table_name for role in ("ema", "atr"))
        output = session.declare_owned_table("output")
        multiple = dict(self.parameters)["multiplier"]
        sql = render_sql(self.FIXED_SQL_STEPS["compose"], tables={"ema": mid, "atr": width, "output": output})
        session.execute(SqlStep("compose", sql, (multiple, multiple), (mid, width), (output,),
                                2 * batch.new_row_count))
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        release_smoothing_tables(session)
