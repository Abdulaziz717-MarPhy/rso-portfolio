"""Source register: decay, leak-test status and current location.

Run from the repo root:
    .venv/bin/python 01-source-register/src/register.py
    .venv/bin/python 01-source-register/src/register.py --today 2026-11-30   (fixed date)

All data in data/ is SYNTHETIC.
"""

import argparse
import math
import sys
from pathlib import Path

import pandas as pd

# ROOT is the 01-source-register folder (one level above src/).
ROOT = Path(__file__).resolve().parent.parent
SOURCES_CSV = ROOT / "data" / "sources.csv"
MOVEMENTS_CSV = ROOT / "data" / "movements.csv"

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

# ASSUMPTION: 6 months between leak tests. SSG-57 only asks for a valid leak
# test certificate (para 10.7(c), ISO 9978) and gives no interval.
# The real interval comes from the licence conditions.
LEAK_TEST_INTERVAL_MONTHS = 6

# "Due soon" window in days.
DUE_SOON_DAYS = 30

# Half-lives in years.
# Source: IAEA SSG-57, Table I-1 (Cs-137 = 30.2 y, Am-241/Be = 433 y).
# The Am-241/Be source decays with the half-life of Am-241.
HALF_LIFE_YEARS = {
    "Cs-137": 30.2,
    "Am-241/Be": 433.0,
    "Am-241": 433.0,
}

# Source: 1 Ci = 3.7e10 Bq (definition). 1 GBq = 1e9 Bq, so 1 Ci = 37 GBq.
BQ_PER_CI = 3.7e10
BQ_PER_GBQ = 1e9

# Average year length in days.
DAYS_PER_YEAR = 365.25

# Activities in data/sources.csv (SYNTHETIC) for the 6 logging sources follow
# the typical ranges in IAEA SSG-57, Table I-1: Cs-137 37-74 GBq, Am-241/Be 20-800 GBq.
# ASSUMPTION: the two check sources (0.0037 GBq Cs-137, 0.00037 GBq Am-241)
# are my own small values. SSG-57 gives no check-source activity.

SOURCES_COLUMNS = [
    "serial", "nuclide", "type", "initial_activity_GBq",
    "ref_date", "location", "last_leak_test", "data_label",
]
MOVEMENTS_COLUMNS = ["serial", "from", "to", "datetime", "signed_by", "data_label"]


class DataError(Exception):
    """Bad input data. The message says what to fix."""


# ---------------------------------------------------------------------------
# Loading and validation
# ---------------------------------------------------------------------------

def _read_csv(path, required):
    if not Path(path).exists():
        raise DataError(f"{path}: file not found")
    df = pd.read_csv(path, dtype=str, skipinitialspace=True)
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise DataError(f"{Path(path).name}: missing column(s): {', '.join(missing)}")
    if df.empty:
        raise DataError(f"{Path(path).name}: no rows")
    return df


def _parse_dates(df, column, name, key="serial"):
    parsed = pd.to_datetime(df[column], errors="coerce", format="mixed")
    bad = df[parsed.isna()]
    if not bad.empty:
        rows = ", ".join(f"{r[key]} ({r[column]!r})" for _, r in bad.iterrows())
        raise DataError(f"{name}: invalid or empty date in '{column}' for: {rows}")
    return parsed


def load_sources(path=SOURCES_CSV, today=None):
    df = _read_csv(path, SOURCES_COLUMNS)
    name = Path(path).name

    dupes = df[df["serial"].duplicated()]["serial"].tolist()
    if dupes:
        raise DataError(f"{name}: duplicate serial(s): {', '.join(dupes)}")

    df["ref_date"] = _parse_dates(df, "ref_date", name)
    df["last_leak_test"] = _parse_dates(df, "last_leak_test", name)

    activity = pd.to_numeric(df["initial_activity_GBq"], errors="coerce")
    bad = df[~(activity > 0)]  # also catches NaN
    if not bad.empty:
        rows = ", ".join(f"{r.serial} ({r.initial_activity_GBq!r})" for r in bad.itertuples())
        raise DataError(f"{name}: initial_activity_GBq must be a number above 0: {rows}")
    df["initial_activity_GBq"] = activity

    unknown = df[~df["nuclide"].isin(HALF_LIFE_YEARS)]
    if not unknown.empty:
        rows = ", ".join(f"{r.serial} ({r.nuclide!r})" for r in unknown.itertuples())
        raise DataError(
            f"{name}: no half-life known for: {rows}. "
            f"Known nuclides: {', '.join(HALF_LIFE_YEARS)}"
        )

    if today is not None:
        t = pd.Timestamp(today)
        for col in ("ref_date", "last_leak_test"):
            future = df[df[col] > t]["serial"].tolist()
            if future:
                raise DataError(f"{name}: '{col}' is after today ({t.date()}) for: {', '.join(future)}")
    early = df[df["last_leak_test"] < df["ref_date"]]["serial"].tolist()
    if early:
        raise DataError(f"{name}: last_leak_test is before ref_date for: {', '.join(early)}")

    return df


