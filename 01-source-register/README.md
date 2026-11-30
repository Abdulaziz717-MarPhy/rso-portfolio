# 01 — Source Register and Decay Tracker

Reads two CSV files (sources and movements) for a made-up well logging base.
Works out the current activity of each source, when its next leak test is due, and where it is now. Writes an Excel register and a decay chart.

All data here is SYNTHETIC. Serial numbers, names and readings are invented.

## Problem

An RPO at a well logging base has to know every day which sources exist, where each one is, how strong it is now, and when its next leak test is due. A missed leak test or a source nobody can locate is a regulatory finding. A spreadsheet that does this by hand goes wrong easily, so I wanted one that works it out from the raw records.

## How to run

From the repo root, on a clean clone:

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python 01-source-register/src/export.py
```

This writes three files: `output/register.xlsx`, `output/decay_chart.png` and `output/due_list.png`.

Other commands:

```
.venv/bin/python 01-source-register/src/register.py   # summary table in the terminal
.venv/bin/python 01-source-register/src/checks.py     # simple asserts for the maths
```

Add `--today 2026-11-30` to `register.py` or `export.py` to fix the date. Without it, the scripts use today's date, so the statuses change as time passes.

## What I built

- `data/sources.csv`: 8 sources (3 Cs-137 density, 3 Am-241/Be neutron, 2 check sources).
- `data/movements.csv`: 16 moves between base store, logging truck and rig site.
- `src/register.py`: loads and validates the CSVs, then does the decay, leak-test and location work.
- `src/export.py`: writes the Excel file (Inventory, Due list, Movements) and the chart.
- `src/checks.py`: asserts for the decay formula and the Ci/GBq conversion.

Bad input stops the script with a clear message (missing column, bad date, activity not above zero, unknown nuclide, duplicate serial).

## How it works

Decay:

```
A = A0 * exp(-ln(2) * t / T_half)
```

`A0` is the activity on the reference date, `t` is the time since then, and `T_half` is the half-life. After one half-life the activity is 50%.

Half-lives are from IAEA SSG-57, Table I-1: Cs-137 = 30.2 y, Am-241 = 433 y. An Am-241/Be source decays with the half-life of the Am-241.

Other rules:

- Ci: 1 Ci = 3.7 × 10¹⁰ Bq = 37 GBq.
- Leak-test due date = last test + 6 months.
- Status: `OVERDUE` if the due date is before today, `DUE IN 30 DAYS` if it is today or within the next 30 days, otherwise `OK`.
- Current location = the "to" of the last movement for that serial. If it does not match the `location` column in `sources.csv`, the script prints a warning.

### I checked this by hand

Cs-137, 10 years after the reference date:

```
10 / 30.2           = 0.3311 half-lives
0.3311 * ln(2)      = 0.3311 * 0.6931 = 0.2295
exp(-0.2295)        = 0.795  ->  79.5 % of A0 left
```

`checks.py` gets 79.49 %. A second hand check from the table, SYN-CS-003 (37 GBq, 9.8 years old): 9.8 / 30.2 = 0.325 half-lives, 2^(-0.325) = 0.798, so 29.5 GBq. The register shows 29.5 GBq.

## Decay chart

![Activity of the 6 logging sources over the next 20 years](output/decay_chart.png)

*Activity of the 6 logging sources over the next 20 years, log scale, from the dashed line (today). The 2 check sources are left out because their activity is far too small for this scale. The Am-241/Be lines look almost flat because the half-life is 433 years.*

## Leak-test due list

![Leak-test due list, overdue first](output/due_list.png)

*The Due list sheet of `register.xlsx`, drawn as a picture from the same data (not a screenshot of Excel). Red is OVERDUE, amber is DUE IN 30 DAYS.*

## Assumptions and limits

- **Synthetic data.** Every row is labelled `SYNTHETIC`. Nothing comes from a real company or a real licence.
- **Leak-test interval is an assumption.** I used 6 months (`LEAK_TEST_INTERVAL_MONTHS` in `register.py`). SSG-57 only asks for a valid leak-test certificate for each source (para 10.7(c), ISO 9978). It does not give an interval. The real interval comes from the licence conditions, which I have not seen.
- **Check-source activities are my own values.** 0.0037 GBq of Cs-137 and 0.00037 GBq of Am-241. SSG-57 gives no activity for check sources, so I picked small, plausible numbers.
- **Logging-source activities follow SSG-57, Table I-1:** Cs-137 37–74 GBq, Am-241/Be 20–800 GBq. The Am-241/Be and Cs-137 sources in the CSV are inside those ranges.
- **Half-lives are rounded** to the values in SSG-57 Table I-1. Other tables give slightly different numbers (for example 30.1 y for Cs-137). The difference is small for this use.
- **Age uses 365.25 days per year.** The "6 months" uses calendar months.
- **Location is stored twice** (in `sources.csv` and in the movement log). The movement log is the one the code trusts. The other column is only used to catch mistakes.
- **No Bq/Ci unit input checking, no user accounts, no database.** This is a learning project, not a licensed record-keeping tool.

## References

- IAEA, *Radiation Safety in Well Logging*, Specific Safety Guide SSG-57. Table I-1 (typical activities, half-lives), para 10.7 (leak testing).
- ISO 9978, *Radiation protection — Sealed radioactive sources — Leakage test methods* (named in SSG-57; I did not read the standard itself).
