"""Well-input contract (0.5.0).

Allocation parameters (0.3.0) and the model artifact (0.4.0) were
validated, but the well payload itself was trusted.  Measured on
one-field corruptions of the real example payload, 0.4.0 silently
scored a negative last depth as STABLE (p_upper 0.661 -> 0.043),
applied the alternative-source discount for ``has_alternative:
"false"``, treated ``crew_days: true`` as one crew-day, truncated a
``9999-01-01`` reading date into backtest truncation, defaulted a
missing district to ``"-"`` (corrupting the equity grouping), printed
an empty sheet for a missing ``wells`` list, and crashed unnamed on a
missing well name (``scripts/well_input_benchmark.py``,
``docs/well-input.json``; bars pre-registered).

This module validates the whole payload before any well is scored and
refuses structural corruption by field name.  Genuine data states are
NOT corruption and still return MEASURE_FIRST per well: fewer than 6
readings, under a year of history, or a last reading older than the
180-day horizon.  Declared residuals: readings after ``as_of`` are
truncated (backtest semantics, 0.2.0); unknown extra keys are ignored
(the example carries ``usgs_id``); duplicate-date readings are kept.
Depth-to-water must lie in [0, 2000] m: a negative (artesian,
above-surface) reading is outside the model's training domain and
must be converted or re-measured, not silently scored.
"""
import datetime
import math


class WellContractError(ValueError):
    """Structurally corrupt well payload, refused by field name."""


MAX_DEPTH_M = 2000.0


def _fail(field, msg):
    raise WellContractError(f"{field}: {msg}")


def _number(field, value, lo=None, hi=None, lo_exclusive=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _fail(field, f"must be a number, got {value!r}")
    v = float(value)
    if not math.isfinite(v):
        _fail(field, f"must be finite, got {value!r}")
    if lo is not None and (v <= lo if lo_exclusive else v < lo):
        _fail(field, f"{v} is below the allowed minimum {lo}")
    if hi is not None and v > hi:
        _fail(field, f"{v} exceeds the allowed maximum {hi}")
    return v


def _date(field, value):
    if not isinstance(value, str):
        _fail(field, f"must be a YYYY-MM-DD date string, got {value!r}")
    try:
        parsed = datetime.date.fromisoformat(value)
    except ValueError:
        _fail(field, f"must be a YYYY-MM-DD date string, got {value!r}")
    if parsed.isoformat() != value:
        _fail(field, f"must be a YYYY-MM-DD date string, got {value!r}")
    if not 1900 <= parsed.year <= 2100:
        _fail(field, f"year {parsed.year} is outside the plausible "
                     f"reading range 1900-2100, got {value!r}")
    return parsed


def validate_payload(payload, as_of=None):
    """Validate the whole payload; return the decision date (as_of).

    ``as_of`` (CLI --as-of) overrides the payload field when given.
    Raises WellContractError naming the first corrupt field; nothing
    is scored on a corrupt payload, so a sheet is never printed from
    partially trusted input.
    """
    if not isinstance(payload, dict):
        _fail("payload", f"must be a JSON object, got {type(payload).__name__}")
    wells = payload.get("wells")
    if not isinstance(wells, list) or not wells:
        _fail("wells", "must be a non-empty list of wells")
    crews = payload.get("crews", 2)
    if isinstance(crews, bool) or not isinstance(crews, int) or crews < 1:
        _fail("crews", f"must be an integer >= 1, got {crews!r}")
    _number("horizon_days", payload.get("horizon_days", 60),
            lo=0, lo_exclusive=True)
    decision = as_of if as_of is not None else payload.get("as_of")
    decision_date = (_date("as_of", decision) if decision is not None
                     else datetime.date.today())

    for i, w in enumerate(wells):
        where = f"wells[{i}]"
        if not isinstance(w, dict):
            _fail(where, f"must be an object, got {type(w).__name__}")
        for field in ("name", "district"):
            v = w.get(field)
            if not isinstance(v, str) or not v.strip():
                _fail(f"{where}.{field}",
                      f"must be a non-empty string, got {v!r}")
        where = f"well {w['name']!r}"
        people = w.get("people")
        if (isinstance(people, bool)
                or not isinstance(people, (int, float))
                or not math.isfinite(float(people))
                or float(people) != int(float(people))
                or float(people) < 0):
            _fail(f"{where}.people",
                  f"must be an integer >= 0, got {people!r}")
        _number(f"{where}.critical_depth_m", w.get("critical_depth_m"),
                lo=0, hi=MAX_DEPTH_M, lo_exclusive=True)
        if "crew_days" in w:
            _number(f"{where}.crew_days", w["crew_days"],
                    lo=0, lo_exclusive=True)
        if "travel_days" in w:
            _number(f"{where}.travel_days", w["travel_days"], lo=0)
        if "has_alternative" in w and not isinstance(w["has_alternative"],
                                                     bool):
            _fail(f"{where}.has_alternative",
                  f"must be true or false, got {w['has_alternative']!r}")
        readings = w.get("readings")
        if not isinstance(readings, list):
            _fail(f"{where}.readings",
                  f"must be a list of [date, depth_m] pairs, "
                  f"got {type(readings).__name__}")
        for j, pair in enumerate(readings):
            field = f"{where}.readings[{j}]"
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                _fail(field, f"must be a [date, depth_m] pair, got {pair!r}")
            _date(f"{field}[0]", pair[0])
            _number(f"{field}[1]", pair[1], lo=0, hi=MAX_DEPTH_M)
    return decision_date
