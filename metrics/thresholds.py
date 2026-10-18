"""Business thresholds in one place, so a policy change is a one-line edit rather than a search."""

CREDIT_ISSUE_POLICY_DAYS = 30  # scheme credits should be issued within this many days of accrual
STOPPED_BUYING_DAYS = 90  # no order for this long, after ordering in the same window a year earlier
DEALER_SCAN_GAP_DAYS = 90  # enrolled dealer with no scan for this long
GAP_WINDOW_DAYS = 120  # stock-gap index compares this window with the same window a year earlier
GAP_FLAG_THRESHOLD = 1.5  # index at or above this is flagged (screening signal, not a prediction)
