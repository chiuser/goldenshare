"""Use only the dedicated ephemeral test instance; ETF windows use databases 10+."""
import os

import pytest
from redis import Redis

from tests.test_realtime_etf_rt_min import redis_client as redis_process_client  # noqa: F401

_INDEX_DATABASES = iter(range(1, 10))


@pytest.fixture
def redis_client(request):
    port = os.environ.get("GOLDENSHARE_ETF_TEST_REDIS_PORT")
    if not port:
        yield request.getfixturevalue("redis_process_client")
        return
    with Redis(host="127.0.0.1", port=int(port), db=next(_INDEX_DATABASES),
               decode_responses=True, socket_timeout=1) as client:
        assert client.dbsize() == 0, "指数合约测试需要空的隔离 Redis 逻辑库"
        yield client
