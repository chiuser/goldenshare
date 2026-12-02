"""Segmented Wilder smoothing over a registered upstream output column."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar

from ...contracts import Parameters, _freeze_parameters
from ...errors import CalculationExecutionError
from ..calculation import CalculationDefinition, CalculationOutput, ControlReadStep, Dependency, OutputField, ParameterSpec, SeriesInput, SqlStep
from ..history import HistoryRequirement
from ..smoothing import release_smoothing_tables
from ..sql_templates import render_sql

DEFINITION = CalculationDefinition(
    calculation_id="wilder_series", algorithm_version="1.0.0", public=False,
    description="以指定序列的首批有效值均值起算 Wilder 平滑",
    parameter_specs=(ParameterSpec("period", "positive_integer", 14),),
    input_fields=frozenset(),
    output_fields=(OutputField("value", "value", "DOUBLE", True, "首个完整种子前为空"),),
    initialization="前 N 个有效输入的简单均值", history_rule="前置历史由调用算子确定",
    units=(("value", "input_unit"),),
)


def wilder_dependency(role, period, producer, column):
    return Dependency(role, DEFINITION.calculation_id, DEFINITION.algorithm_version,
                      (("period", period),), SeriesInput(column, producer))


@dataclass(frozen=True, slots=True)
class WilderSeriesCalculation:
    parameters: Parameters

    SQL_PACKAGE: ClassVar = "goldenshare_technical_indicators.calculation"
    SQL_FILES: ClassVar = ("smoothing_parameters.sql", "wilder_first.sql", "wilder_segment.sql")
    TABLE_ROLES: ClassVar = MappingProxyType({
        "parameters": ("ti_wilder_parameters", "state"),
        "state": ("ti_wilder_state", "state"),
        "work": ("ti_wilder_work", "batch"),
        "output": ("ti_wilder_output", "batch"),
    })
    FIXED_SQL_STEPS: ClassVar = MappingProxyType({
        "project_value": "CREATE TEMP TABLE {{output}} AS SELECT seq, {{column}} AS value FROM {{input}}",
        "create_parameters": "CREATE TEMP TABLE {{parameters}} AS {{smoothing}}",
        "create_output": "CREATE TEMP TABLE {{output}} (seq BIGINT, value DOUBLE)",
        "append_segment": "INSERT INTO {{output}} SELECT seq,value FROM {{work}}",
        "update_state": """UPDATE {{state}} SET
            last_seq=w.seq, seed_count=w.seed_count, seed_total=w.seed_total, smooth_value=w.value
            FROM (SELECT * FROM {{work}} ORDER BY seq DESC LIMIT 1) w""",
        "read_smoothing_limits": ControlReadStep(
            "SELECT safe_rows FROM {{parameters}}",
            ("parameters",), (), (("safe_rows", "INTEGER"),), 1),
        "read_segment_bounds": ControlReadStep(
            """WITH endpoint AS (SELECT CAST(? AS BIGINT) AS new_last_seq), bounds AS (
                SELECT s.last_seq,least(s.last_seq+p.safe_rows,e.new_last_seq)::BIGINT AS next_end
                FROM {{state}} s CROSS JOIN {{parameters}} p CROSS JOIN endpoint e)
                SELECT last_seq,next_end,(next_end-last_seq)::INTEGER AS segment_rows FROM bounds""",
            ("state", "parameters"), (int,),
            (("last_seq", "BIGINT"), ("next_end", "BIGINT"), ("segment_rows", "INTEGER")), 2),
    })

    def __post_init__(self):
        object.__setattr__(self, "parameters", _freeze_parameters(self.parameters))

    def dependencies(self):
        return ()

    def prepare(self, session):
        period = dict(self.parameters)["period"]
        parameters = session.declare_owned_table("parameters")
        smoothing = session.sql_templates["smoothing_parameters.sql"].rstrip().removesuffix(";")
        sql = self.FIXED_SQL_STEPS["create_parameters"].replace("{{smoothing}}", smoothing)
        session.execute(SqlStep("create_parameters", render_sql(sql, tables={"parameters": parameters}),
                                (period, "wilder"), (), (parameters,), 1))
        session.read_control_row("read_smoothing_limits")
        if period != 1:
            state = session.declare_owned_table("state")
            sql = render_sql(session.sql_templates["wilder_first.sql"], tables={"state": state})
            session.execute(SqlStep("wilder_first", sql, (), (), (state,), 1))

    def input_requirement(self, session, max_input_rows):
        return HistoryRequirement(DEFINITION.input_fields, 0, 0, False,
                                  ("last_seq", "seed_count", "seed_total", "smooth_value"),
                                  DEFINITION.initialization)

    def consume(self, batch, session):
        upstream = session.dependencies["_series"]
        source = upstream.table_name
        column = session.series_input.column
        if dict(self.parameters)["period"] == 1:
            if column == "value" and len(upstream.fields) == 1:
                output = source
            else:
                output = session.declare_owned_table("output")
                sql = render_sql(self.FIXED_SQL_STEPS["project_value"], tables={"output": output, "input": source},
                                 columns={"column": column})
                session.execute(SqlStep("project_value", sql, (), (source,), (output,), batch.new_row_count))
            return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

        output = session.declare_owned_table("output")
        state = session.table_roles["state"][0]
        parameters = session.table_roles["parameters"][0]
        sql = render_sql(self.FIXED_SQL_STEPS["create_output"], tables={"output": output})
        session.execute(SqlStep("create_output", sql, (), (), (output,), 0))
        expected_last = batch.new_first_seq - 1
        while expected_last < batch.new_last_seq:
            last, end, size = session.read_control_row("read_segment_bounds", (batch.new_last_seq,))
            if last != expected_last or size == 0:
                session._control_error("read_segment_bounds", "control_bounds")
            work = session.declare_owned_table("work")
            sql = render_sql(session.sql_templates["wilder_segment.sql"], tables={
                "input": source, "state": state, "parameters": parameters, "work": work,
            }, columns={"column": column})
            stats = session.execute(SqlStep("wilder_segment", sql, (end,), (source, state, parameters),
                                            (work,), batch.new_row_count + 2))
            if stats.output_rows != size:
                raise CalculationExecutionError("Wilder segment did not produce the expected positions")
            sql = render_sql(self.FIXED_SQL_STEPS["append_segment"], tables={"output": output, "work": work})
            session.execute(SqlStep("append_segment", sql, (), (work,), (output,), size))
            sql = render_sql(self.FIXED_SQL_STEPS["update_state"], tables={"work": work, "state": state})
            session.execute(SqlStep("update_state", sql, (), (work, state), (state,), size + 1))
            session.drop_owned_table(work)
            expected_last = end
        return CalculationOutput(output, DEFINITION.output_fields, batch.new_first_seq, batch.new_last_seq)

    def release_batch(self, session):
        for name in tuple(reversed(session.batch_tables)):
            session.drop_owned_table(name)

    def release(self, session):
        release_smoothing_tables(session)
