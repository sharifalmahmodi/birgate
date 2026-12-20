"""Train BirGate from scratch (numpy only) and write the auditable model.

Task: at a tape reading, given the well's own history and a critical
depth (in training: the 92nd percentile of its own prior depths, the
proxy for a pump set near the historical low), predict whether depth
crosses critical within the next 180 days.  Wells already at/above
critical are excluded — that is a trucking decision, not a forecast.

Validation: grouped 5-fold leave-well-out (every sample of a well in
one fold), temporal holdout, calibration, feature-group ablations,
adapted-vs-plain recession before/after, safety-kappa calibration, and
a NAWBA policy backtest on historical snapshots.  Writes
src/birgate/data/model.json and docs/evaluation.json.
"""
import argparse
import datetime
import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from birgate.features import FEATURES  # noqa: E402
from birgate.allocate import nawba_allocate, gate_for  # noqa: E402

REGIONAL_SLOPE = 0.02
RNG = np.random.default_rng(20261220)


# ---------- sample construction (numpy mirror of features.derive) ----------
def build_samples(wells):
    X, y, groups, years, meta = [], [], [], [], []
    well_ids = sorted(wells)
    for wi, wid in enumerate(well_ids):
        series = wells[wid]
        dates = np.array([datetime.date.fromisoformat(t).toordinal()
                          for t, _ in series], dtype=float)
        depths = np.array([x for _, x in series], dtype=float)
        t_years = (dates - dates[0]) / 365.25
        doy = np.array([datetime.date.fromordinal(int(d)).timetuple().tm_yday
                        for d in dates], dtype=float)
        ang = 2 * np.pi * doy / 365.25
        last_sample_day = -1e9
        for i in range(12, len(series)):
            if dates[i] - last_sample_day < 150:
                continue
            if dates[i] - dates[0] < 4 * 365:
                continue
            prior = depths[:i + 1]
            crit = float(np.percentile(prior, 92))
            if depths[i] >= crit:
                continue
            fut = np.where((dates > dates[i]) & (dates <= dates[i] + 180))[0]
            if len(fut) == 0:
                continue
            label = int(depths[fut].max() >= crit)
            last_sample_day = dates[i]
            feats, extras = sample_features(dates, depths, t_years, ang, i, crit)
            X.append([feats[name] for name in FEATURES])
            y.append(label)
            groups.append(wi)
            years.append(datetime.date.fromordinal(int(dates[i])).year)
            # realised depth nearest +180d for forecast MAE
            j = int(np.argmin(np.abs(dates - (dates[i] + 180))))
            realised = float(depths[j]) if abs(dates[j] - dates[i] - 180) <= 90 else None
            meta.append({"well": wid, "date": series[i][0], "crit": crit,
                         "depth_now": float(depths[i]),
                         "fc180": extras["fc180"], "plain180": extras["plain180"],
                         "realised180": realised,
                         "cross_day": (float(dates[fut[depths[fut] >= crit][0]]
                                             - dates[i]) if label else None)})
    return (np.array(X), np.array(y), np.array(groups), np.array(years),
            meta, well_ids)


def _slope(ts, ys):
    if len(ts) < 2:
        return 0.0
    tc, yc = ts - ts.mean(), ys - ys.mean()
    den = float((tc * tc).sum())
    return float((tc * yc).sum() / den) if den > 0 else 0.0


