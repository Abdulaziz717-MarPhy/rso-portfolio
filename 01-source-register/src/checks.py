"""Simple checks for register.py. No pytest, just asserts.

Run from the repo root:  .venv/bin/python 01-source-register/src/checks.py
"""

import math

import pandas as pd

import register as r

CS137 = r.HALF_LIFE_YEARS["Cs-137"]


def check_ten_years():
    # Hand check: 10 / 30.2 = 0.3311 half-lives. exp(-0.6931 * 0.3311) = 0.795
    pct = r.decay_fraction(10, CS137) * 100
    assert abs(pct - 79.5) < 0.1, f"expected ~79.5 %, got {pct:.2f} %"
    print(f"ok  Cs-137 after 10 y = {pct:.2f} % (hand: 79.5 %)")


def check_one_half_life():
    pct = r.decay_fraction(CS137, CS137) * 100
    assert math.isclose(pct, 50.0, rel_tol=1e-12), f"expected 50 %, got {pct}"
    print(f"ok  Cs-137 after one half-life = {pct:.1f} %")


def check_curie():
    gbq = 1 * r.BQ_PER_CI / r.BQ_PER_GBQ
    assert math.isclose(gbq, 37.0), f"1 Ci should be 37 GBq, got {gbq}"
    assert math.isclose(r.gbq_to_ci(37.0), 1.0), "37 GBq should be 1 Ci"
    print(f"ok  1 Ci = {gbq:g} GBq")


def check_leak_status():
    # Last test 2026-05-29 + 6 months = 2026-11-29. One day before today: OVERDUE.
    # Last test 2026-06-10 + 6 months = 2026-12-10. 10 days left: DUE IN 30 DAYS.
    df = pd.DataFrame({"last_leak_test": pd.to_datetime(["2026-05-29", "2026-06-10", "2026-09-15"])})
    out = r.add_leak_status(df, "2026-11-30")
    assert list(out["status"]) == ["OVERDUE", "DUE IN 30 DAYS", "OK"], list(out["status"])
    assert list(out["days_left"]) == [-1, 10, 105], list(out["days_left"])
    print("ok  leak-test status: OVERDUE / DUE IN 30 DAYS / OK")


if __name__ == "__main__":
    check_ten_years()
    check_one_half_life()
    check_curie()
    check_leak_status()
    print("all checks passed")
