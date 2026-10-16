-- Clean layer. Executed at startup on a working copy of the warehouse.
-- "Today" is the extract date, 2026-09-30. Nothing here reads the system clock.

CREATE OR REPLACE VIEW fx_month AS
SELECT date_trunc('month', rate_date)::DATE AS m, currency, avg(local_per_usd) AS rate
FROM fx_rates GROUP BY 1, 2;

CREATE OR REPLACE VIEW dim_dist AS
SELECT d.distributor_id, d.distributor_name, d.territory_code, t.region_code, t.sub_region,
       t.territory_name, d.currency, d.tier, d.kam_user_id, d.credit_limit_local
FROM distributors d JOIN territories t USING (territory_code);

-- Sell-in: distinct lines, territory from the distributor master, USD at invoice-month average rate.
CREATE OR REPLACE VIEW c_si AS
WITH r AS (SELECT DISTINCT * FROM sell_in_orders)
SELECT r.line_id, r.order_id, r.order_date, r.invoice_date, r.distributor_id, dd.distributor_name,
       dd.territory_code, dd.region_code, dd.sub_region, r.product_id, p.product_name, p.category,
       r.doc_type, r.quantity, r.unit_price_local, r.discount_pct,
       r.invoice_amount_local AS amt_local, r.currency,
       r.invoice_amount_local / coalesce(f.rate, 1) AS amt_usd
FROM r JOIN dim_dist dd USING (distributor_id)
LEFT JOIN products p USING (product_id)
LEFT JOIN fx_month f ON f.currency = r.currency AND f.m = date_trunc('month', r.invoice_date);

CREATE OR REPLACE VIEW c_ret AS
WITH r AS (SELECT DISTINCT * FROM returns)
SELECT r.return_id, r.return_date, r.credit_note_date, r.distributor_id, dd.distributor_name,
       dd.territory_code, dd.region_code, dd.sub_region, r.product_id, p.category,
       r.original_order_id, r.quantity, r.credit_amount_local AS credit_local, r.currency, r.reason,
       r.credit_amount_local / coalesce(f.rate, 1) AS credit_usd
FROM r JOIN dim_dist dd USING (distributor_id)
LEFT JOIN products p USING (product_id)
LEFT JOIN fx_month f ON f.currency = r.currency AND f.m = date_trunc('month', r.return_date);

CREATE OR REPLACE VIEW c_cr AS
SELECT c.credit_id, c.scheme_id, c.scheme_name, c.scheme_type, c.distributor_id, dd.distributor_name,
       dd.territory_code, dd.region_code, dd.sub_region, c.currency, c.period_start, c.period_end,
       c.accrual_date, c.issue_date, c.status, c.amount_local AS amt_local,
       c.amount_local / coalesce(f.rate, 1) AS amt_usd
FROM (SELECT DISTINCT * FROM schemes_and_credits) c JOIN dim_dist dd USING (distributor_id)
LEFT JOIN fx_month f ON f.currency = c.currency AND f.m = date_trunc('month', c.accrual_date);

CREATE OR REPLACE VIEW c_ag AS
SELECT a.snapshot_date, a.distributor_id, dd.distributor_name, dd.territory_code, dd.region_code, dd.sub_region,
       a.currency, a.credit_limit_local,
       a.total_outstanding_local AS outstanding_local, a.not_due_local,
       a.overdue_1_30_local, a.overdue_31_60_local, a.overdue_61_90_local, a.overdue_90_plus_local, a.disputed_local,
       a.total_outstanding_local / coalesce(f.rate, 1) AS outstanding_usd,
       a.not_due_local / coalesce(f.rate, 1) AS not_due_usd,
       a.overdue_1_30_local / coalesce(f.rate, 1) AS overdue_1_30_usd,
       a.overdue_31_60_local / coalesce(f.rate, 1) AS overdue_31_60_usd,
       a.overdue_61_90_local / coalesce(f.rate, 1) AS overdue_61_90_usd,
       a.overdue_90_plus_local / coalesce(f.rate, 1) AS overdue_90_plus_usd,
       a.disputed_local / coalesce(f.rate, 1) AS disputed_usd
FROM (SELECT DISTINCT * FROM receivables_aging) a JOIN dim_dist dd USING (distributor_id)
LEFT JOIN fx_month f ON f.currency = a.currency AND f.m = date_trunc('month', a.snapshot_date);

CREATE OR REPLACE VIEW c_sc AS
SELECT s.week_start, s.dealer_id, dl.dealer_name, dl.distributor_id, dd.territory_code, dd.region_code, dd.sub_region,
       s.product_id, s.packs_scanned
FROM (SELECT DISTINCT * FROM dealer_scans) s JOIN dealers dl USING (dealer_id)
JOIN dim_dist dd ON dd.distributor_id = dl.distributor_id;

CREATE OR REPLACE VIEW c_tg AS
SELECT g.territory_code, t.region_code, t.sub_region, g.fiscal_year, g.fiscal_quarter, g.quarter_start,
       g.product_category, g.currency, g.target_gross_local,
       g.target_gross_local / coalesce(f.rate, 1) AS target_usd
FROM targets g JOIN territories t USING (territory_code)
LEFT JOIN fx_month f ON f.currency = g.currency AND f.m = date_trunc('month', g.quarter_start);

CREATE OR REPLACE VIEW c_wx AS
SELECT w.*, t.region_code, t.sub_region FROM weather_weekly w JOIN territories t USING (territory_code);

CREATE OR REPLACE MACRO fy(d) AS CASE WHEN month(d) >= 10 THEN year(d) + 1 ELSE year(d) END;
CREATE OR REPLACE MACRO fq(d) AS CASE WHEN month(d) BETWEEN 10 AND 12 THEN 1 WHEN month(d) <= 3 THEN 2 WHEN month(d) <= 6 THEN 3 ELSE 4 END;

-- Freshness: one row per (table, region). Stale when >2 days behind the extract date or last load not Success.
CREATE OR REPLACE VIEW freshness AS
WITH l AS (
  SELECT table_name, region,
         max(max_business_date) FILTER (WHERE status = 'Success') AS last_ok_date,
         max(load_started_at) AS last_load_at,
         arg_max(status, load_started_at) AS last_status,
         count(*) FILTER (WHERE status <> 'Success' AND load_started_at >= TIMESTAMP '2026-08-31') AS bad_loads,
         count(*) FILTER (WHERE load_started_at >= TIMESTAMP '2026-08-31') AS loads,
         min(load_started_at) FILTER (WHERE status <> 'Success') AS first_bad_at
  FROM table_load_log GROUP BY 1, 2)
SELECT *, bad_loads::DOUBLE / nullif(loads, 0) AS bad_share_30d,
       (date_diff('day', last_ok_date, DATE '2026-09-30') > 2 OR last_status <> 'Success') AS stale
FROM l;