def recession_np(dates, depths, t_years, ang, i, adapted):
    sl = slice(0, i + 1)
    A = np.column_stack([np.ones(i + 1), t_years[sl], np.sin(ang[sl]),
                         np.cos(ang[sl])])
    yv = depths[sl]
    w = np.ones(i + 1)
    coef = np.zeros(4)
    for _ in range(4 if adapted else 1):
        Aw = A * np.sqrt(w)[:, None]
        coef, *_ = np.linalg.lstsq(Aw, yv * np.sqrt(w), rcond=None)
        if adapted:
            resid = yv - A @ coef
            scale = 1.4826 * np.median(np.abs(resid)) + 1e-6
            k = 1.345 * scale
            w = np.where(np.abs(resid) <= k, 1.0, k / np.abs(resid))
    resid = yv - A @ coef
    resid_std = float(np.sqrt((resid ** 2).sum() / max(len(yv) - 4, 1)))
    if adapted:
        span = t_years[i]
        shrink = 2.0 / (2.0 + span)
        coef = coef.copy()
        coef[1] = (1 - shrink) * coef[1] + shrink * REGIONAL_SLOPE
        sel = t_years[sl] >= t_years[i] - 1.0
        recent = _slope(t_years[sl][sel], yv[sel])
        if recent > coef[1]:
            coef[1] = 0.5 * coef[1] + 0.5 * recent
    return coef, resid_std


def forecast_np(coef, dates, t_years, ang, i, ahead_days):
    when = dates[i] + ahead_days
    doy = datetime.date.fromordinal(int(when)).timetuple().tm_yday
    a = 2 * math.pi * doy / 365.25
    t = t_years[i] + ahead_days / 365.25
    level = depths_now_level(coef, t_years, ang, i)
    return float(coef[0] + coef[1] * t + coef[2] * math.sin(a)
                 + coef[3] * math.cos(a) + level)


def depths_now_level(coef, t_years, ang, i):
    return _LEVEL[0] - float(coef[0] + coef[1] * t_years[i]
                             + coef[2] * math.sin(ang[i])
                             + coef[3] * math.cos(ang[i]))


_LEVEL = [0.0]


def sample_features(dates, depths, t_years, ang, i, crit):
    prior = depths[:i + 1]
    depth_now = float(depths[i])
    _LEVEL[0] = depth_now
    iqr = max(float(np.percentile(prior, 75) - np.percentile(prior, 25)), 0.1)
    pct_rank = float((prior <= depth_now).mean())

    def window_slope(years):
        sel = t_years[:i + 1] >= t_years[i] - years
        return _slope(t_years[:i + 1][sel], prior[sel])

    def drawdown(days):
        target = dates[i] - days
        j = int(np.argmin(np.abs(dates[:i + 1] - target)))
        return float(depth_now - depths[j]) if abs(dates[j] - target) <= 120 else 0.0

    gaps = np.diff(dates[:i + 1])
    steps = np.diff(prior[-11:])
    coef, resid_std = recession_np(dates, depths, t_years, ang, i, True)
    plain_coef, _ = recession_np(dates, depths, t_years, ang, i, False)
    fc180 = forecast_np(coef, dates, t_years, ang, i, 180)
    plain180 = forecast_np(plain_coef, dates, t_years, ang, i, 180)
    s1, s3 = window_slope(1.0), window_slope(3.0)
    feats = {
        "margin_m": crit - depth_now,
        "margin_rel": (crit - depth_now) / iqr,
        "pct_rank": pct_rank,
        "slope_1y": s1, "slope_3y": s3,
        "slope_all": _slope(t_years[:i + 1], prior),
        "accel": s1 - s3,
        "drawdown_180": drawdown(180), "drawdown_365": drawdown(365),
        "resid_std": resid_std,
        "season_sin": math.sin(ang[i]), "season_cos": math.cos(ang[i]),
        "depth_log": math.log1p(max(depth_now, 0.0)),
        "n_log": math.log(i + 1),
        "span_years": float(t_years[i]),
        "gap_log": math.log1p(float(np.median(gaps))) if len(gaps) else 0.0,
        "frac_rising": float((steps > 0).mean()) if len(steps) else 0.5,
        "forecast_margin": crit - fc180,
    }
    return feats, {"fc180": fc180, "plain180": plain180}


