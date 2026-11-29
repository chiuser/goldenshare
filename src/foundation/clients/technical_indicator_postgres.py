"""Bounded PostgreSQL input for the technical indicator kernel."""

from contextlib import contextmanager
from dataclasses import dataclass, replace
from itertools import groupby, islice
from operator import itemgetter
from typing import Any

from sqlalchemy.exc import SQLAlchemyError

from goldenshare_technical_indicators.calculation.calculation import SqlStep
from goldenshare_technical_indicators.errors import (
    CalculationDeadlineError, ResourceLimitError, SourceContractError, SourceReadError,
    SourceUnsupportedError,
)
from goldenshare_technical_indicators.sources.contracts import (
    PriceReadSelection, SourceBatch, SourceDescription, SourceReadFacts, TargetBarFacts,
)

from .technical_indicator_index_period import (
    INDEX_PERIOD_DATASETS,
    IndexPeriodDates, check_index_period_cutoff, check_period_key, describe_index_period,
    index_period_positions, index_period_projection, period_bounds, period_request_start, preceding_limit,
    require_index_period,
)
from .technical_indicator_stock_daily import (
    PROD_INDEX_DAILY_ORIGIN, PROD_SSE_DAILY_PAGE_ORIGIN, daily_adjustment_paths, daily_price_projection, full_day_suspension,
    scheduled_open_days, scheduled_stock_days,
)
from .technical_indicator_stock_period import (
    STOCK_PERIOD_DATASETS, StockPeriodStream, describe_stock_period, require_stock_period,
)


def _identifier(value):
    return '"' + value.replace('"', '""') + '"'


def _relation(target):
    return ".".join(_identifier(target.location[key]) for key in ("schema", "relation"))


def _price_scope(requirement):
    relation = _relation(requirement.target)
    return f"{relation} AS b", "b.ts_code = %s", (requirement.ts_code,)


@contextmanager
def _operation(connection, control, *, deadline=True):
    driver = connection.connection.driver_connection

    def interrupt():
        driver.cancel_safe(timeout=control.config.cleanup_reserve_ms / 1000)

    control.set_source_interrupt(interrupt)
    try:
        control.check_active()
        if deadline:
            remaining = max(1, int((control.work_until - control.clock()) * 1000))
            connection.exec_driver_sql(
                "SELECT set_config('statement_timeout', %s, true)", (str(remaining),)
            ).close()
        yield
        control.check_active()
    except SQLAlchemyError as exc:
        control.check_active()
        if getattr(getattr(exc, "orig", None), "sqlstate", None) == "57014":
            raise CalculationDeadlineError("PostgreSQL read deadline was reached") from exc
        raise SourceReadError("The PostgreSQL market data query failed") from exc
    finally:
        control.set_source_interrupt(None)


def _query(connection, control, sql, params):
    with _operation(connection, control):
        with connection.exec_driver_sql(sql, params) as result:
            return result.fetchall()


@dataclass(slots=True)
class _RecentPriceRead:
    rows: list
    period_dates: IndexPeriodDates | None = None


def _target_facts(row, *, position, basics=()):
    fields = (row._mapping.get(field) for field in ("pre_close", "change_amount", "vol", "amount"))
    pre_close, change, volume, amount = (None if value is None else float(value) for value in fields)
    basic_fields = tuple(None if value is None else float(value) for value in basics)
    # Prod period assembly scales the source NUMERIC fraction before converting it to float.
    return TargetBarFacts(position, row.trade_date, pre_close, change, row.pct_chg, *basic_fields,
                          volume=volume, amount=amount)


