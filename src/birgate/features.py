"""Feature derivation from sparse, irregular well readings.

A well history is a list of (ISO date, depth-to-water in metres below
surface) pairs, exactly what a tape measurement programme produces: no
telemetry, irregular gaps, occasional outliers.  ``derive`` turns that
history plus a declared critical depth (pump intake / minimum operating
level) into the fixed feature vector the shipped model consumes, plus
physics extras from the adapted recession fit (see docs/algorithms.md).

Standard library only; the same definitions are used in scripts/train.py.
"""
import datetime
import math

FEATURES = [
    "margin_m",          # critical - current depth (m); small = danger
    "margin_rel",        # margin / historical IQR
    "pct_rank",          # percentile of current depth in own history
    "slope_1y",          # OLS depth trend, last year (m/yr, + = falling table)
    "slope_3y",          # OLS depth trend, last 3 years
    "slope_all",         # OLS depth trend, whole history
    "accel",             # slope_1y - slope_3y
    "drawdown_180",      # depth change vs ~180 days ago (m)
    "drawdown_365",      # depth change vs ~365 days ago (m)
    "resid_std",         # std of residuals around trend+seasonal fit (m)
    "season_sin",        # day-of-year harmonics
    "season_cos",
    "depth_log",         # log1p(current depth)
    "n_log",             # log(number of readings)
    "span_years",        # history length
    "gap_log",           # log1p(median gap days)
    "frac_rising",       # share of last 10 steps where depth increased
    "forecast_margin",   # critical - adapted-recession forecast at +180d
]


def _ols_slope(ts, ys):
    n = len(ts)
    if n < 2:
        return 0.0
    mt = sum(ts) / n
    my = sum(ys) / n
    den = sum((t - mt) ** 2 for t in ts)
    if den <= 0:
        return 0.0
    return sum((t - mt) * (y - my) for t, y in zip(ts, ys)) / den