# ---------- models from scratch ----------
def auc(y, s):
    order = np.argsort(s)
    ranks = np.empty(len(s), float)
    ranks[order] = np.arange(1, len(s) + 1)
    # average ties
    sv = s[order]
    i = 0
    r = ranks[order]
    while i < len(sv):
        j = i
        while j + 1 < len(sv) and sv[j + 1] == sv[i]:
            j += 1
        if j > i:
            r[i:j + 1] = r[i:j + 1].mean()
        i = j + 1
    ranks[order] = r
    pos, neg = y == 1, y == 0
    return float((ranks[pos].sum() - pos.sum() * (pos.sum() + 1) / 2)
                 / (pos.sum() * neg.sum()))


def ap(y, s):
    order = np.argsort(-s)
    yy = y[order]
    tp = np.cumsum(yy)
    prec = tp / np.arange(1, len(yy) + 1)
    return float((prec * yy).sum() / yy.sum())


def metrics(y, p):
    return {"auc": auc(y, p), "ap": ap(y, p),
            "brier": float(np.mean((p - y) ** 2))}


def train_stumps(X, y, n_trees=350, lr=0.06, bins=32, lam=1.0):
    edges = [np.unique(np.quantile(X[:, j], np.linspace(0, 1, bins + 1)[1:-1]))
              for j in range(X.shape[1])]
    Xb = np.column_stack([np.searchsorted(edges[j], X[:, j])
                          for j in range(X.shape[1])]).astype(np.int32)
    init = float(np.log(y.mean() / (1 - y.mean())))
    score = np.full(len(y), init)
    stumps = []
    for _ in range(n_trees):
        p = 1 / (1 + np.exp(-score))
        g = p - y
        h = np.maximum(p * (1 - p), 1e-6)
        best = None
        for j in range(X.shape[1]):
            nb = len(edges[j]) + 1
            gs = np.bincount(Xb[:, j], weights=g, minlength=nb)
            hs = np.bincount(Xb[:, j], weights=h, minlength=nb)
            gl, hl = np.cumsum(gs)[:-1], np.cumsum(hs)[:-1]
            gr, hr = gs.sum() - gl, hs.sum() - hl
            gain = gl ** 2 / (hl + lam) + gr ** 2 / (hr + lam) \
                - gs.sum() ** 2 / (hs.sum() + lam)
            b = int(np.argmax(gain))
            if best is None or gain[b] > best[0]:
                best = (float(gain[b]), j, b,
                        float(-gl[b] / (hl[b] + lam)),
                        float(-gr[b] / (hr[b] + lam)))
        _, j, b, left, right = best
        thr = float(edges[j][b]) if b < len(edges[j]) else float(X[:, j].max())
        stumps.append({"f": int(j), "thr": thr, "left": left, "right": right})
        score += lr * np.where(Xb[:, j] <= b, left, right)
    return {"init": init, "lr": lr, "stumps": stumps}


def predict_stumps(model, X):
    score = np.full(len(X), model["init"], float)
    for s in model["stumps"]:
        score += model["lr"] * np.where(X[:, s["f"]] <= s["thr"],
                                        s["left"], s["right"])
    return score


def train_logistic(X, y, iters=1500, lr=0.5, l2=1e-4):
    mu, sd = X.mean(0), X.std(0) + 1e-9
    Z = (X - mu) / sd
    w = np.zeros(X.shape[1])
    b = float(np.log(y.mean() / (1 - y.mean())))
    for _ in range(iters):
        p = 1 / (1 + np.exp(-(Z @ w + b)))
        gw = Z.T @ (p - y) / len(y) + l2 * w
        gb = float((p - y).mean())
        w -= lr * gw
        b -= lr * gb
    return w, b, mu, sd


def platt_fit(score, y):
    a, b = 1.0, 0.0
    for _ in range(200):
        p = 1 / (1 + np.exp(-(a * score + b)))
        ga = float(((p - y) * score).mean())
        gb = float((p - y).mean())
        a -= 0.5 * ga
        b -= 0.5 * gb
    return a, b


