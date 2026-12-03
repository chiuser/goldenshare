"""Assemble the fixed built-ins; execution and discovery share this registry."""

from dataclasses import replace


def create_builtin_registry(*, enable_index_minute_nine_turn: bool = False):
    from ..registry import CalculationRegistry
    from . import (
        adjacent_typical_price, asi, atr, bbi, bias, bollinger_bands, brar, cci, close_lag, cr, dfma, dmi,
        donchian_channel, ema, emv, extreme_days, kdj, keltner_channel, macd, mfi, moving_average, mtm, nine_turn, price,
        psy, roc, rolling_extrema, rolling_sum, rsi, series_lag, series_sma, streak, trend_channel, trix, true_range,
        vr, wilder, williams_r, xsii,
    )

    nine_turn_definition = nine_turn.DEFINITION
    if enable_index_minute_nine_turn:
        nine_turn_definition = replace(
            nine_turn_definition,
            additional_sources=(*nine_turn_definition.additional_sources, *nine_turn.INDEX_MINUTE_SOURCES),
        )

    registry = CalculationRegistry()
    for definition, factory in (
        (price.DEFINITION, price.PriceCalculation),
        (moving_average.WINDOW_MEAN_DEFINITION, moving_average.WindowMeanCalculation),
        (moving_average.DEFINITION, moving_average.MovingAverageCalculation),
        (bollinger_bands.DEFINITION, bollinger_bands.BollingerBandsCalculation),
        (bias.DEFINITION, bias.BIASCalculation),
        (bbi.DEFINITION, bbi.BBICalculation),
        (macd.DEFINITION, macd.MACDCalculation),
        (macd.DIF_DEFINITION, macd.MACDDIFCalculation),
        (rolling_extrema.DEFINITION, rolling_extrema.RollingExtremaCalculation),
        (kdj.WINDOW_RANGE_DEFINITION, kdj.WindowRangeCalculation),
        (kdj.DEFINITION, kdj.KDJCalculation),
        (donchian_channel.DEFINITION, donchian_channel.DonchianChannelCalculation),
        (williams_r.DEFINITION, williams_r.WilliamsRCalculation),
        (nine_turn_definition, nine_turn.NineTurnCalculation),
        (trend_channel.DEFINITION, trend_channel.TrendChannelCalculation),
        (true_range.DEFINITION, true_range.TrueRangeCalculation),
        (wilder.DEFINITION, wilder.WilderSeriesCalculation),
        (rsi.CHANGE_DEFINITION, rsi.CloseChangeCalculation),
        (rsi.DEFINITION, rsi.RSICalculation),
        (dmi.MOVEMENT_DEFINITION, dmi.DirectionalMovementCalculation),
        (dmi.INDEX_DEFINITION, dmi.DirectionalIndexCalculation),
        (dmi.DEFINITION, dmi.DMICalculation),
        (atr.DEFINITION, atr.ATRCalculation),
        (ema.DEFINITION, ema.EMACalculation),
        (ema.SERIES_DEFINITION, ema.EMASeriesCalculation),
        (keltner_channel.TYPICAL_PRICE_DEFINITION, keltner_channel.TypicalPriceCalculation),
        (cci.DEFINITION, cci.CCICalculation),
        (adjacent_typical_price.DEFINITION, adjacent_typical_price.AdjacentTypicalPriceCalculation),
        (rolling_sum.DEFINITION, rolling_sum.RollingSumCalculation),
        (close_lag.DEFINITION, close_lag.CloseLagCalculation),
        (series_sma.DEFINITION, series_sma.SeriesSMACalculation),
        (series_lag.DEFINITION, series_lag.SeriesLagCalculation),
        (emv.MIDPOINT_DEFINITION, emv.EMVMidpointCalculation),
        (emv.RAW_DEFINITION, emv.EMVRawCalculation),
        (emv.VALUE_DEFINITION, emv.EMVValueCalculation),
        (emv.DEFINITION, emv.create_calculation),
        (asi.SWING_DEFINITION, asi.ASISwingCalculation),
        (asi.VALUE_DEFINITION, asi.ASIValueCalculation),
        (asi.DEFINITION, asi.create_calculation),
        (trix.VALUE_DEFINITION, trix.TRIXValueCalculation),
        (trix.DEFINITION, trix.create_calculation),
        (psy.UP_DAY_DEFINITION, psy.PSYUpDayCalculation),
        (psy.VALUE_DEFINITION, psy.PSYValueCalculation),
        (psy.DEFINITION, psy.create_calculation),
        (streak.DEFINITION, streak.StreakCalculation),
        (extreme_days.DEFINITION, extreme_days.ExtremeDaysCalculation),
        (xsii.WEIGHTED_PRICE_DEFINITION, xsii.XSIIWeightedPriceCalculation),
        (xsii.DMA_DEFINITION, xsii.XSIIDMACalculation),
        (xsii.DEFINITION, xsii.XSIICalculation),
        (brar.MOVEMENT_DEFINITION, brar.BRARMovementCalculation),
        (brar.DEFINITION, brar.BRARCalculation),
        (roc.VALUE_DEFINITION, roc.create_value_calculation),
        (roc.DEFINITION, roc.create_calculation),
        (mtm.VALUE_DEFINITION, mtm.create_value_calculation),
        (mtm.DEFINITION, mtm.create_calculation),
        (dfma.VALUE_DEFINITION, dfma.DFMADifferenceCalculation),
        (dfma.DEFINITION, dfma.create_calculation),
        (mfi.FLOW_DEFINITION, mfi.MoneyFlowCalculation),
        (mfi.DEFINITION, mfi.MFICalculation),
        (cr.MOVEMENT_DEFINITION, cr.CRMovementCalculation),
        (cr.DEFINITION, cr.CRCalculation),
        (vr.VOLUME_DEFINITION, vr.VolumeByDirectionCalculation),
        (vr.DEFINITION, vr.VRCalculation),
        (keltner_channel.DEFINITION, keltner_channel.KeltnerChannelCalculation),
    ):
        registry.register(definition, factory)
    registry.freeze()
    return registry
