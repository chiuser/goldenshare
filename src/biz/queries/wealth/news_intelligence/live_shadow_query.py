"""Read current news facts in a caller-owned read-only transaction."""
from __future__ import annotations

from itertools import islice

from sqlalchemy import DateTime, bindparam, text


_SOURCES = (("news", "news_time"), ("major_news", "pub_time"))
_PAGE_SIZE = 500


def read_new_articles(connection, start, end, seen: set[str]):
    records, observed = [], {}
    for source_type, published in _SOURCES:
        table = f"core_serving_light.{source_type}"
        scope = {"start": start, "end": end}
        identities = connection.execution_options(yield_per=_PAGE_SIZE).execute(
            text(f"SELECT row_key_hash FROM {table} WHERE {published} >= :start AND {published} < :end "
                 f"ORDER BY {published}, row_key_hash"), scope,
        )
        observed[source_type] = 0
        unseen = []
        for key in identities.scalars():
            observed[source_type] += 1
            if f"{source_type}:{key}" not in seen:
                unseen.append(key)
        keys = iter(unseen)
        link = "url" if source_type == "major_news" else "NULL AS url"
        body_query = text(f"SELECT row_key_hash, src, {published} AS published_at, title, content, {link} FROM {table} "
                          f"WHERE row_key_hash IN :keys AND {published} >= :start AND {published} < :end"
                          ).bindparams(bindparam("keys", expanding=True)).columns(published_at=DateTime(timezone=True))
        while chunk := list(islice(keys, _PAGE_SIZE)):
            for row in connection.execute(body_query, {"keys": chunk, **scope}).mappings():
                title, body = row["title"] or "", row["content"] or ""
                display = title.strip() or body.strip().split("\n", 1)[0]
                records.append({"id": f"{source_type}:{row['row_key_hash']}", "source": row["src"],
                                "source_type": source_type, "published_at": row["published_at"].isoformat(),
                                "title": title, "display": display, "body": body, "representative": True,
                                "original_url": row["url"]})
    records.sort(key=lambda row: (row["published_at"], row["id"]))
    return records, observed


def count_cctv(connection, day) -> int:
    return connection.execute(text("SELECT count(*) FROM core_serving_light.cctv_news WHERE date = :day"),
                              {"day": day}).scalar_one()
