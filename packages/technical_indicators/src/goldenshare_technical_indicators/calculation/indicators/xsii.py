"""Four XSII stock channel tracks with a bounded start for the adaptive mean."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters
from ..calculation import CalculationDefinition, CalculationOutput, Dependency, OutputField, SeriesInput, SqlStep
from ..history import HistoryRequirement
from ..smoothing import release_smoothing_tables
from ..sql_templates import render_sql
from . import moving_average, series_sma
from .atr import STOCK_DAILY_SOURCES
from .rolling_sum import rolling_sum_dependency

WARMUP_ROWS = 750
SHORT_PERIOD = 5
WEIGHT_PERIOD = 20

WEIGHTED_PRICE_DEFINITION = CalculationDefinition(
    calculation_id="xsii_weighted_price", algorithm_version="1.0.0", public=False,
    description="薛斯通道加权价", parameter_specs=(), input_fields=frozenset({"high", "low", "close"}),
    output_fields=(OutputField("value", "value", "DOUBLE", False, "逐根计算"),),
    initialization="从首根行情起计算", history_rule="只使用当前行情",
    units=(("value", "source_price_unit"),),
)
DMA_DEFINITION = CalculationDefinition(
    calculation_id="xsii_dma", algorithm_version="1.0.0", public=False,
    description="使用加权价相对收盘均值偏差作为权重的动态移动平均",
    parameter_specs=(), input_fields=frozenset({"close"}),
    output_fields=(OutputField("value", "value", "DOUBLE", True, "递推起点之前或完整收盘均值为零时为空"),),
    initialization="从预热起点开始，前 19 根以收盘价作为中值",
    history_rule="从目标页首之前 750 根起算，历史不足时使用可用起点",
    units=(("value", "source_price_unit"),),
)
DEFINITION = CalculationDefinition(
    calculation_id="xsii", algorithm_version="1.0.0", description="薛斯通道 II 的两对上下轨",
    parameter_specs=(), input_fields=WEIGHTED_PRICE_DEFINITION.input_fields,
    output_fields=(
        OutputField("td1", "td1", "DOUBLE", True, "短轨上沿，完整 5 根窗口后出值"),
        OutputField("td2", "td2", "DOUBLE", True, "短轨下沿，完整 5 根窗口后出值"),
        OutputField("td3", "td3", "DOUBLE", True, "长轨上沿，完整收盘均值为零时为空"),
        OutputField("td4", "td4", "DOUBLE", True, "长轨下沿，完整收盘均值为零时为空"),
    ),
    initialization="短轨等待完整窗口，长轨按 750 根固定窗口起算",
    history_rule=DMA_DEFINITION.history_rule,
    units=tuple((field, "source_price_unit") for field in ("td1", "td2", "td3", "td4")),
    supported_periods=(), additional_sources=STOCK_DAILY_SOURCES,
)


@dataclass(frozen=True, slots=True)
class XSIIWeightedPriceCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_xsii_price", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "xsii_weighted_price": """CREATE TEMP TABLE {{output}} AS
            SELECT seq, (2.0*close + high + low) / 4.0 AS value
            FROM {{price}} WHERE seq BETWEEN ? AND ?""",
    })

    def dependencies(self):
        return ()

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(WEIGHTED_PRICE_DEFINITION.input_fields, 0, 0, False, (),
                                  WEIGHTED_PRICE_DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["xsii_weighted_price"], tables={"price": batch.table_name, "output": output})
        session.execute(SqlStep("xsii_weighted_price", sql, (batch.new_first_seq, batch.new_last_seq), (batch.table_name,),
                                (output,), batch.new_row_count + batch.history_rows))
        return CalculationOutput(output, WEIGHTED_PRICE_DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        release_smoothing_tables(session)


@dataclass(frozen=True, slots=True)
class XSIIDMACalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ("xsii_dma.sql",)
    TABLE_ROLES: ClassVar = MappingProxyType({
        "state": ("ti_xsii_state", "state"),
        "weights": ("ti_xsii_weights", "batch"),
        "centers": ("ti_xsii_centers", "batch"),
        "output": ("ti_xsii_dma", "batch"),
    })
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "create_xsii_state": """CREATE TEMP TABLE {{state}} AS
            SELECT NULL::BIGINT AS seq, NULL::DOUBLE AS middle""",
        "xsii_weights": """CREATE TEMP TABLE {{weights}} AS
            SELECT p.seq, p.close, CASE WHEN p.seq < ? THEN 1.0
                ELSE abs(w.value - m.value) / NULLIF(m.value, 0.0) END AS weight
            FROM {{price}} p JOIN {{weighted}} w USING (seq) JOIN {{mean}} m USING (seq)
            WHERE p.seq BETWEEN ? AND ?""",
        "update_xsii_state": """UPDATE {{state}} SET seq = c.seq, middle = c.middle
            FROM {{centers}} c WHERE c.seq = ?""",
        "xsii_dma_output": """CREATE TEMP TABLE {{output}} AS
            SELECT p.seq, c.value FROM {{price}} p LEFT JOIN {{centers}} c USING (seq)
            WHERE p.seq BETWEEN ? AND ?""",
    })

    def dependencies(self):
        weighted = WEIGHTED_PRICE_DEFINITION
        mean = moving_average.WINDOW_MEAN_DEFINITION
        return (Dependency("weighted", weighted.calculation_id, weighted.algorithm_version, ()),
                Dependency("mean", mean.calculation_id, mean.algorithm_version, (("period", WEIGHT_PERIOD),)))

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(DMA_DEFINITION.input_fields, 0, WARMUP_ROWS, False, ("seq", "middle"),
                                  DMA_DEFINITION.initialization)

    def prepare(self, session):
        state = session.declare_owned_table("state")
        sql = render_sql(self.FIXED_SQL_STEPS["create_xsii_state"], tables={"state": state})
        session.execute(SqlStep("create_xsii_state", sql, (), (), (state,), 0))

    def consume(self, batch, session):
        state = session.table_roles["state"][0]
        weights = session.declare_owned_table("weights")
        centers = session.declare_owned_table("centers")
        output = session.declare_owned_table("output")
        weighted, mean = (session.dependencies[role].table_name for role in ("weighted", "mean"))
        tables = {"state": state, "price": batch.table_name, "weighted": weighted, "mean": mean,
                  "weights": weights, "centers": centers, "output": output}
        start = max(1, batch.target_first_seq - WARMUP_ROWS)
        first, last = max(start, batch.new_first_seq), batch.new_last_seq
        n, active = batch.new_row_count, max(0, last-first+1)
        sql = render_sql(self.FIXED_SQL_STEPS["xsii_weights"], tables=tables)
        session.execute(SqlStep("xsii_weights", sql, (start + WEIGHT_PERIOD - 1, first, last),
                                (batch.table_name, weighted, mean), (weights,), 3*n + batch.history_rows))
        sql = render_sql(session.sql_templates["xsii_dma.sql"], tables=tables)
        session.execute(SqlStep("xsii_dma", sql, (first,), (weights, state), (centers,), 2*active + 1))
        if active:
            sql = render_sql(self.FIXED_SQL_STEPS["update_xsii_state"], tables=tables)
            session.execute(SqlStep("update_xsii_state", sql, (last,), (centers, state), (state,), active + 1))
        sql = render_sql(self.FIXED_SQL_STEPS["xsii_dma_output"], tables=tables)
        session.execute(SqlStep("xsii_dma_output", sql, (batch.new_first_seq, last),
                                (batch.table_name, centers), (output,), n + batch.history_rows + active))
        return CalculationOutput(output, DMA_DEFINITION.output_fields, batch.new_first_seq, last)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        release_smoothing_tables(session)


@dataclass(frozen=True, slots=True)
class XSIICalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ()
    TABLE_ROLES: ClassVar = MappingProxyType({"output": ("ti_xsii", "batch")})
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "xsii": """CREATE TEMP TABLE {{output}} AS
            SELECT s.seq, 1.02 * s.value AS td1, 0.98 * s.value AS td2,
                          1.07 * l.value AS td3, 0.93 * l.value AS td4
            FROM {{short}} s JOIN {{long}} l USING (seq)""",
    })

    def dependencies(self):
        weighted = WEIGHTED_PRICE_DEFINITION
        price = Dependency("weighted", weighted.calculation_id, weighted.algorithm_version, ())
        total = rolling_sum_dependency("total", SHORT_PERIOD, price, "value")
        mean = series_sma.DEFINITION
        return (
            Dependency("short", mean.calculation_id, mean.algorithm_version,
                       (("period", SHORT_PERIOD),), SeriesInput("value", total)),
            Dependency("long", DMA_DEFINITION.calculation_id, DMA_DEFINITION.algorithm_version, ()),
        )

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(DEFINITION.input_fields, 0, 0, False, (), DEFINITION.initialization)

    def prepare(self, session):
        pass

    def consume(self, batch, session):
        short, long = (session.dependencies[role].table_name for role in ("short", "long"))
        output = session.declare_owned_table("output")
        sql = render_sql(self.FIXED_SQL_STEPS["xsii"], tables={"short": short, "long": long, "output": output})
        session.execute(SqlStep("xsii", sql, (), (short, long), (output,), 2 * batch.new_row_count))
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        release_smoothing_tables(session)
