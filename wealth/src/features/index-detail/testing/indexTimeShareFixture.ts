// Prod §6.1 and tests/web/test_realtime_index_min_api.py. A fixed, independent 09:30 response.
export const openingQuote = {
  "ts_code": "000001.SH", "trade_date": "2026-12-24", "freq": "1MIN",
  "as_of": "2026-12-24T09:30:05+08:00", "session": "trading",
  "coverage": "complete", "settlement": "not_due",
  "expected_through": "09:30:00", "last_minute": "09:30:00", "missing_times": [],
  "pre_close": "3578.6268", "volume_base_ready": true, "base_pending": false,
  "live_point": null,
  "points": [
    {"time": "09:30:00", "point": "3578.349", "change": "-0.2778", "change_pct": "-0.0078",
     "vol": "326283600", "volume_direction": "DOWN", "amount": "3170146288.1", "volume_ratio": null}
  ]
};

// Deliberate gap at 09:31. Ratios cannot be calculated after a missing volume.
export const partialQuote = {
  ...openingQuote, as_of: "2026-12-24T09:32:20+08:00", expected_through: "09:32:00", last_minute: "09:32:00",
  coverage: "partial", missing_times: ["09:31:00"], live_point: { time: "09:32:16", point: "3580" },
  points: [...openingQuote.points, { time: "09:32:00", point: "3579", change: "0.3732", change_pct: "0.0104",
    vol: "0", volume_direction: null, amount: "0", volume_ratio: null }],
};
