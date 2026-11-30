"""Export the register to Excel and draw the decay chart. All data is SYNTHETIC.

Run from the repo root:
    .venv/bin/python 01-source-register/src/export.py
    .venv/bin/python 01-source-register/src/export.py --today 2026-11-30

Writes:
    01-source-register/output/register.xlsx
    01-source-register/output/decay_chart.png
    01-source-register/output/due_list.png   (the Due list sheet drawn as a picture)
"""

import argparse
import sys

import matplotlib

matplotlib.use("Agg")  # no window, just write the file
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import matplotlib.ticker
import pandas as pd
from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

import register as reg

OUTPUT_DIR = reg.ROOT / "output"
XLSX_PATH = OUTPUT_DIR / "register.xlsx"
CHART_PATH = OUTPUT_DIR / "decay_chart.png"
DUE_PNG_PATH = OUTPUT_DIR / "due_list.png"

CHART_YEARS = 20
CHECK_TYPE = "check"  # type value of the small check sources, left out of the chart

# Number formats. Activities go from 0.0004 to 740 GBq, so small values
# switch to scientific notation instead of showing 0.000.
# Anything below 0.01 shows in scientific notation (for example 3.70E-03).
FMT_ACTIVITY = "[>=1]0.0;[>=0.01]0.000;0.00E+00"
FMT_CI = "[>=1]0.00;[>=0.01]0.000;0.00E+00"
FMT_DATE = "yyyy-mm-dd"
FMT_DATETIME = "yyyy-mm-dd hh:mm"

HEADER_FILL = PatternFill("solid", fgColor="D9E1F2")
RED_FILL = PatternFill("solid", bgColor="FFC7CE")
RED_FONT = Font(color="9C0006")
AMBER_FILL = PatternFill("solid", bgColor="FFEB9C")
AMBER_FONT = Font(color="9C5700")


# ---------------------------------------------------------------------------
# Excel
# ---------------------------------------------------------------------------

def _py(value):
    """Convert pandas types to plain Python so openpyxl writes them cleanly."""
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()
    if hasattr(value, "item"):  # numpy number
        return value.item()
    return value


def write_sheet(ws, title, columns, rows, today):
    """columns: list of (header, key, number_format or None)."""
    ws["A1"] = f"{title} — SYNTHETIC data — as of {today.date()}"
    ws["A1"].font = Font(bold=True, size=13)

    for c, (header, _, _) in enumerate(columns, start=1):
        cell = ws.cell(row=2, column=c, value=header)
        cell.font = Font(bold=True)
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for r, row in enumerate(rows, start=3):
        for c, (_, key, fmt) in enumerate(columns, start=1):
            cell = ws.cell(row=r, column=c, value=_py(row[key]))
            if fmt:
                cell.number_format = fmt

    last_row = 2 + len(rows)
    last_col = get_column_letter(len(columns))
    ws.freeze_panes = "A3"
    ws.auto_filter.ref = f"A2:{last_col}{last_row}"

    # Width from the longest header or value. Row 1 (the title) is not counted:
    # it overflows to the right. Excel on Mac draws text wider than the
    # character count, so: width = longest * 1.25 + 3. Nothing is capped.
    for c, (header, key, fmt) in enumerate(columns, start=1):
        longest = max(
            [len(header) + 3]  # +3 for the filter button
            + [len(_display(row[key], fmt)) for row in rows]
        )
        ws.column_dimensions[get_column_letter(c)].width = round(longest * 1.25 + 3, 1)
    return last_row, last_col


def _display(value, fmt):
    """Text Excel will show for this value, so the width fits it."""
    value = _py(value)
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d %H:%M" if fmt == FMT_DATETIME else "%Y-%m-%d")
    if isinstance(value, (int, float)) and fmt:
        if fmt in (FMT_ACTIVITY, FMT_CI):
            if value >= 1:
                return f"{value:.1f}" if fmt == FMT_ACTIVITY else f"{value:.2f}"
            return f"{value:.3f}" if value >= 0.01 else f"{value:.2E}"
        if fmt == "0.0":
            return f"{value:.1f}"
        if fmt == "0":
            return f"{value:.0f}"
    return str(value)


