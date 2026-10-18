"""Number formatting shared by composer, briefs and the claim check."""

SYM = {"USD": "$", "EUR": "EUR ", "GBP": "GBP ", "INR": "INR ", "BRL": "BRL ", "CAD": "CAD "}


def money(v, cur="USD", dec=1):
    if v is None:
        return "n/a"
    s = SYM.get(cur, cur + " ")
    a = abs(v)
    if a >= 1e9:
        t = f"{a / 1e9:,.2f}B"
    elif a >= 1e6:
        t = f"{a / 1e6:,.{dec}f}M"
    elif a >= 1e3:
        t = f"{a / 1e3:,.0f}K"
    else:
        t = f"{a:,.0f}"
    return ("-" if v < 0 else "") + s + t


def pct(v, dec=1):
    return "n/a" if v is None else f"{v * 100:.{dec}f}%"


def num(v, dec=0):
    return "n/a" if v is None else f"{v:,.{dec}f}"


def d(v):
    return v.strftime("%-d %b %Y") if v is not None else "n/a"
