"""The certified metric catalog: one entry per metric, with owner, definition, caveats and the builder that makes its SQL.

To add a metric: write a builder in `metrics/builders/`, add a `Metric(...)` entry here, and add a reference test.
"""

from __future__ import annotations

from metrics.builders import channel, receivables, sales, weather
from metrics.sql import GEO
from metrics.types import Metric

CATALOG: dict[str, Metric] = {
    m.id: m
    for m in [
        Metric(
            id="gross_sales_salesops",
            name="Sales (gross sell-in), Sales Ops",
            owner="Sales Operations",
            definition=(
                "Gross sell-in invoiced to distributors after on-invoice discount. Returns and credits are not "
                "deducted; negative lines are excluded."
            ),
            domains=["sell_in"],
            date_basis="order_date",
            currency_rule=(
                "Local billing currency. Never summed across currencies; cross-currency totals are converted to "
                "USD for display only."
            ),
            dims_allowed=GEO + ["category", "month", "currency"],
            caveats=["Used for targets and the incentive plan. Rewards loading because returns do not reduce it."],
            build=sales.gross_salesops,
            alt="gross_sales_usd_finance",
            source_ids="M01",
            needs_amounts=True,
        ),
        Metric(
            id="gross_sales_usd_finance",
            name="Gross invoiced (USD), Finance basis",
            owner="Finance",
            definition=(
                "All invoice lines, including negative lines, converted to USD at the monthly average rate of the invoice month."
            ),
            domains=["sell_in"],
            date_basis="invoice_date",
            currency_rule="USD at the invoice-month average rate (USD rate = 1).",
            dims_allowed=GEO + ["category", "month"],
            caveats=["Differs from the Sales Ops number by currency conversion, date basis and negative lines."],
            build=sales.gross_finance,
            alt="gross_sales_salesops",
            source_ids="M02 (gross part)",
            needs_amounts=True,
        ),
        Metric(
            id="packs_sold",
            name="Packs sold in",
            owner="Sales Operations",
            definition="Packs invoiced to distributors (positive lines).",
            domains=["sell_in"],
            date_basis="order_date",
            currency_rule="Quantity, no currency.",
            dims_allowed=GEO + ["category", "month"],
            caveats=["Quantity only; safe for roles without amount access."],
            build=sales.packs_sold,
        ),
        Metric(
            id="net_sales_finance",
            name="Net sales, Finance",
            owner="Finance",
            definition=(
                "All invoice lines (negatives included) minus returns by return date minus non-cancelled scheme "
                "credits by accrual date."
            ),
            domains=["sell_in", "returns", "schemes_credits"],
            date_basis="invoice_date; returns: return_date; credits: accrual_date",
            currency_rule="USD at the monthly average rate of each transaction's month.",
            dims_allowed=GEO,
            caveats=["Reported revenue basis (monthly close, board pack)."],
            build=sales.net_sales,
            alt="gross_sales_salesops",
            source_ids="M02",
            needs_amounts=True,
        ),
        Metric(
            id="return_rate_finance",
            name="Return rate, Finance",
            owner="Finance",
            definition="Returns credited in the period divided by gross invoiced in the same period.",
            domains=["sell_in", "returns"],
            date_basis="return_date (gross: invoice_date)",
            currency_rule="USD at monthly average rates.",
            dims_allowed=GEO + ["category"],
            caveats=["Mixes periods: returns of earlier seasons land in the period they are credited."],
            build=sales.return_rate_finance,
            alt="return_rate_salesops",
            source_ids="M06",
            needs_amounts=True,
        ),
        Metric(
            id="return_rate_salesops",
            name="Return rate, Sales Ops",
            owner="Sales Operations",
            definition=(
                "Packs returned from a season's orders divided by packs sold in that season. Orphan returns "
                "(original order before coverage) are not matched."
            ),
            domains=["sell_in", "returns"],
            date_basis="order date of the original order (season)",
            currency_rule="Quantity based.",
            dims_allowed=GEO + ["category"],
            caveats=[
                (
                    "124 returns point to orders before July 2024 and are excluded from the numerator here; they "
                    "remain valid in Finance."
                )
            ],
            build=sales.return_rate_salesops,
            alt="return_rate_finance",
            source_ids="M05",
        ),
        Metric(
            id="target_achievement",
            name="Target achievement",
            owner="Sales Operations",
            definition="Gross sales (Sales Ops) divided by target for the same territory and period.",
            domains=["sell_in", "targets"],
            date_basis="order_date",
            currency_rule="Local currency; multi-currency groups use USD for both sides (converted for display).",
            dims_allowed=["region_code", "sub_region", "territory_code", "category"],
            caveats=["Targets are gross. The incentive pays 90% to 130% on this ratio, which rewards loading."],
            build=sales.target_achievement,
            source_ids="M04",
            needs_amounts=True,
        ),
        Metric(
            id="overdue_total",
            name="Overdue receivables",
            owner="Finance",
            definition="Outstanding invoice value past due (1-30, 31-60, 61-90, 90+ days).",
            domains=["receivables"],
            date_basis="snapshot_date (month end)",
            currency_rule="USD at the snapshot-month average rate.",
            dims_allowed=GEO,
            caveats=["Latest snapshot is 31 Aug 2026; September runs after close."],
            build=receivables.overdue_total,
            source_ids="M08",
            needs_amounts=True,
            distributor_grain=True,
        ),
        Metric(
            id="overdue_90_plus",
            name="Overdue 90+ days (critical)",
            owner="Finance",
            definition="Outstanding value more than 90 days past due.",
            domains=["receivables"],
            date_basis="snapshot_date",
            currency_rule="USD at snapshot-month average rate.",
            dims_allowed=GEO,
            caveats=["Latest snapshot is 31 Aug 2026."],
            build=receivables.overdue_90_plus,
            source_ids="M08",
            needs_amounts=True,
        ),
        Metric(
            id="disputed_amount",
            name="Disputed overdue",
            owner="Finance",
            definition="Overdue amount flagged as disputed against a pending credit.",
            domains=["receivables"],
            date_basis="snapshot_date",
            currency_rule="USD at snapshot-month average rate.",
            dims_allowed=GEO,
            caveats=["Disputed flags are set by hand and lag the credit backlog."],
            build=receivables.disputed_amount,
            source_ids="M08",
            needs_amounts=True,
        ),
        Metric(
            id="receivables_outstanding",
            name="Total outstanding receivables",
            owner="Finance",
            definition="All open invoices at the snapshot.",
            domains=["receivables"],
            date_basis="snapshot_date",
            currency_rule="USD at snapshot-month average rate.",
            dims_allowed=GEO,
            caveats=[],
            build=receivables.receivables_outstanding,
            source_ids="M08",
            needs_amounts=True,
        ),
        Metric(
            id="pending_credits",
            name="Pending scheme credits",
            owner="Finance",
            definition=(
                "Scheme credits accrued and not yet issued as of the date (Issued after the as-of date counts as "
                "pending). Policy: issue within 30 days of accrual."
            ),
            domains=["schemes_credits"],
            date_basis="accrual_date",
            currency_rule="USD at the accrual-month average rate; local value kept.",
            dims_allowed=GEO + ["scheme_type"],
            caveats=["Cancelled credits are excluded."],
            build=receivables.pending_credits,
            needs_amounts=True,
            ignores_period=True,
        ),
        Metric(
            id="credit_lag_days",
            name="Credit-note lag",
            owner="Finance",
            definition=(
                "Days from accrual to issue for credits already issued (median, mean, p90, share within the 30-day policy)."
            ),
            domains=["schemes_credits"],
            date_basis="accrual_date to issue_date",
            currency_rule="n/a",
            dims_allowed=GEO,
            caveats=["Pending credits have no lag yet; see pending_credits."],
            build=receivables.credit_lag,
        ),
        Metric(
            id="last_order_date",
            name="Last order date",
            owner="Sales Operations",
            definition="Latest positive order per distributor.",
            domains=["sell_in"],
            date_basis="order_date",
            currency_rule="n/a",
            dims_allowed=GEO,
            caveats=["A gap is only meaningful against the distributor's own prior-year cadence; see stopped_buying."],
            build=channel.last_order_date,
            distributor_grain=True,
        ),
        Metric(
            id="stopped_buying",
            name="Stopped buying (self-relative)",
            owner="Sales Operations",
            definition=(
                "Distributors with no order for 90+ days up to their region's data end, that did order in the "
                "same 90-day window one year earlier."
            ),
            domains=["sell_in"],
            date_basis="order_date",
            currency_rule="Quantity based.",
            dims_allowed=["distributor_id"],
            caveats=[
                (
                    "Compares a distributor with itself, so seasonal buyers are not flagged for a normal off-season. "
                    "Brazil is measured to 21 Sep."
                )
            ],
            build=channel.stopped_buying,
            distributor_grain=True,
            ignores_period=True,
        ),
        Metric(
            id="channel_stock_gap_index",
            name="Channel stock gap index (screening signal)",
            owner="Analytics (this prototype)",
            definition=(
                "(Sell-in packs over the last 120 days / same window a year earlier) / (scanned packs, same "
                "ratio). Above 1.5 means stock is going in faster than it is scanned out."
            ),
            domains=["sell_in", "dealer_scans"],
            date_basis="order_date and scan week",
            currency_rule="Quantity based.",
            dims_allowed=["distributor_id", "territory_code", "sub_region", "region_code"],
            caveats=[
                (
                    "Screening signal, not a prediction. Validated on one event (Brazil, Oct 2025), threshold chosen "
                    "after seeing the data. Scan enrolment differs by region, so only self-vs-self ratios are used."
                )
            ],
            build=channel.stock_gap_index,
            ignores_period=True,
        ),
        Metric(
            id="sell_through_self",
            name="Sell-through, self vs own prior year",
            owner="Loyalty Program",
            definition=(
                "Packs scanned by enrolled dealers divided by packs sold in, for the same window, compared with "
                "the same window a year earlier."
            ),
            domains=["sell_in", "dealer_scans"],
            date_basis="scan week vs order date",
            currency_rule="Quantity based.",
            dims_allowed=["distributor_id", "territory_code", "sub_region", "region_code"],
            caveats=[
                ("Enrolment is NA 78%, BR 65%, EU 62%, IN 27%: never compare raw sell-through across distributors or regions.")
            ],
            build=channel.stock_gap_index,
            source_ids="M07",
        ),
        Metric(
            id="dealers_not_scanning",
            name="Enrolled dealers not scanning",
            owner="Loyalty Program",
            definition="Enrolled dealers whose latest scan is 90+ days before their region's data end.",
            domains=["dealer_scans"],
            date_basis="scan week",
            currency_rule="Quantity based.",
            dims_allowed=["distributor_id", "territory_code"],
            caveats=["Only enrolled dealers scan (India 27% enrolled), so absence of scans is not absence of sales."],
            build=channel.dealers_not_scanning,
            ignores_period=True,
        ),
        Metric(
            id="rainfall_pct_of_normal",
            name="Rainfall vs normal (descriptive)",
            owner="Data and BI",
            definition="Rainfall divided by the 20-year average for the same weeks.",
            domains=["weather"],
            date_basis="week_start",
            currency_rule="n/a",
            dims_allowed=["region_code", "sub_region", "territory_code", "month"],
            caveats=["Descriptive association only. Two seasons of data; never presented as a cause."],
            build=weather.rainfall_pct_of_normal,
        ),
        Metric(
            id="reconciliation_bridge",
            name="Sales Ops to Finance bridge",
            owner="Sales Ops and Finance",
            definition=("Walks Sales Ops gross to Finance net: USD conversion, date basis, negative lines, returns, credits."),
            domains=["sell_in", "returns", "schemes_credits"],
            date_basis="both, shown per step",
            currency_rule="USD for display",
            dims_allowed=["region_code", "sub_region", "territory_code"],
            caveats=["Both definitions are right for their purpose; the bridge makes the gap visible."],
            build=sales.reconciliation_bridge,
            needs_amounts=True,
        ),
        Metric(
            id="old_bot_sum_amount",
            name="Sum of the amount column (DO NOT USE)",
            owner="Old sales bot (BI config)",
            definition="SUM(invoice_amount_local) with no conversion, de-duplication or territory mapping.",
            domains=["sell_in"],
            date_basis="order_date",
            currency_rule="None. Currencies summed as stored.",
            dims_allowed=[],
            caveats=["Registry entry for the baseline only. Mixed-currency sums are about 13x the real USD figure."],
            build=None,
            source_ids="M03",
            do_not_use=True,
        ),
    ]
}


def get(metric_id: str) -> Metric:
    return CATALOG[metric_id]
