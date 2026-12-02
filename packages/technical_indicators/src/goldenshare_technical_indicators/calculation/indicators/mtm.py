"""Stock MTM and its simple-average signal."""

from functools import partial

from ..calculation import CalculationDefinition, OutputField, ParameterSpec
from .atr import STOCK_DAILY_SOURCES
from .close_lag import CloseMomentumCalculation
from .series_sma import ValueAndSignalCalculation

VALUE_DEFINITION = CalculationDefinition(
    calculation_id="mtm_value", algorithm_version="1.0.0", public=False,
    description="当前收盘与历史收盘的差值",
    parameter_specs=(ParameterSpec("period", "positive_integer", 12),), input_fields=frozenset(),
    output_fields=(OutputField("value", "value", "DOUBLE", True, "历史不足时为空"),),
    initialization="有历史收盘价时出值", history_rule="回看周期根前置行情",
    units=(("value", "source_price_unit"),),
)
DEFINITION = CalculationDefinition(
    calculation_id="mtm", algorithm_version="1.0.0", description="收盘动量及其简单平均",
    parameter_specs=(*VALUE_DEFINITION.parameter_specs, ParameterSpec("signal", "positive_integer", 6)),
    input_fields=frozenset(),
    output_fields=(*VALUE_DEFINITION.output_fields, OutputField("signal", "signal", "DOUBLE", True, "完整窗口后出值")),
    initialization="主线与伴随线在各自窗口完整时出值",
    history_rule="回看周期加伴随周期减一根前置行情",
    units=(*VALUE_DEFINITION.units, ("signal", "source_price_unit")),
    supported_periods=(), additional_sources=STOCK_DAILY_SOURCES,
)

create_value_calculation = partial(CloseMomentumCalculation, definition=VALUE_DEFINITION)


def create_calculation(parameters):
    return ValueAndSignalCalculation(parameters, DEFINITION, VALUE_DEFINITION, dict(parameters)["period"])