class PostgresTechnicalIndicatorPriceSource:
    def __init__(self, config, session_factory):
        self._config = config
        self._session_factory = session_factory

    def _connection(self, read_context, control):
        control.check_active()
        try:
            connection, first = read_context.open_postgres(self._session_factory)
        except SQLAlchemyError as exc:
            control.check_active()
            raise SourceReadError("The PostgreSQL source connection failed") from exc
        if first:
            with _operation(connection, control, deadline=False):
                connection.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY").close()
        return connection

    def create_locator(self, executor, requirement, *, read_context):
        if requirement.target.dataset_id in STOCK_PERIOD_DATASETS.values():
            require_stock_period(requirement, "prod_pg")
        elif requirement.period in INDEX_PERIOD_DATASETS:
            require_index_period(requirement, "prod_pg")
        elif requirement.period.endswith("m"):
            raise SourceUnsupportedError("This PostgreSQL reader does not support minute bars")
        else:
            daily_adjustment_paths(requirement, "prod_pg")
        return _PostgresPriceLocator(self, requirement, read_context, executor.control)

    def open(self, executor, description, requirement, *, read_context):
        if requirement.target.dataset_id in STOCK_PERIOD_DATASETS.values():
            return StockPeriodStream(description, requirement, read_context, executor.control)
        recent = read_context.source_state
        if isinstance(recent, _RecentPriceRead):
            return _PostgresPriceStream(
                None, None, (), description, read_context, executor.control, requirement.batch_rows,
                rows=recent.rows, period_dates=recent.period_dates,
            )
        connection = self._connection(read_context, executor.control)
        selection = description.selection
        columns = ", ".join(map(_identifier, description.source_projection))
        relation, filters, identity = _price_scope(requirement)
        position = "b.trade_date"
        start, end = selection.read_start, selection.read_end
        if requirement.period in INDEX_PERIOD_DATASETS:
            keys = read_context.source_state.keys
            position = "b.period_start_date"
            start, end = keys[0][0], keys[-1][0]
        statement = (
            f"SELECT {columns} FROM {relation} "
            f"WHERE {filters} AND {position} BETWEEN %s AND %s ORDER BY {position}"
        )
        return _PostgresPriceStream(
            connection, statement, (*identity, start, end),
            description, read_context, executor.control, requirement.batch_rows,
            period_dates=read_context.source_state,
        )

    def expected_positions(self, requirement, selection, *, read_context, control):
        if requirement.target.dataset_id in STOCK_PERIOD_DATASETS.values():
            yield from read_context.source_state.positions
            return
        connection = self._connection(read_context, control)
        dates = read_context.source_state
        if isinstance(dates, _RecentPriceRead):
            dates = dates.period_dates
        if requirement.period in INDEX_PERIOD_DATASETS:
            start, end = dates.calendar_start, dates.calendar_end
        elif requirement.latest_rows is not None:
            start, end = selection.read_start, selection.target_end
        else:
            start, end = min(requirement.start, selection.read_start), requirement.end
        index = requirement.target.dataset_id == "index_daily"
        if index:
            start = max(start, PROD_INDEX_DAILY_ORIGIN)
        calendar_target = self._config.resolve_dataset_location("trade_calendar")
        calendar = _query(connection, control, f"""
            SELECT trade_date, is_open FROM {_relation(calendar_target)}
            WHERE exchange = %s AND trade_date BETWEEN %s AND %s ORDER BY trade_date
        """, (calendar_target.location["filters"]["exchange"], start, end))
        if requirement.period in INDEX_PERIOD_DATASETS:
            yield from index_period_positions(calendar, dates, requirement.period)
            return
        if index:
            yield from scheduled_open_days(calendar, start, end)
            return
        lifecycle_target = self._config.resolve_dataset_location("stock_lifecycle")
        suspension_target = self._config.resolve_dataset_location("stock_suspend_daily")
        lifecycle = _query(
            connection, control, f"SELECT list_date, delist_date FROM {_relation(lifecycle_target)} WHERE ts_code = %s",
            (requirement.ts_code,),
        )
        suspensions = _query(connection, control, f"""
            SELECT trade_date, suspend_type, suspend_timing FROM {_relation(suspension_target)}
            WHERE ts_code = %s AND trade_date BETWEEN %s AND %s ORDER BY trade_date
        """, (requirement.ts_code, start, end))
        suspended = {
            day for day, rows in groupby(suspensions, key=itemgetter(0))
            if full_day_suspension((kind, timing) for _, kind, timing in rows)
        }
        for day in scheduled_stock_days(calendar, lifecycle, start, end):
            control.check_active()
            if day not in suspended:
                yield day

    def stock_period_suspensions(self, ts_code, days, *, control, session):
        if not days:
            return set()
        target = self._config.resolve_dataset_location("stock_suspend_daily")
        rows = _query(session.connection(), control, f"""
            SELECT trade_date, suspend_type, suspend_timing FROM {_relation(target)}
            WHERE ts_code = %s AND trade_date BETWEEN %s AND %s ORDER BY trade_date
        """, (ts_code, days[0], days[-1]))
        return {day for day, records in groupby(rows, key=itemgetter(0))
                if full_day_suspension((kind, timing) for _, kind, timing in records)}

    def prepare_basis(self, executor, description, requirement, *, table_name, read_context):
        connection = self._connection(read_context, executor.control)
        relation = _relation(self._config.resolve_dataset_location("stock_adj_factor"))
        rows = _query(connection, executor.control, f"""
            SELECT trade_date, adj_factor FROM {relation}
            WHERE ts_code = %s ORDER BY trade_date DESC LIMIT 1
        """, (requirement.ts_code,))
        if not rows:
            raise SourceContractError("The declared daily conversion has no available basis row")
        day, raw_value = rows[0]
        value = float(raw_value) if raw_value is not None else None
        table = _identifier(table_name)
        executor.execute(SqlStep(
            "prepare_basis", f"CREATE TEMP TABLE {table} AS SELECT ?::DATE AS basis_date, ?::DOUBLE AS basis_value",
            (day, value), (), (table_name,), 1,
        ))
        return replace(description, basis_date=day, basis_value=value)

    def prepare_factors(self, executor, description, requirement, trade_dates, *, table_name, read_context):
        connection = self._connection(read_context, executor.control)
        relation = _relation(self._config.resolve_dataset_location("stock_adj_factor"))
        rows = _query(connection, executor.control, f"""
            SELECT trade_date, adj_factor FROM {relation} WHERE ts_code = %s AND trade_date = ANY(%s)
        """, (requirement.ts_code, list(trade_dates)))
        table = _identifier(table_name)
        if rows:
            values = ", ".join("(?::DATE, ?::DOUBLE)" for _ in rows)
            sql = f"SELECT * FROM (VALUES {values}) AS f(trade_date, adj_factor)"
            bindings = tuple(item for day, factor in rows for item in (
                day, float(factor) if factor is not None else None,
            ))
        else:
            sql = "SELECT NULL::DATE AS trade_date, NULL::DOUBLE AS adj_factor WHERE FALSE"
            bindings = ()
        executor.execute(SqlStep("prepare_factors", f"CREATE TEMP TABLE {table} AS {sql}",
                                 bindings, (), (table_name,), len(rows)))