def _quantile(sorted_vals, q):
    if not sorted_vals:
        return 0.0
    pos = q * (len(sorted_vals) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def _solve(a, b):
    """Gaussian elimination for small dense systems."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-12:
            m[col][col] += 1e-9
            piv = col
        m[col], m[piv] = m[piv], m[col]
        for r in range(n):
            if r != col:
                f = m[r][col] / m[col][col]
                for c in range(col, n + 1):
                    m[r][c] -= f * m[col][c]
    return [m[i][n] / m[i][i] for i in range(n)]


def recession_fit(dates, depths, adapted=True, regional_slope=0.02):
    """Trend + annual harmonic fit of depth-to-water.

    Plain form: ordinary least squares of depth on [1, t_years, sin, cos]
    (the linear-reservoir / Maillet-style recession with seasonality).
    Adapted form (measured in docs/algorithms.md): Huber IRLS so a single
    bad tape reading cannot tilt the trend, empirical-Bayes shrinkage of
    the trend toward the regional median slope with strength falling as
    the record lengthens, and an asymmetric blend that follows a recent
    acceleration halfway instead of averaging it away.
    Returns (coef, resid_std) with coef = [intercept, slope, sin, cos]
    where t is years since the first reading.
    """
    t0 = dates[0]
    ts = [(d - t0).days / 365.25 for d in dates]
    rows = []
    for d, t in zip(dates, ts):
        ang = 2 * math.pi * (d.timetuple().tm_yday / 365.25)
        rows.append([1.0, t, math.sin(ang), math.cos(ang)])
    weights = [1.0] * len(depths)
    coef = [depths[-1], 0.0, 0.0, 0.0]
    for _ in range(4 if adapted else 1):
        ata = [[0.0] * 4 for _ in range(4)]
        atb = [0.0] * 4
        for row, y, w in zip(rows, depths, weights):
            for i in range(4):
                atb[i] += w * row[i] * y
                for j in range(4):
                    ata[i][j] += w * row[i] * row[j]
        for i in range(4):
            ata[i][i] += 1e-9
        coef = _solve(ata, atb)
        if adapted:
            resid = [y - sum(c * x for c, x in zip(coef, row))
                     for row, y in zip(rows, depths)]
            scale = 1.4826 * _quantile(sorted(abs(r) for r in resid), 0.5) + 1e-6
            k = 1.345 * scale
            weights = [1.0 if abs(r) <= k else k / abs(r) for r in resid]
    resid = [y - sum(c * x for c, x in zip(coef, row))
             for row, y in zip(rows, depths)]
    resid_std = math.sqrt(sum(r * r for r in resid) / max(len(resid) - 4, 1))
    if adapted:
        span = ts[-1] if ts else 0.0
        shrink = 2.0 / (2.0 + span)          # short records borrow strength
        coef[1] = (1 - shrink) * coef[1] + shrink * regional_slope
        recent = _ols_slope([t for t in ts if t >= ts[-1] - 1.0],
                            [y for t, y in zip(ts, depths) if t >= ts[-1] - 1.0])
        if recent > coef[1]:                  # asymmetric: follow acceleration
            coef[1] = 0.5 * coef[1] + 0.5 * recent
    return coef, resid_std, t0


def recession_forecast(coef, t0, when):
    t = (when - t0).days / 365.25
    ang = 2 * math.pi * (when.timetuple().tm_yday / 365.25)
    return coef[0] + coef[1] * t + coef[2] * math.sin(ang) + coef[3] * math.cos(ang)


MAX_READING_AGE_DAYS = 180  # the model horizon: beyond it the window elapsed


def derive(readings, critical_m, regional_slope=0.02, as_of=None):
    """readings: [(iso_date, depth_m), ...] sorted; critical_m: float.

    Returns (features dict, extras dict).  Raises ValueError on histories
    too short to judge (<6 readings or <1 year) — the gate must say
    'measure first', never guess.  With ``as_of`` (a date), a last reading
    older than MAX_READING_AGE_DAYS also raises: p_cross is the chance of
    crossing within 180 days *of the last reading*, so once that window
    has elapsed unseen the gate has nothing honest to say (measured in
    docs/staleness.json).  Within the window, days_to_critical and the
    forecast extras are aged to as_of; model features keep their
    at-reading training semantics.
    """
    if not math.isfinite(float(critical_m)) or float(critical_m) <= 0:
        raise ValueError(f"critical depth must be a positive finite "
                         f"number, got {critical_m!r}")
    pairs = sorted((datetime.date.fromisoformat(str(d)[:10]), float(x))
                   for d, x in readings)
    bad = [d.isoformat() for d, x in pairs if not math.isfinite(x)]
    if bad:
        raise ValueError(f"non-finite depth readings on {bad[:3]} — "
                         "measure first")
    if as_of is not None:
        pairs = [pr for pr in pairs if pr[0] <= as_of]  # backtest semantics
    if len(pairs) < 6:
        raise ValueError("need at least 6 readings to judge a well")
    dates = [d for d, _ in pairs]
    depths = [x for _, x in pairs]
    span_days = (dates[-1] - dates[0]).days
    if span_days < 365:
        raise ValueError("need at least 1 year of readings to judge a well")
    now, depth_now = dates[-1], depths[-1]
    age_days = 0
    if as_of is not None:
        age_days = (as_of - now).days
        if age_days > MAX_READING_AGE_DAYS:
            raise ValueError(
                f"stale readings: last reading {now.isoformat()} is "
                f"{age_days} days before as_of, past the 180-day model "
                "horizon — measure first")
    ts = [(d - dates[0]).days / 365.25 for d in dates]

    def window_slope(years):
        sel = [(t, y) for t, y in zip(ts, depths) if t >= ts[-1] - years]
        return _ols_slope([t for t, _ in sel], [y for _, y in sel])

    def drawdown(days):
        target = now - datetime.timedelta(days=days)
        best = min(range(len(dates)), key=lambda i: abs((dates[i] - target).days))
        if abs((dates[best] - target).days) > 120:
            return 0.0
        return depth_now - depths[best]

    sorted_depths = sorted(depths)
    iqr = max(_quantile(sorted_depths, 0.75) - _quantile(sorted_depths, 0.25), 0.1)
    pct_rank = sum(1 for x in depths if x <= depth_now) / len(depths)
    gaps = sorted((b - a).days for a, b in zip(dates, dates[1:]))
    gap_med = _quantile([float(g) for g in gaps], 0.5)
    steps = [depths[i + 1] - depths[i] for i in range(max(0, len(depths) - 11),
                                                      len(depths) - 1)]
    frac_rising = (sum(1 for s in steps if s > 0) / len(steps)) if steps else 0.5

    coef, resid_std, t0 = recession_fit(dates, depths, adapted=True,
                                        regional_slope=regional_slope)
    plain_coef, _, _ = recession_fit(dates, depths, adapted=False)
    fc180 = recession_forecast(coef, t0, now + datetime.timedelta(days=180))
    anchor = as_of if as_of is not None else now
    fc90 = recession_forecast(coef, t0, anchor + datetime.timedelta(days=90))
    fc180_extra = recession_forecast(coef, t0,
                                     anchor + datetime.timedelta(days=180))
    # anchor forecast to the latest actual reading (level correction)
    level = depth_now - recession_forecast(coef, t0, now)
    fc180 += level
    fc180_extra += level
    fc90 += level
    plain180 = recession_forecast(plain_coef, t0, now + datetime.timedelta(days=180))
    plain180 += depth_now - recession_forecast(plain_coef, t0, now)

    slope_1y, slope_3y = window_slope(1.0), window_slope(3.0)
    ang = 2 * math.pi * (now.timetuple().tm_yday / 365.25)
    feats = {
        "margin_m": critical_m - depth_now,
        "margin_rel": (critical_m - depth_now) / iqr,
        "pct_rank": pct_rank,
        "slope_1y": slope_1y,
        "slope_3y": slope_3y,
        "slope_all": _ols_slope(ts, depths),
        "accel": slope_1y - slope_3y,
        "drawdown_180": drawdown(180),
        "drawdown_365": drawdown(365),
        "resid_std": resid_std,
        "season_sin": math.sin(ang),
        "season_cos": math.cos(ang),
        "depth_log": math.log1p(max(depth_now, 0.0)),
        "n_log": math.log(len(depths)),
        "span_years": span_days / 365.25,
        "gap_log": math.log1p(gap_med),
        "frac_rising": frac_rising,
        "forecast_margin": critical_m - fc180,
    }
    # days until the adapted forecast reaches critical (linearised)
    rate = coef[1]  # m/yr
    if depth_now >= critical_m:
        days_to_critical = 0.0
    elif rate > 0.01:
        days_to_critical = min((critical_m - depth_now) / rate * 365.25, 3650.0)
    else:
        days_to_critical = 3650.0
    if days_to_critical < 3650.0:
        days_to_critical = max(0.0, days_to_critical - age_days)
    extras = {
        "depth_now_m": depth_now,
        "critical_m": critical_m,
        "forecast_90_m": fc90,
        "forecast_180_m": fc180_extra,
        "plain_forecast_180_m": plain180,
        "recession_slope_m_yr": coef[1],
        "plain_slope_m_yr": plain_coef[1],
        "resid_std_m": resid_std,
        "days_to_critical": days_to_critical,
        "n_readings": len(depths),
        "span_years": span_days / 365.25,
        "last_reading": now.isoformat(),
        "reading_age_days": age_days,
    }
    return feats, extras
