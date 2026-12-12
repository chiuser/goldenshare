"""Explicit request bindings, independently maintained from source field contracts."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType

from .download_errors import require


@dataclass(frozen=True, slots=True)
class TransportBinding:
    dataset_id: str
    source_api_name: str
    kind: int = 1
    adapter_key: str = "http_pro"
    version: str = "1"
    allowed_sdk_versions: tuple[str, ...] = ()
    http_path_rule: str | None = "base"


class DatasetTransportMapping:
    def __init__(self, bindings: tuple[TransportBinding, ...] = ()):
        require(len({b.dataset_id for b in bindings}) == len(bindings))
        for b in bindings:
            require(type(b.kind) is int and b.kind in (1, 2))
            require(b.version == "1" and bool(b.dataset_id) and bool(b.source_api_name))
            require(
                (
                    b.kind == 1
                    and b.adapter_key == "http_pro"
                    and b.http_path_rule in ("base", "api_name")
                )
                or (
                    b.kind == 2
                    and b.http_path_rule is None
                    and bool(b.allowed_sdk_versions)
                )
            )
        self._bindings = MappingProxyType({b.dataset_id: b for b in bindings})

    def resolve(self, contract) -> TransportBinding:
        result = self._bindings.get(contract.dataset_id)
        require(
            result is not None and result.source_api_name == contract.source_api_name
        )
        return result


# Dataset onboarding owns source evidence; this binding never selects an SDK fallback.
BINDINGS = (
    TransportBinding(dataset_id="stk_limit", source_api_name="stk_limit"),
    TransportBinding(dataset_id="ths_daily", source_api_name="ths_daily"),
    TransportBinding(dataset_id="ths_index", source_api_name="ths_index"),
    TransportBinding(dataset_id="ths_member", source_api_name="ths_member"),
    TransportBinding(dataset_id="limit_list_d", source_api_name="limit_list_d"),
    TransportBinding(dataset_id="limit_list_ths", source_api_name="limit_list_ths"),
    TransportBinding(dataset_id="cctv_news", source_api_name="cctv_news"),
    TransportBinding(dataset_id="major_news", source_api_name="major_news"),
    TransportBinding(dataset_id="news", source_api_name="news"),
    TransportBinding(dataset_id="etf_share_size", source_api_name="etf_share_size"),
    TransportBinding(dataset_id="index_daily_basic", source_api_name="index_dailybasic"),
    TransportBinding(dataset_id="index_weekly", source_api_name="index_weekly"),
    TransportBinding(dataset_id="index_monthly", source_api_name="index_monthly"),
    TransportBinding(dataset_id="index_weight", source_api_name="index_weight"),
    TransportBinding(dataset_id="dc_index", source_api_name="dc_index"),
    TransportBinding(dataset_id="dc_member", source_api_name="dc_member"),
    TransportBinding(dataset_id="daily_basic", source_api_name="daily_basic"),
    TransportBinding(dataset_id="margin", source_api_name="margin"),
    TransportBinding(dataset_id="daily_info", source_api_name="daily_info"),
    TransportBinding(dataset_id="sz_daily_info", source_api_name="sz_daily_info"),
    TransportBinding(dataset_id="margin_detail", source_api_name="margin_detail"),
    TransportBinding(dataset_id="top10_floatholders", source_api_name="top10_floatholders"),
    TransportBinding(
        dataset_id="stk_factor_pro",
        source_api_name="stk_factor_pro",
        http_path_rule="base",
    ),
    TransportBinding(
        dataset_id="moneyflow_ths",
        source_api_name="moneyflow_ths",
        http_path_rule="base",
    ),
)