class _PostgresPriceLocator:
    def __init__(self, source, requirement, read_context, control):
        self._source = source
        self._requirement = requirement
        self._read_context = read_context
        self._control = control
        self._described = False

    def _describe_stock_period(self, connection):
        request = self._requirement
        relation = _relation(request.target)
        frequency = request.target.location["filters"]["freq"]

        def read_rows(start, end, limit, columns):
            projection = ", ".join(map(_identifier, columns))
            rows = _query(connection, self._control, f"""
                SELECT {projection} FROM {relation}
                WHERE ts_code = %s AND freq = %s AND trade_date BETWEEN %s AND %s
                ORDER BY trade_date DESC LIMIT %s
            """, (request.ts_code, frequency, start, end, limit))
            return [dict(zip(columns, row, strict=True)) for row in rows]

        return describe_stock_period(request, self._read_context, read_rows)

    def _previous(self, connection, columns, position, targets, probe=()):
        requirement = self._requirement
        wanted, needs_origin = preceding_limit(self._read_context.config, requirement, len(targets))
        relation, filters, identity = _price_scope(requirement)
        first = probe[-1] if probe else targets[0]
        missing = wanted + 1 - len(probe)
        earlier = _query(connection, self._control, f"""
            SELECT {columns} FROM {relation} WHERE {filters} AND b.{position} < %s
            ORDER BY b.{position} DESC LIMIT %s
        """, (*identity, first._mapping[position], missing)) if missing else []
        rows = [*reversed(earlier), *probe]
        if needs_origin and len(rows) > wanted:
            raise ResourceLimitError("The required warmup cannot fit without reaching the source origin")
        if len(rows) > wanted:
            self._read_context.record_locator_rows(1)
        return rows, wanted

    def _describe_recent_daily(self, connection):
        requirement, context = self._requirement, self._read_context
        index = requirement.target.dataset_id == "index_daily"
        relation, filters, identity = _price_scope(requirement)
        physical, _ = daily_price_projection(requirement.history.fields)
        price_columns = ", ".join(map(_identifier, physical))
        target_columns = f"{price_columns}, pre_close, change_amount, pct_chg"
        previous_target = None
        basics = {}
        if index:
            calendar = self._source._config.resolve_dataset_location("trade_calendar")
            days = _query(connection, self._control, f"""
                SELECT trade_date, pretrade_date FROM {_relation(calendar)}
                WHERE exchange = %s AND is_open AND trade_date BETWEEN %s AND %s
                ORDER BY trade_date DESC LIMIT %s
            """, (calendar.location["filters"]["exchange"], PROD_SSE_DAILY_PAGE_ORIGIN,
                  requirement.end, requirement.latest_rows))
            dates = [row.trade_date for row in reversed(days)]
            targets = _query(connection, self._control, f"""
                SELECT {target_columns} FROM {relation} WHERE {filters} AND b.trade_date = ANY(%s)
                ORDER BY b.trade_date
            """, (*identity, dates)) if dates else []
            if [row.trade_date for row in targets] != dates:
                raise SourceContractError("Missing scheduled market data in the selected index page")
            if len(days) == requirement.latest_rows:
                previous_target = days[-1].pretrade_date
        else:
            targets = _query(connection, self._control, f"""
                SELECT {target_columns} FROM {relation} WHERE {filters} AND b.trade_date <= %s
                ORDER BY b.trade_date DESC LIMIT %s
            """, (*identity, requirement.end, requirement.latest_rows))
            targets.reverse()
        selection = PriceReadSelection(None, None, None, None, 0, 0, False, ())
        facts = SourceReadFacts()
        if targets:
            preceding, wanted = self._previous(connection, price_columns, "trade_date", targets)
            history = preceding[-wanted:] if wanted else []
            target_start, target_end = targets[0].trade_date, targets[-1].trade_date
            selection = PriceReadSelection(target_start, target_end,
                                           history[0].trade_date if history else target_start, target_end,
                                           len(targets), len(history), len(preceding) <= wanted, ())
            if not index and requirement.include_source_facts:
                basic = self._source._config.resolve_dataset_location("stock_daily_basic")
                rows = _query(connection, self._control, f"""
                    SELECT trade_date, turnover_rate, volume_ratio FROM {_relation(basic)}
                    WHERE ts_code = %s AND trade_date = ANY(%s)
                """, (*identity, [row.trade_date for row in targets]))
                basics = {day: (turnover, ratio) for day, turnover, ratio in rows}
            context.source_state = _RecentPriceRead(history + [row[:len(physical)] for row in targets])
            if requirement.include_source_facts:
                facts = SourceReadFacts(
                    target_bars=tuple(_target_facts(row, position=row.trade_date, basics=basics.get(row.trade_date, ()))
                                      for row in targets), previous_target_date=previous_target,
                )
        return self._daily_description(selection, facts)

    def _describe_recent_index_period(self, connection, first, latest):
        requirement, context = self._requirement, self._read_context
        relation, filters, identity = _price_scope(requirement)
        physical, _ = index_period_projection(requirement)
        columns = ", ".join(map(_identifier, physical)) + ", pre_close, change_amount, pct_chg"
        selected = _query(connection, self._control, f"""
            SELECT {columns} FROM {relation} WHERE {filters}
            AND b.period_start_date <= %s AND b.trade_date <= %s
            ORDER BY b.period_start_date DESC LIMIT %s
        """, (*identity, requirement.end, requirement.end, requirement.latest_rows + 1))
        targets = list(reversed(selected[:requirement.latest_rows]))
        first_period = check_period_key(first, requirement.period)
        facts = SourceReadFacts(first_available_period=first_period, latest_available_date=latest[1])
        if not targets:
            description = describe_index_period(requirement, context, (), (), first, latest)
            return replace(description, source_facts=facts)
        probe = selected[requirement.latest_rows:]
        preceding, wanted = self._previous(connection, columns, "period_start_date", targets, probe)
        def keys(rows):
            return tuple((row.period_start_date, row.trade_date) for row in rows)

        # The old calculation was bounded by the actual last selected close, not a later HTTP cutoff.
        actual = replace(requirement, start=targets[0].period_start_date, end=targets[-1].trade_date)
        description = describe_index_period(actual, context, keys(targets), keys(preceding), first, latest)
        history = preceding[-wanted:] if wanted else []
        context.source_state = _RecentPriceRead([row[:len(physical)] for row in history + targets], context.source_state)
        if requirement.include_source_facts:
            facts = replace(facts,
                target_bars=tuple(_target_facts(row, position=check_period_key(key, requirement.period))
                                  for row, key in zip(targets, keys(targets), strict=True)),
                previous_target_date=probe[0].trade_date if probe else None,
            )
        return replace(description, source_facts=facts)

    def _describe_index_period(self, connection):
        requirement, context = self._requirement, self._read_context
        relation, filters, identity = _price_scope(requirement)
        scope = f"SELECT b.period_start_date, b.trade_date FROM {relation} WHERE {filters}"
        first = _query(connection, self._control, f"{scope} ORDER BY b.period_start_date LIMIT 1", identity)
        if not first:
            return describe_index_period(requirement, context, (), (), None, None)
        latest = _query(connection, self._control, f"{scope} ORDER BY b.period_start_date DESC LIMIT 1", identity)[0]
        check_period_key(latest, requirement.period)
        if requirement.latest_rows is not None:
            self._read_context.record_locator_rows(2)
            return self._describe_recent_index_period(connection, first[0], latest)
        start = period_request_start(requirement)
        last_start, last_end = period_bounds(requirement.end, requirement.period)
        if start > last_start:
            return describe_index_period(requirement, context, (), (), first[0], latest)
        last_period = _query(connection, self._control, f"""
            {scope} AND b.period_start_date BETWEEN %s AND %s ORDER BY b.period_start_date LIMIT 2
        """, (*identity, last_start, last_end))
        if len(last_period) > 1:
            raise SourceContractError("Index period positions are duplicated or out of order")
        if last_period:
            check_period_key(last_period[0], requirement.period)
            check_index_period_cutoff(last_period[0][1], requirement, last_end)
        output_limit = requirement.output_limit(context.config)
        targets = _query(connection, self._control, f"""
            {scope} AND b.period_start_date BETWEEN %s AND %s ORDER BY b.period_start_date LIMIT %s
        """, (*identity, start, last_end, output_limit + 1))
        context.record_locator_rows(len(first) + 1 + len(last_period) + len(targets))
        if len(targets) > output_limit:
            raise ResourceLimitError("Target positions exceed max_output_rows")
        preceding = []
        if targets:
            wanted, _ = preceding_limit(context.config, requirement, len(targets))
            preceding = _query(connection, self._control, f"""
                {scope} AND b.period_start_date < %s ORDER BY b.period_start_date DESC LIMIT %s
            """, (*identity, targets[0][0], wanted + 1))
            context.record_locator_rows(len(preceding))
            preceding.reverse()
        return describe_index_period(requirement, context, targets, preceding, first[0], latest)

    def describe(self):
        if self._described:
            raise SourceContractError("A source locator can only describe one request")
        self._described = True
        requirement, config = self._requirement, self._read_context.config
        connection = self._source._connection(self._read_context, self._control)
        if requirement.target.dataset_id in STOCK_PERIOD_DATASETS.values():
            return self._describe_stock_period(connection)
        if requirement.period in INDEX_PERIOD_DATASETS:
            return self._describe_index_period(connection)
        if requirement.latest_rows is not None:
            return self._describe_recent_daily(connection)
        relation, filters, identity = _price_scope(requirement)
        start, end = requirement.start, requirement.end
        output_limit = requirement.output_limit(config)
        count, first, last = _query(connection, self._control, f"""
            SELECT count(*), min(position), max(position) FROM (
                SELECT b.trade_date AS position FROM {relation}
                WHERE {filters} AND b.trade_date BETWEEN %s AND %s ORDER BY b.trade_date LIMIT %s
            ) AS target
        """, (*identity, start, end, output_limit + 1))[0]
        self._read_context.record_locator_rows(count)
        if count > output_limit:
            raise ResourceLimitError("Target positions exceed max_output_rows")
        selection = PriceReadSelection(None, None, None, None, 0, 0, False, ())
        if count:
            available = config.max_input_rows - count
            if available < 0:
                raise ResourceLimitError("Selected input exceeds max_input_rows")
            history = requirement.history
            needs_origin = history.requires_source_origin or history.warmup_rows > available
            wanted = available if needs_origin else history.warmup_rows
            scanned, oldest = _query(connection, self._control, f"""
                SELECT count(*), min(position) FILTER (WHERE ordinal <= %s) FROM (
                    SELECT b.trade_date AS position, row_number() OVER (ORDER BY b.trade_date DESC) AS ordinal
                    FROM {relation} WHERE {filters} AND b.trade_date < %s
                    ORDER BY b.trade_date DESC LIMIT %s
                ) AS preceding
            """, (wanted, *identity, first, wanted + 1))[0]
            self._read_context.record_locator_rows(scanned)
            if needs_origin and scanned > wanted:
                raise ResourceLimitError("The required warmup cannot fit without reaching the source origin")
            selection = PriceReadSelection(first, last, oldest or first, last, count, min(scanned, wanted),
                                           scanned <= wanted, ())
        return self._daily_description(selection, SourceReadFacts())

    def _daily_description(self, selection, facts):
        requirement = self._requirement
        physical, standard = daily_price_projection(requirement.history.fields)
        adjustments = daily_adjustment_paths(requirement, "prod_pg")
        converted = requirement.target_adjustment == "qfq"
        return SourceDescription(
            source_id=requirement.target.dataset_id, contract_version="1", input_adjustment="none",
            basis_rule="latest_available_factor" if converted else None, basis_date=None, basis_value=None,
            price_unit="index_point" if requirement.target.dataset_id == "index_daily" else "CNY",
            volume_unit="lot", amount_unit="thousand_CNY", timezone="Asia/Shanghai",
            period_label_rule="period_start", history_origin_rule="earliest_available_formal_row",
            available_through=None, supports_partial_period=False, supported_adjustment_paths=adjustments,
            converted=converted, selection=selection, source_projection=physical, standard_projection=standard,
            source_facts=facts,
        )

    def close(self):
        self._described = True


