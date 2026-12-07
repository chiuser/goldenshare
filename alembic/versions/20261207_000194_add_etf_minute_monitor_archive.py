"""add ETF minute monitor end-of-day archive on HDD

Revision ID: 20261207_000194
Revises: 20261126_000193
"""

from alembic import op
import sqlalchemy as sa


revision = "20261207_000194"
down_revision = "20261126_000193"
branch_labels = None
depends_on = None

_SPACE = "gs_raw_cold_hdd"
_DAY = "etf_minute_monitor_day_archive"
_BAR = "etf_realtime_minute_bar_archive"
_DECISION = "etf_minute_monitor_decision_archive"
_DELIVERY = "etf_minute_monitor_delivery_archive"
_TABLES = (_DAY, _BAR, _DECISION, _DELIVERY)
_DAY_REF = f"REFERENCES ops.{_DAY} (trade_date)"


def _create(name: str, columns: str, key: str) -> None:
    op.execute(f"""CREATE TABLE ops.{name} (
        {columns},
        CONSTRAINT pk_{name} PRIMARY KEY ({key}) USING INDEX TABLESPACE {_SPACE}
    ) TABLESPACE {_SPACE}""")


def _check_physical_relations(bind) -> None:
    rows = bind.execute(sa.text("""
        WITH heaps AS (
            SELECT c.oid, c.reltoastrelid FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'ops' AND c.relkind = 'r' AND c.relname = ANY(:tables)
        ), relations AS (
            SELECT oid FROM heaps
            UNION SELECT reltoastrelid FROM heaps WHERE reltoastrelid <> 0
            UNION SELECT i.indexrelid FROM pg_index i JOIN heaps h ON h.oid = i.indrelid
            UNION SELECT i.indexrelid FROM pg_index i JOIN heaps h ON h.reltoastrelid = i.indrelid
        )
        SELECT c.relname, c.relkind, t.spcname, pg_tablespace_location(t.oid)
        FROM relations r JOIN pg_class c ON c.oid = r.oid
        LEFT JOIN pg_tablespace t ON t.oid = c.reltablespace
    """), {"tables": list(_TABLES)}).all()
    if {row[0] for row in rows if row[1] == "r"} != set(_TABLES):
        raise RuntimeError("ETF 收盘归档物理表不全")
    if {row[0] for row in rows if row[1] == "i" and row[0].startswith("pk_")} != {
        f"pk_{table}" for table in _TABLES
    }:
        raise RuntimeError("ETF 收盘归档主键索引不全")
    if any(row[2] != _SPACE or not row[3] for row in rows):
        raise RuntimeError(f"ETF 收盘归档存在未放在 {_SPACE} 的物理对象")


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    space = bind.execute(sa.text("""
        SELECT pg_tablespace_location(oid), has_tablespace_privilege(current_user, oid, 'CREATE')
        FROM pg_tablespace WHERE spcname = :name
    """), {"name": _SPACE}).one_or_none()
    if space is None or not space[0] or not space[1]:
        raise RuntimeError(f"ETF 收盘归档要求可写的 HDD 表空间 {_SPACE}")

    _create(_DAY, """
        trade_date date NOT NULL,
        source_mode varchar(16) NOT NULL, coverage varchar(16) NOT NULL,
        baseline_id varchar(64) NOT NULL, monitor_revision bigint NOT NULL,
        immutable_digest varchar(64) NOT NULL, digest varchar(64) NOT NULL,
        bar_count integer NOT NULL, decision_count integer NOT NULL, delivery_count integer NOT NULL,
        evidence jsonb NOT NULL, archived_at timestamptz NOT NULL, updated_at timestamptz NOT NULL
    """, "trade_date")
    _create(_BAR, f"""
        trade_date date NOT NULL {_DAY_REF}, freq varchar(8) NOT NULL,
        minute_end timestamptz NOT NULL, ts_code varchar(16) NOT NULL,
        open numeric, close numeric, high numeric, low numeric, vol numeric, amount_yuan numeric NOT NULL,
        received_at timestamptz NOT NULL, published_at timestamptz NOT NULL, source_api varchar(32) NOT NULL
    """, "trade_date, freq, minute_end, ts_code")
    _create(_DECISION, f"""
        trade_date date NOT NULL {_DAY_REF}, minute_end timestamptz NOT NULL,
        deadline_at timestamptz NOT NULL, decided_at timestamptz NOT NULL,
        source_state varchar(24) NOT NULL, settlement varchar(24) NOT NULL,
        evidence jsonb NOT NULL, late jsonb NOT NULL, late_checked_at timestamptz
    """, "trade_date, minute_end")
    _create(_DELIVERY, f"""
        trade_date date NOT NULL {_DAY_REF}, minute_end timestamptz NOT NULL, target_ref varchar(32) NOT NULL,
        status varchar(24) NOT NULL, accepted_at timestamptz, updated_at timestamptz,
        monitor_revision bigint NOT NULL, card_sha256 varchar(64) NOT NULL, evidence jsonb NOT NULL
    """, "trade_date, minute_end, target_ref")
    _check_physical_relations(bind)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.execute(f"LOCK TABLE {', '.join(f'ops.{name}' for name in _TABLES)} IN ACCESS EXCLUSIVE MODE")
    for name in _TABLES:
        if bind.execute(sa.text(f"SELECT EXISTS (SELECT 1 FROM ops.{name} LIMIT 1)")).scalar():
            raise RuntimeError("ETF 收盘归档已有数据，禁止自动删除归档表")
    for name in reversed(_TABLES):
        op.drop_table(name, schema="ops")
