# How the client should prove it works in production

## Why the CDO's plan will not prove anything

The plan is to give half the territories the analyst for a quarter and compare sell-in growth with the other half, possibly choosing the regions that are keenest (India "was very keen last time") or letting managers volunteer. Two problems:

1. **Seasonality.** Regions sell on different calendars. In the old bot's launch note, pilot territories (India and the UK) grew +62% quarter on quarter and everyone else fell -45%. On this extract, India plus UK grew +46% from Jan to Mar to Apr to Jun 2025 (USD, order-date basis) while all others fell -47%. The same two quarters in 2026, with the bot almost unused, gave +43% and -46%. That is kharif seasonality, not the bot. The Sales Head said it plainly: "You could have piloted a new coffee machine and shown the same chart."
2. **Selection.** Volunteers and keen regions differ from the rest in ways that also drive sales.

Sell-in growth is also the wrong outcome. Incentives pay on gross sell-in (90% to 130% attainment), so a growth metric invites loading, and loading comes back as returns months later.

## Proposed design

- **Matched pairs.** Within each sub-region, pair territories on last year's sales, number of distributors, share of sales in the main season and language. Randomise which territory in each pair gets the analyst. Pairing inside the sub-region holds season, weather and regional management constant.
- **Difference in differences.** Compare each pair's change from the same quarter last year, so the seasonal pattern cancels. Use a 4-week baseline before switch-on to check the pairs track each other.
- **Duration.** One full season window per region. Do not compare Indian kharif with Brazilian main season.
- **Governance.** Pre-register the metrics below. The analyst and briefs are for the field person. No one tracks whether a territory manager followed a recommendation, and nothing is linked to incentives or check-ins.

## Primary metrics (none is sell-in growth)

| Metric | Why | Source |
|---|---|---|
| Repeat weekly use by territory managers (second week onward) | Adoption that is not a launch spike | Audit log |
| BI ticket volume for recurring question types | The queue is the stated pain (30 to 40 requests a week, about 60 in a close week, from the BI lead) | Ticket system |
| Days to resolve overdue disputes | The credit-note problem is the field's first complaint | Receivables, credits |
| Credit-note lag (median, share within 30 days) | India is at a median 77 days against a 30-day policy | `credit_lag_days` |
| Wrong-number incidents | Target zero | Incident log, eval re-run monthly |
| Permission violations | Target zero | Audit log, permission tests |

Secondary: returns on loaded stock among territories using the pre-visit brief versus not (read with the stock-gap caveats), and time-to-answer for the stopped-buying question (8 days in the BI queue today, an interview statement).

## What the numbers in the prototype are, and are not

The exposures made visible by the analyst on the extract are **not benefits realised**: BR-South FY26 returns of $14.45M (13.9% of gross against about 0.7% the year before); India pending credits of 93 (about $1.33M) with a median lag of 77 days; Brazil 90+ day receivables of $6.27M; and a three-point swing in growth (+1.6% by order date, +4.9% by invoice date) caused by the date basis alone. The early-warning screen flagged 17 distributors as of Oct 2025, 11 of which later exceeded 5% returns (reproduced AUC 0.78, one event, threshold chosen after the fact).

## A formula for the client's own ticket counts

```
queue hours freed per week = recurring requests per week
                             x share answerable by certified metrics
                             x average handling hours per request
```

The client fills the three inputs from its ticket system. This repository supplies none of them, and claims no hours saved.