class _PostgresPriceStream:
    def __init__(self, connection, sql, params, description, read_context, control, batch_rows,
                 *, rows=None, period_dates=None):
        import pyarrow as pa

        self._connection, self._sql, self._params = connection, sql, params
        self._context, self._control = read_context, control
        self._columns, self._batch_rows = description.source_projection, batch_rows
        self._period_dates = period_dates
        self._rows = None if rows is None else iter(rows)
        types = {"trade_date": pa.date32(), "period_start_date": pa.date32(),
                 "ts_code": pa.string(), "vol": pa.decimal128(20, 4),
                 "amount": pa.decimal128(20, 4)}
        fallback = pa.decimal128(18, 4)
        self._schema = pa.schema((name, types.get(name, fallback)) for name in self._columns)
        self._cursor: Any = None
        self._current = None
        self._delivered = 0
        self._closed = self._exhausted = False

    def next_batch(self, max_rows):
        import pyarrow as pa

        if self._closed or self._current is not None or max_rows != self._batch_rows:
            raise SourceContractError("PostgreSQL price stream is not ready for the next batch")
        if self._exhausted:
            return None
        self._control.check_active()
        if self._rows is not None:
            rows = list(islice(self._rows, max_rows))
        else:
            with _operation(self._connection, self._control):
                if self._cursor is None:
                    self._cursor = self._connection.exec_driver_sql(
                        self._sql, self._params, execution_options={"stream_results": True, "max_row_buffer": max_rows},
                    )
                rows = self._cursor.fetchmany(max_rows)
        if not rows:
            self._exhausted = True
            return None
        if self._period_dates is not None:
            start, cutoff = (self._columns.index(name) for name in ("period_start_date", "trade_date"))
            self._period_dates.check_delivery(self._delivered, [(row[start], row[cutoff]) for row in rows])
        self._context.record_price_rows(len(rows))
        try:
            columns = [pa.array([row[i] for row in rows], type=field.type) for i, field in enumerate(self._schema)]
            self._current = pa.RecordBatch.from_arrays(columns, schema=self._schema)
        except (pa.ArrowException, TypeError, ValueError) as exc:
            raise SourceContractError("PostgreSQL prices do not match their declared fields") from exc
        first = self._delivered + 1
        self._delivered += len(rows)
        return SourceBatch(self._current, first, self._delivered, len(rows), len(rows), 0, 0)

    def release_current_batch(self):
        self._current = None

    def close(self):
        self.release_current_batch()
        self._rows = None
        if self._cursor is not None:
            self._cursor.close()
            self._cursor = None
        self._closed = True
