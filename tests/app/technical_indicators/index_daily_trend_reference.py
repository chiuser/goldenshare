def reference_rails(highs, lows):
    """Independent scalar EMA seeded at the first price in the supplied window."""
    state = None
    for high, low in zip(highs, lows, strict=True):
        if state is None:
            state = high, low, high, low
        else:
            state = tuple(
                previous + (price - previous) * 2 / (period + 1)
                for previous, price, period in zip(state, (high, low, high, low), (25, 25, 90, 90), strict=True)
            )
        yield dict(zip(("shortUpper", "shortLower", "longUpper", "longLower"), state, strict=True))