def add_status_colours(ws, columns, last_row, last_col):
    status_col = get_column_letter([k for _, k, _ in columns].index("status") + 1)
    area = f"A3:{last_col}{last_row}"
    ws.conditional_formatting.add(
        area,
        FormulaRule(formula=[f'${status_col}3="OVERDUE"'], fill=RED_FILL, font=RED_FONT),
    )
    ws.conditional_formatting.add(
        area,
        FormulaRule(formula=[f'${status_col}3="DUE IN 30 DAYS"'], fill=AMBER_FILL, font=AMBER_FONT),
    )


DUE_COLUMNS = [
    ("Serial", "serial", None),
    ("Nuclide", "nuclide", None),
    ("Location", "current_location", None),
    ("Last leak test", "last_leak_test", FMT_DATE),
    ("Leak test due", "leak_due", FMT_DATE),
    ("Days left", "days_left", "0"),
    ("Status", "status", None),
    ("Data", "data_label", None),
]


def due_rows_sorted(register):
    """Overdue first (most negative days_left first)."""
    return register.sort_values("days_left", kind="stable").to_dict("records")


def build_workbook(register, movements, today):
    wb = Workbook()

    # --- Inventory
    inv_cols = [
        ("Serial", "serial", None),
        ("Nuclide", "nuclide", None),
        ("Type", "type", None),
        ("Initial (GBq)", "initial_activity_GBq", FMT_ACTIVITY),
        ("Ref date", "ref_date", FMT_DATE),
        ("Age (y)", "age_years", "0.0"),
        ("Now (GBq)", "current_GBq", FMT_ACTIVITY),
        ("Now (Ci)", "current_Ci", FMT_CI),
        ("% left", "percent_left", "0.0"),
        ("Last leak test", "last_leak_test", FMT_DATE),
        ("Leak test due", "leak_due", FMT_DATE),
        ("Days left", "days_left", "0"),
        ("Status", "status", None),
        ("Location", "current_location", None),
        ("Data", "data_label", None),
    ]
    ws = wb.active
    ws.title = "Inventory"
    rows = register.to_dict("records")
    last_row, last_col = write_sheet(ws, "Inventory", inv_cols, rows, today)
    add_status_colours(ws, inv_cols, last_row, last_col)

    # --- Due list: overdue first (most negative days_left first)
    ws = wb.create_sheet("Due list")
    last_row, last_col = write_sheet(ws, "Leak-test due list", DUE_COLUMNS, due_rows_sorted(register), today)
    add_status_colours(ws, DUE_COLUMNS, last_row, last_col)

    # --- Movements: full log, oldest first
    mov_cols = [
        ("Serial", "serial", None),
        ("From", "from", None),
        ("To", "to", None),
        ("Date and time", "datetime", FMT_DATETIME),
        ("Signed by", "signed_by", None),
        ("Data", "data_label", None),
    ]
    ws = wb.create_sheet("Movements")
    write_sheet(ws, "Movement log", mov_cols, movements.to_dict("records"), today)

    return wb


# ---------------------------------------------------------------------------
# Chart
# ---------------------------------------------------------------------------

