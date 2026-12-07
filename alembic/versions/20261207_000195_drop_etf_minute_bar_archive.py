"""Remove the duplicate ETF quote archive.

Revision ID: 20261207_000195
Revises: 20261207_000194
"""

from alembic import op


revision = "20261207_000195"
down_revision = "20261207_000194"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.drop_table("etf_realtime_minute_bar_archive", schema="ops")


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    # Restores the schema. Historical rows require a separate backup restore.
    op.execute("""
        CREATE TABLE ops.etf_realtime_minute_bar_archive (
            trade_date date NOT NULL REFERENCES ops.etf_minute_monitor_day_archive (trade_date),
            freq varchar(8) NOT NULL,
            minute_end timestamptz NOT NULL,
            ts_code varchar(16) NOT NULL,
            open numeric,
            close numeric,
            high numeric,
            low numeric,
            vol numeric,
            amount_yuan numeric NOT NULL,
            received_at timestamptz NOT NULL,
            published_at timestamptz NOT NULL,
            source_api varchar(32) NOT NULL,
            CONSTRAINT pk_etf_realtime_minute_bar_archive
                PRIMARY KEY (trade_date, freq, minute_end, ts_code) USING INDEX TABLESPACE gs_raw_cold_hdd
        ) TABLESPACE gs_raw_cold_hdd
    """)