def load_movements(path=MOVEMENTS_CSV, sources=None):
    df = _read_csv(path, MOVEMENTS_COLUMNS)
    name = Path(path).name
    df["datetime"] = _parse_dates(df, "datetime", name)
    if sources is not None:
        unknown = sorted(set(df["serial"]) - set(sources["serial"]))
        if unknown:
            raise DataError(f"{name}: serial(s) not in sources.csv: {', '.join(unknown)}")
    return df.sort_values("datetime", kind="stable").reset_index(drop=True)


# ---------------------------------------------------------------------------
# Calculations
# ---------------------------------------------------------------------------

def decay_fraction(years, half_life_years):
    """Fraction of the initial activity left after `years`.

    A = A0 * exp(-ln(2) * t / T_half)
    """
    return math.exp(-math.log(2) * years / half_life_years)


def gbq_to_ci(gbq):
    return gbq * BQ_PER_GBQ / BQ_PER_CI


def add_decay(sources, today):
    """Add age, current activity (GBq and Ci) and percent remaining."""
    today = pd.Timestamp(today)
    out = sources.copy()
    out["age_years"] = (today - out["ref_date"]).dt.days / DAYS_PER_YEAR
    fractions = [
        decay_fraction(age, HALF_LIFE_YEARS[nuc])
        for age, nuc in zip(out["age_years"], out["nuclide"])
    ]
    out["percent_left"] = [f * 100 for f in fractions]
    out["current_GBq"] = out["initial_activity_GBq"] * pd.Series(fractions, index=out.index)
    out["current_Ci"] = out["current_GBq"].apply(gbq_to_ci)
    return out


def add_leak_status(sources, today, months=LEAK_TEST_INTERVAL_MONTHS):
    """Add next leak-test due date, days left and status."""
    today = pd.Timestamp(today)
    out = sources.copy()
    out["leak_due"] = out["last_leak_test"] + pd.DateOffset(months=months)
    out["days_left"] = (out["leak_due"] - today).dt.days

    def status(days):
        if days < 0:
            return "OVERDUE"
        if days <= DUE_SOON_DAYS:
            return "DUE IN 30 DAYS"
        return "OK"

    out["status"] = out["days_left"].apply(status)
    return out


def current_locations(movements):
    """Current location of each serial = 'to' of its last movement."""
    last = movements.sort_values("datetime", kind="stable").groupby("serial").tail(1)
    return last.set_index("serial")["to"]


def check_locations(sources, movements):
    """Return warning strings. Empty list means everything matches."""
    warnings = []
    current = current_locations(movements)
    for r in sources.itertuples():
        if r.serial not in current.index:
            warnings.append(f"{r.serial}: no movements recorded (sources.csv says {r.location})")
        elif current[r.serial] != r.location:
            warnings.append(
                f"{r.serial}: sources.csv says {r.location}, "
                f"last movement says {current[r.serial]}"
            )
    # Each move should start where the previous one ended.
    for serial, g in movements.groupby("serial"):
        g = g.reset_index(drop=True)
        for i in range(1, len(g)):
            if g.loc[i, "from"] != g.loc[i - 1, "to"]:
                warnings.append(
                    f"{serial}: move at {g.loc[i, 'datetime']} starts from {g.loc[i, 'from']} "
                    f"but the previous move ended at {g.loc[i - 1, 'to']}"
                )
    return warnings


def build_register(sources, movements, today):
    reg = add_decay(sources, today)
    reg = add_leak_status(reg, today)
    current = current_locations(movements)
    reg["current_location"] = reg["serial"].map(current).fillna(reg["location"])
    return reg


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

def summary_table(reg):
    t = pd.DataFrame({
        "serial": reg["serial"],
        "nuclide": reg["nuclide"],
        "A0 GBq": reg["initial_activity_GBq"].map(lambda x: f"{x:g}"),
        "age y": reg["age_years"].map(lambda x: f"{x:.1f}"),
        "now GBq": reg["current_GBq"].map(lambda x: f"{x:.3g}"),
        "now Ci": reg["current_Ci"].map(lambda x: f"{x:.3g}"),
        "% left": reg["percent_left"].map(lambda x: f"{x:.1f}"),
        "leak due": reg["leak_due"].dt.strftime("%Y-%m-%d"),
        "days": reg["days_left"],
        "status": reg["status"],
        "location": reg["current_location"],
    })
    return t.to_string(index=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description="RSO source register (SYNTHETIC data)")
    parser.add_argument("--today", help="date to use instead of today, YYYY-MM-DD")
    args = parser.parse_args(argv)

    try:
        today = pd.Timestamp(args.today) if args.today else pd.Timestamp.today().normalize()
    except ValueError:
        print(f"ERROR: --today must look like 2026-11-30, got {args.today!r}")
        return 1

    try:
        sources = load_sources(today=today)
        movements = load_movements(sources=sources)
    except DataError as e:
        print(f"ERROR: {e}")
        return 1

    for w in check_locations(sources, movements):
        print(f"WARNING: {w}")

    reg = build_register(sources, movements, today)

    print(f"SOURCE REGISTER as of {today.date()}  (SYNTHETIC data)")
    print(f"Leak-test interval: {LEAK_TEST_INTERVAL_MONTHS} months (assumption)\n")
    print(summary_table(reg))
    print()
    print(reg["status"].value_counts().to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