def draw_chart(register, today, path=CHART_PATH):
    logging_sources = register[register["type"] != CHECK_TYPE]
    days = pd.date_range(today, periods=CHART_YEARS * 12 + 1, freq="MS")
    days = days.insert(0, today).drop_duplicates()
    years_ahead = (days - today).days / reg.DAYS_PER_YEAR

    # One colour family per nuclide, so Cs-137 and Am-241/Be are easy to tell apart.
    colours = {"Cs-137": ["#1b4f9c", "#4a7fcb", "#8fb3e6"],
               "Am-241/Be": ["#b5470c", "#e0782c", "#f2a76b"]}
    used = {n: 0 for n in colours}

    fig, ax = plt.subplots(figsize=(9, 5.2))
    for r in logging_sources.itertuples():
        half_life = reg.HALF_LIFE_YEARS[r.nuclide]
        activity = [
            r.initial_activity_GBq * reg.decay_fraction(r.age_years + y, half_life)
            for y in years_ahead
        ]
        colour = colours[r.nuclide][used[r.nuclide] % 3]
        used[r.nuclide] += 1
        ax.plot(days, activity, color=colour, linewidth=2)
        ax.annotate(f" {r.serial}  ({r.nuclide})", (days[-1], activity[-1]),
                    va="center", fontsize=8, color=colour)

    ax.axvline(today, color="#444444", linestyle="--", linewidth=1)
    ax.annotate(f"today {today.date()}", (today, 0.02), xytext=(4, 0),
                textcoords="offset points", fontsize=8, color="#444444",
                xycoords=("data", "axes fraction"), va="bottom")  # low on the chart, clear of the title

    ax.set_yscale("log")
    ax.set_ylabel("Activity (GBq, log scale)")
    ax.set_title(f"Activity of the 6 logging sources, next {CHART_YEARS} years (SYNTHETIC data)")
    ax.xaxis.set_major_locator(mdates.YearLocator(5, month=1, day=1))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    # Space on the left so the "today" line is visible, and on the right for the labels.
    ax.set_xlim(days[0] - pd.Timedelta(days=int(365.25 * 1.5)),
                days[-1] + pd.Timedelta(days=int(365.25 * 5.5)))
    ax.set_yticks([20, 50, 100, 200, 500, 1000])
    ax.yaxis.set_major_formatter(matplotlib.ticker.ScalarFormatter())
    ax.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    ax.grid(True, which="major", alpha=0.3)
    ax.spines[["top", "right"]].set_visible(False)

    fig.text(0.01, 0.01,
             "The 2 check sources (SYN-CK-*) are left out. Their activity is too small for this scale.",
             fontsize=8, color="#444444")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(path, dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------------------
# Due list as a picture
# ---------------------------------------------------------------------------

def draw_due_table(register, today, path=DUE_PNG_PATH):
    """Draw the Due list sheet as a PNG: same columns, same colours as the Excel file."""
    rows = due_rows_sorted(register)
    headers = [h for h, _, _ in DUE_COLUMNS]
    cells = [[_display(r[k], f) for _, k, f in DUE_COLUMNS] for r in rows]

    colours = {  # same colours as the Excel conditional formatting
        "OVERDUE": ("#FFC7CE", "#9C0006"),
        "DUE IN 30 DAYS": ("#FFEB9C", "#9C5700"),
    }

    fig, ax = plt.subplots(figsize=(10, 0.4 * (len(rows) + 1) + 0.6))
    ax.axis("off")
    table = ax.table(cellText=cells, colLabels=headers, cellLoc="left", loc="upper left",
                     bbox=[0, 0, 1, 1])
    table.auto_set_font_size(False)
    table.set_fontsize(10)
    table.auto_set_column_width(list(range(len(headers))))

    status_col = [k for _, k, _ in DUE_COLUMNS].index("status")
    for (row, col), cell in table.get_celld().items():
        cell.set_edgecolor("#BBBBBB")
        if row == 0:
            cell.set_facecolor("#D9E1F2")
            cell.set_text_props(fontweight="bold")
        else:
            fill, text = colours.get(rows[row - 1]["status"], ("white", "black"))
            cell.set_facecolor(fill)
            cell.set_text_props(color=text)

    fig.suptitle(f"Leak-test due list — SYNTHETIC data — as of {today.date()}",
                 x=0.01, ha="left", fontsize=12, fontweight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(path, dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(description="Export the SYNTHETIC source register")
    parser.add_argument("--today", help="date to use instead of today, YYYY-MM-DD")
    args = parser.parse_args(argv)

    try:
        today = pd.Timestamp(args.today) if args.today else pd.Timestamp.today().normalize()
    except ValueError:
        print(f"ERROR: --today must look like 2026-11-30, got {args.today!r}")
        return 1

    try:
        sources = reg.load_sources(today=today)
        movements = reg.load_movements(sources=sources)
    except reg.DataError as e:
        print(f"ERROR: {e}")
        return 1

    for w in reg.check_locations(sources, movements):
        print(f"WARNING: {w}")

    register = reg.build_register(sources, movements, today)

    OUTPUT_DIR.mkdir(exist_ok=True)
    build_workbook(register, movements, today).save(XLSX_PATH)
    draw_chart(register, today)
    draw_due_table(register, today)
    print(f"wrote {XLSX_PATH.relative_to(reg.ROOT.parent)}")
    print(f"wrote {CHART_PATH.relative_to(reg.ROOT.parent)}")
    print(f"wrote {DUE_PNG_PATH.relative_to(reg.ROOT.parent)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
