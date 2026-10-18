"""Fiscal calendar. FY runs Oct-Sep; FY2026 = 2025-10-01..2026-09-30. Today is the extract date."""

import calendar
from dataclasses import dataclass
from datetime import date, timedelta

TODAY = date(2026, 9, 30)  # extract date, never the system clock
CURRENT_FY = 2026


@dataclass(frozen=True)
class Period:
    start: date
    end: date
    label: str

    def clip(self, as_of):
        return Period(self.start, min(self.end, as_of) if as_of else self.end, self.label)


def fy_bounds(fy: int) -> Period:
    return Period(date(fy - 1, 10, 1), date(fy, 9, 30), f"FY{fy}")


def fq_bounds(fy: int, q: int) -> Period:
    sm = {1: (fy - 1, 10), 2: (fy, 1), 3: (fy, 4), 4: (fy, 7)}[q]
    y, m = sm
    em = m + 2
    return Period(date(y, m, 1), date(y, em, calendar.monthrange(y, em)[1]), f"Q{q} FY{fy}")


def fy_of(d: date) -> int:
    return d.year + 1 if d.month >= 10 else d.year


def fq_of(d: date) -> int:
    return 1 if d.month >= 10 else 2 if d.month <= 3 else 3 if d.month <= 6 else 4


def current_quarter() -> Period:
    return fq_bounds(fy_of(TODAY), fq_of(TODAY))


def previous_quarter() -> Period:
    """The fiscal quarter before the one containing TODAY."""
    fy, q = fy_of(TODAY), fq_of(TODAY)
    return fq_bounds(fy, q - 1) if q > 1 else fq_bounds(fy - 1, 4)


def month_of(d: date) -> Period:
    return Period(d.replace(day=1), d.replace(day=calendar.monthrange(d.year, d.month)[1]), d.strftime("%b %Y"))


def current_month() -> Period:
    return month_of(TODAY)


def previous_month() -> Period:
    return month_of(TODAY.replace(day=1) - timedelta(days=1))


def previous(p: Period) -> Period:
    """Same period one year earlier."""

    def sh(d):
        try:
            return d.replace(year=d.year - 1)
        except ValueError:
            return d.replace(year=d.year - 1, day=28)

    return Period(
        sh(p.start),
        sh(p.end),
        p.label.replace(str(CURRENT_FY), str(CURRENT_FY - 1)) if "FY" in p.label else p.label + " (prior year)",
    )


def lit(d: date) -> str:
    return f"DATE '{d.isoformat()}'"


# main sell-in windows from regions table (calendar months). BR has a main and a smaller peak.
SEASONS = {
    "BR": {"main": (7, 10), "small": (1, 2)},
    "NA": {"main": (12, 4)},
    "EU": {"spring": (2, 4), "autumn": (8, 10)},
    "IN": {"kharif": (5, 7), "rabi": (10, 11)},
}


def season_window(region: str, name: str, year: int) -> Period:
    """Season that STARTS in calendar `year`."""
    a, b = SEASONS[region][name]
    ey = year + 1 if b < a else year
    return Period(date(year, a, 1), date(ey, b, calendar.monthrange(ey, b)[1]), f"{region} {name} season {year}")