# ---------- NAWBA policy backtest ----------
def policy_backtest(wells, coords, model, platt):
    """Quarterly snapshots 2012-2023: allocate crews, score the share of
    realised crossings completed before the crossing day."""
    from birgate.features import derive
    snapshots = []
    for year in range(2012, 2024):
        for month in (1, 4, 7, 10):
            snapshots.append(datetime.date(year, month, 1))
    strategies = ["nawba", "nawba_no_equity", "nawba_no_urgency",
                  "nawba_no_travel", "prob_only", "margin_first",
                  "trend_first", "nearest_first", "random"]
    totals = {s: [0.0, 0.0] for s in strategies}  # protected, realised
    district_totals = {s: {} for s in strategies}
    rng = np.random.default_rng(7)
    for snap in snapshots:
        cands = []
        for wid, series in wells.items():
            prior = [(t, x) for t, x in series
                     if datetime.date.fromisoformat(t) <= snap]
            if len(prior) < 12:
                continue
            if (snap - datetime.date.fromisoformat(prior[0][0])).days < 4 * 365:
                continue
            if (snap - datetime.date.fromisoformat(prior[-1][0])).days > 200:
                continue
            crit = float(np.percentile([x for _, x in prior], 92))
            if prior[-1][1] >= crit:
                continue
            fut = [(t, x) for t, x in series
                   if snap < datetime.date.fromisoformat(t)
                   <= snap + datetime.timedelta(days=180)]
            if not fut:
                continue
            cross = next(((datetime.date.fromisoformat(t) - snap).days
                          for t, x in fut if x >= crit), None)
            try:
                feats, extras = derive(prior, crit, regional_slope=REGIONAL_SLOPE)
            except ValueError:
                continue
            X1 = np.array([[feats[n] for n in FEATURES]])
            raw = predict_stumps(model, X1)[0]
            p = 1 / (1 + math.exp(-(platt[0] * raw + platt[1])))
            lonlat = coords.get(wid, [-110.0, 34.0])
            district = f"{int(lonlat[1] // 2)},{int(lonlat[0] // 2)}"
            cands.append({
                "name": wid, "district": district, "people": 500,
                "p_cross": float(p), "days_to_critical": extras["days_to_critical"],
                # deeper wells take longer to deepen/lower a pump in
                "crew_days": float(min(2.0 + prior[-1][1] / 60.0, 8.0)),
                # filled below from real coordinates (depot = snapshot
                # median well location, 120 km per travel day)
                "travel_days": 0.0, "_lonlat": lonlat,
                "has_alternative": False,
                "_cross_day": cross, "_margin": crit - prior[-1][1],
                "_slope": feats["slope_3y"], "_rand": float(rng.random())})
        if len(cands) < 60:
            continue
        med_lon = float(np.median([c["_lonlat"][0] for c in cands]))
        med_lat = float(np.median([c["_lonlat"][1] for c in cands]))
        for c in cands:
            dlon = (c["_lonlat"][0] - med_lon) * 96.0   # km at ~34N
            dlat = (c["_lonlat"][1] - med_lat) * 111.0
            c["travel_days"] = float(min(math.hypot(dlon, dlat) / 120.0, 4.0))
        realised = [c for c in cands if c["_cross_day"] is not None]
        if len(realised) < 10:
            continue
        crews = max(2, len(cands) // 120)
        for strat in strategies:
            if strat.startswith("nawba"):
                kw = {}
                if strat == "nawba_no_equity":
                    kw["equity"] = False
                if strat == "nawba_no_urgency":
                    kw["use_urgency"] = False
                if strat == "nawba_no_travel":
                    kw["use_travel"] = False
                _, res = nawba_allocate(
                    [{k: v for k, v in c.items() if not k.startswith("_")}
                     for c in cands], crews=crews, horizon_days=60, **kw)
                done = {r["name"]: r["done_day"] for r in res}
            else:
                key = {"prob_only": lambda c: -c["p_cross"],
                       "margin_first": lambda c: c["_margin"],
                       "trend_first": lambda c: -c["_slope"],
                       "nearest_first": lambda c: c["travel_days"],
                       "random": lambda c: c["_rand"]}[strat]
                order = sorted([c for c in cands
                                if gate_for(c["p_cross"]) in ("ACT_NOW", "PREPARE")],
                               key=key)
                done = {}
                crew_free = [0.0] * crews
                for c in order:
                    k = int(np.argmin(crew_free))
                    if crew_free[k] >= 60:
                        break
                    crew_free[k] += c["crew_days"] + c["travel_days"]
                    done[c["name"]] = crew_free[k]
            protected = sum(1 for c in realised
                            if done.get(c["name"]) is not None
                            and done[c["name"]] <= c["_cross_day"])
            totals[strat][0] += protected
            totals[strat][1] += len(realised)
            for c in realised:
                d = district_totals[strat].setdefault(c["district"], [0, 0])
                d[1] += 1
                if done.get(c["name"]) is not None and done[c["name"]] <= c["_cross_day"]:
                    d[0] += 1
    out = {}
    for s, v in totals.items():
        shares = [d[0] / d[1] for d in district_totals[s].values() if d[1] >= 30]
        out[s] = {"protected_share": (v[0] / v[1] if v[1] else None),
                  "realised_crossings": v[1],
                  "worst_district_share": (min(shares) if shares else None),
                  "districts_ge30": len(shares)}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--export-model", action="store_true")
    args = ap.parse_args()
    wells = json.load(open(os.path.join(args.workdir, "data", "wells_good.json")))
    coords = {}
    cpath = os.path.join(args.workdir, "data", "coords.json")
    if os.path.exists(cpath):
        coords = json.load(open(cpath))
    print(f"{len(wells)} wells")
    X, y, groups, years, meta, well_ids = build_samples(wells)
    print(f"samples {len(y)} prevalence {y.mean():.3f} wells {len(well_ids)}")

    # grouped 5-fold OOF
    uniq = np.unique(groups)
    RNG.shuffle(uniq)
    fold_of = {g: i % 5 for i, g in enumerate(uniq)}
    folds = np.array([fold_of[g] for g in groups])
    oof = np.zeros(len(y))
    oof_log = np.zeros(len(y))
    for f in range(5):
        tr, te = folds != f, folds == f
        m = train_stumps(X[tr], y[tr])
        oof[te] = predict_stumps(m, X[te])
        w, b, mu, sd = train_logistic(X[tr], y[tr])
        oof_log[te] = ((X[te] - mu) / sd) @ w + b
        print("fold", f, "done")
    a, b = platt_fit(oof, y)
    p_oof = 1 / (1 + np.exp(-(a * oof + b)))
    p_log = 1 / (1 + np.exp(-oof_log))
    ev = {"n_wells": len(well_ids), "n_samples": int(len(y)),
          "prevalence": float(y.mean()),
          "grouped_oof": {"gb_stumps": metrics(y, p_oof),
                          "logistic": metrics(y, p_log),
                          "climatology": metrics(y, np.full(len(y), y.mean())),
                          "margin_only": metrics(
                              y, 1 / (1 + np.exp(X[:, 0] / 2.0)))},
          "platt": {"a": a, "b": b}}

    # temporal holdout
    tr, te = years <= 2017, years >= 2018
    m = train_stumps(X[tr], y[tr])
    raw = predict_stumps(m, X[te])
    aa, bb = platt_fit(predict_stumps(m, X[tr]), y[tr])
    ev["temporal_holdout"] = {"train_le_2017_test_ge_2018":
                              metrics(y[te], 1 / (1 + np.exp(-(aa * raw + bb)))),
                              "n_test": int(te.sum())}

    # adapted vs plain recession
    fc = np.array([mm["fc180"] for mm in meta])
    pl = np.array([mm["plain180"] for mm in meta])
    now = np.array([mm["depth_now"] for mm in meta])
    crit = np.array([mm["crit"] for mm in meta])
    real = np.array([mm["realised180"] if mm["realised180"] is not None
                     else np.nan for mm in meta])
    ok = ~np.isnan(real)
    ev["recession"] = {
        "mae180_adapted": float(np.abs(fc[ok] - real[ok]).mean()),
        "mae180_plain": float(np.abs(pl[ok] - real[ok]).mean()),
        "mae180_persistence": float(np.abs(now[ok] - real[ok]).mean()),
        "crossing_auc_adapted": auc(y, fc - crit),
        "crossing_auc_plain": auc(y, pl - crit),
        "crossing_auc_margin": auc(y, now - crit)}

    # calibration bins
    bins = []
    for lo in np.linspace(0, 0.9, 10):
        sel = (p_oof >= lo) & (p_oof < lo + 0.1)
        if sel.sum() > 50:
            bins.append({"bin_lo": float(lo), "n": int(sel.sum()),
                         "pred": float(p_oof[sel].mean()),
                         "realised": float(y[sel].mean())})
    ev["calibration"] = bins

    # safety kappa: cleared (p_upper < 0.10) realised <= 2%
    kappa = 1.0
    for k in np.linspace(1.0, 6.0, 101):
        odds = k * p_oof / (1 - p_oof)
        upper = odds / (1 + odds)
        cleared = upper < 0.10
        if cleared.sum() > 200 and y[cleared].mean() <= 0.02:
            kappa = float(k)
            break
        kappa = float(k)
    odds = kappa * p_oof / (1 - p_oof)
    upper = odds / (1 + odds)
    ev["safety"] = {"kappa": kappa, "tolerance": 0.02,
                    "cleared_share": float((upper < 0.10).mean()),
                    "cleared_realised": float(y[upper < 0.10].mean())}

    # feature-group ablations (single grouped split, fold 0 as test)
    groups_def = {
        "all": list(range(len(FEATURES))),
        "no_recession_forecast": [j for j, n in enumerate(FEATURES)
                                  if n != "forecast_margin"],
        "no_slopes": [j for j, n in enumerate(FEATURES)
                      if not n.startswith("slope") and n != "accel"],
        "margin_only": [FEATURES.index("margin_m"),
                        FEATURES.index("margin_rel")],
        "no_season": [j for j, n in enumerate(FEATURES)
                      if not n.startswith("season")],
    }
    abl = {}
    tr, te = folds != 0, folds == 0
    for name, cols in groups_def.items():
        mm = train_stumps(X[tr][:, cols], y[tr], n_trees=250)
        raw = predict_stumps(mm, X[te][:, cols])
        abl[name] = metrics(y[te], 1 / (1 + np.exp(-raw)))
    ev["ablations_fold0"] = abl

    # final model on all data
    final = train_stumps(X, y)
    ev["policy_backtest"] = policy_backtest(wells, coords, final, (a, b))
    print(json.dumps(ev, indent=1))

    root = os.path.join(os.path.dirname(__file__), "..")
    with open(os.path.join(root, "docs", "evaluation.json"), "w") as fh:
        json.dump(ev, fh, indent=1)
    if args.export_model:
        model = {**final, "platt": {"a": a, "b": b}, "safety_kappa": kappa,
                 "regional_slope_m_yr": REGIONAL_SLOPE,
                 "features": FEATURES,
                 "trained_on": {"wells": len(well_ids), "samples": int(len(y)),
                                "source": "USGS Water Data OGC API, parameter "
                                          "72019, arid US Southwest bbox"}}
        path = os.path.join(root, "src", "birgate", "data", "model.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            json.dump(model, fh)
        print("model ->", path)


if __name__ == "__main__":
    main()
