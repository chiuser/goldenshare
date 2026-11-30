from dataclasses import replace

import pytest

from src.app.dependencies.index_daily_technical_indicators import TechnicalIndicatorService
from src.foundation.clients.local_lake.technical_indicator_price_locator import LakePriceLocator
from src.foundation.clients.technical_indicator_postgres import _PostgresPriceLocator
from tests.app.technical_indicators.test_index_daily_kline_integration import (
    A500, A500_THIRD, PATH, dg_client,
)
from tests.app.technical_indicators.test_index_daily_prod_nine_turn import BASE, prod


@pytest.mark.parametrize("source_fixture", ["dg_client", "prod"])
def test_non_sse_daily_failures_and_same_page_retry(request, monkeypatch, source_fixture):
    client, source, dates, _, statements = request.getfixturevalue(source_fixture)
    local = source_fixture == "dg_client"
    daily_path = PATH if local else BASE + "/kline"
    params = {
        "tsCode": A500, "period": "day",
        "endDate": str(A500_THIRD if local else dates[-1]), "limit": 2 if local else 500,
    }
    if local:
        statements = []
        read = LakePriceLocator._read_recent_daily_batch

        def observe(locator, paths, columns):
            statements.append((tuple(paths), tuple(columns)))
            return read(locator, paths, columns)

        monkeypatch.setattr(LakePriceLocator, "_read_recent_daily_batch", observe)

    calculate = TechnicalIndicatorService.calculate_with_source

    def drop_last_rail(service, calculation):
        calculated = calculate(service, calculation)
        result = calculated.result
        channel = result.calculations[-1]
        assert channel.calculation_id == "trend_channel"
        incomplete = replace(channel, fields=channel.fields[:-1])
        return replace(calculated, result=replace(result, calculations=(*result.calculations[:-1], incomplete)))

    def fetch(path, arguments):
        before = len(statements)
        response = client.get(path, params=arguments)
        reads = statements[before:]
        if not local:
            # Timeout bindings are the remaining request time; check the call, not wall-clock equality.
            for position, (sql, bindings) in enumerate(reads):
                if "set_config('statement_timeout'" in sql:
                    assert int(bindings[0]) > 0
                    reads[position] = (sql, ())
        body = response.json()
        if response.status_code == 200:
            body["pageContext"].pop("generatedAt")
            body["pageContext"].pop("sessionStatus")
        return response.status_code, body, reads

    def assert_released():
        assert not client.app.state.technical_indicator_runtime.admission.active_leases
        if not local:
            assert source.pool.checkedout() == 0

    locator_type = LakePriceLocator if local else _PostgresPriceLocator
    method = "_read_recent_index_calendar" if local else "_describe_recent_daily"
    select = getattr(locator_type, method)

    def stop_after_read(locator, *args):
        selection = select(locator, *args)
        control = locator.control if local else locator._control
        control.request_stop("cancel")
        return selection

    def verify_failure_and_retry(path, arguments, expected, normal_reads):
        with monkeypatch.context() as patch:
            patch.setattr(TechnicalIndicatorService, "calculate_with_source", drop_last_rail)
            status, failed, failed_reads = fetch(path, arguments)
        assert (status, failed["code"]) == (500, "ID_QUERY_FAILED")
        assert "趋势通道结果字段不完整" in failed["message"]
        assert failed_reads == normal_reads
        assert_released()

        with monkeypatch.context() as patch:
            patch.setattr(locator_type, method, stop_after_read)
            status, cancelled, _ = fetch(path, arguments)
        assert (status, cancelled["code"]) == (500, "ID_QUERY_FAILED")
        assert_released()
        assert fetch(path, arguments) == (200, expected, normal_reads)
        assert_released()

    for path in (daily_path, daily_path.replace("/kline", "/debug/kline")):
        status, first, first_reads = fetch(path, params)
        assert status == 200 and first["meta"]["nextEndDate"]
        verify_failure_and_retry(path, params, first, first_reads)

        prior = {**params, "endDate": first["meta"]["nextEndDate"]}
        status, expected, normal_reads = fetch(path, prior)
        assert status == 200 and expected["bars"]
        verify_failure_and_retry(path, prior, expected, normal_reads)
