from fastapi import APIRouter

from src.ops.api import (
    catalog,
    codebook,
    date_completeness,
    dataset_cards,
    etf_realtime_monitor,
    freshness,
    manual_actions,
    overview,
    review_center,
    probes,
    realtime,
    resolution_releases,
    runtime,
    schedules,
    std_rules,
    task_runs,
)


def build_router(*, index_minute_universe) -> APIRouter:
    router = APIRouter()
    router.include_router(overview.router)
    router.include_router(freshness.router)
    router.include_router(schedules.router)
    router.include_router(probes.router)
    router.include_router(realtime.build_router(index_minute_universe=index_minute_universe))
    router.include_router(etf_realtime_monitor.router)
    router.include_router(resolution_releases.router)
    router.include_router(std_rules.router)
    router.include_router(runtime.router)
    router.include_router(catalog.router)
    router.include_router(manual_actions.router)
    router.include_router(dataset_cards.router)
    router.include_router(review_center.router)
    router.include_router(date_completeness.router)
    router.include_router(codebook.router)
    router.include_router(task_runs.router)
    return router


__all__ = ["build_router"]
