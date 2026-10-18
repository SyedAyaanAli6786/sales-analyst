from warehouse.db import get_con

c = get_con().cursor()


def one(sql):
    return c.execute(sql).fetchone()[0]


def test_duplicates_removed():
    assert (
        one("select count(*) from sell_in_orders") == 17302 and one("select count(distinct line_id) from sell_in_orders") == 17047
    )
    assert one("select count(*) from c_si") == 17047 and one("select count(*) from c_ret") == 1000
    assert one("select count(*) from returns") == 1020
    assert one("select count(*) from schemes_and_credits") == one("select count(*) from c_cr")


def test_territory_from_master():
    legacy = one(
        "select count(*) from sell_in_orders s join distributors d using (distributor_id) where s.territory_code <> d.territory_code"
    )
    assert legacy > 1000  # ~7.9% rows carry old or miscased codes in the raw data
    assert (
        one("select count(*) from c_si s join distributors d using (distributor_id) where s.territory_code <> d.territory_code")
        == 0
    )
    assert one("select count(*) from c_si where region_code is null") == 0


def test_negative_lines():
    # 63 raw (duplicates included); 61 distinct lines after de-duplication, recorded in NOTES
    assert one("select count(*) from sell_in_orders where quantity < 0") == 63
    assert one("select count(*) from c_si where quantity < 0") == 61


def test_currency_from_transaction():
    assert set(r[0] for r in c.execute("select distinct currency from c_si where territory_code='EU-UK1'").fetchall()) == {"GBP"}
    assert set(r[0] for r in c.execute("select distinct currency from c_si where territory_code='NA-K01'").fetchall()) == {"CAD"}
    assert one("select count(distinct currency) from c_si") == 6


def test_fx_rule():
    assert one("select min(n) from (select count(*) n from fx_rates group by date_trunc('month', rate_date), currency)") >= 15
    assert one("select count(*) from fx_rates where currency='USD'") == 0
    assert one("select count(*) from c_si where currency <> 'USD' and amt_usd is null") == 0


def test_orphan_returns_kept():
    assert one("select count(*) from c_ret where original_order_id not in (select order_id from c_si)") == 124


def test_freshness_view():
    br = c.execute(
        "select last_ok_date::VARCHAR, stale from freshness where table_name='sell_in_orders' and region='BR'"
    ).fetchone()
    assert br == ("2026-09-21", True)
    assert one("select stale from freshness where table_name='sell_in_orders' and region='EU'") is False
    assert one("select last_ok_date::VARCHAR from freshness where table_name='receivables_aging' and region='BR'") == "2026-07-31"
    assert one("select count(*) from table_load_log where region <> 'BR' and region <> 'GLOBAL' and status <> 'Success'") == 0
