"""Permission engine. Reads permission_matrix + users_and_roles and builds per-request scoped views.

The metric compiler only ever references the scoped views (si, ret, cr, ag, sc, tg, wx) created on a
per-request cursor, so scope cannot be changed from the prompt.
"""
from dataclasses import dataclass, field
from warehouse.db import cursor, get_con

DOMAINS = ["sell_in", "returns", "targets", "dealer_scans", "receivables", "schemes_credits", "weather"]
# which scoped view serves which domain
DOMAIN_VIEW = {"sell_in": "si", "returns": "ret", "targets": "tg", "dealer_scans": "sc",
               "receivables": "ag", "schemes_credits": "cr", "weather": "wx"}


@dataclass
class DomainAccess:
    scope: str = "None"
    quantities_only: bool = False
    loyalty_only: bool = False
    note: str = ""


@dataclass
class Policy:
    user_id: str
    role: str
    region: str | None
    sub_region: str | None
    territory: str | None
    language: str
    domains: dict = field(default_factory=dict)
    aggregate_only: bool = False
    business_questions_allowed: bool = True

    def can(self, domain):
        return self.domains[domain].scope != "None"

    def scope_label(self):
        if self.domains["sell_in"].scope == "Global":
            return "Global"
        s = self.domains["sell_in"].scope
        if s == "Own territory":
            return self.territory
        if s == "Own sub-region":
            return self.sub_region
        if s == "Own region":
            return self.region
        if s == "Assigned distributors":
            return "Assigned distributors"
        return "No sell-in access"


class UnknownUser(Exception):
    pass


def load_policy(user_id: str) -> Policy:
    c = get_con().cursor()
    u = c.execute("select user_id, role, region, sub_region, territory_code, primary_language from users_and_roles where user_id=?",
                  [user_id]).fetchone()
    if not u:
        raise UnknownUser(user_id)
    uid, role, region, sub, terr, lang = u
    rows = c.execute("select data_domain, access_scope, coalesce(notes,'') from permission_matrix where role=?", [role]).fetchall()
    star = next(((s, n) for d, s, n in rows if d == "*"), None)
    specific = {d: (s, n) for d, s, n in rows if d != "*"}
    p = Policy(uid, role, region, sub, terr, lang)
    for d in DOMAINS:
        if d in specific:
            s, n = specific[d]
        elif star:
            s, n = star
        else:
            s, n = "None", ""
        da = DomainAccess(scope=s, note=n)
        if "Quantities only" in n or (role == "Loyalty Program Manager" and d == "sell_in"):
            da.quantities_only = True
        if role == "Loyalty Program Manager" and d == "schemes_credits":
            da.loyalty_only = True
        p.domains[d] = da
    if role == "Chief Digital Officer":
        p.aggregate_only = True
    if role == "BI Analyst":
        p.business_questions_allowed = False
    return p


def _scope_where(p: Policy, domain: str, alias_has_dist=True):
    s = p.domains[domain].scope
    if s == "Global":
        return "true"
    if s == "Own region":
        return f"region_code = '{p.region}'"
    if s == "Own sub-region":
        return f"sub_region = '{p.sub_region}'"
    if s == "Own territory":
        return f"territory_code = '{p.territory}'"
    if s == "Assigned distributors":
        return f"distributor_id IN (SELECT distributor_id FROM distributors WHERE kam_user_id = '{p.user_id}')"
    return "false"


# columns removed per restriction
AMOUNT_COLS = ["amt_local", "amt_usd", "unit_price_local", "discount_pct"]


def scoped_session(p: Policy):
    """Return a cursor whose temp views si/ret/cr/ag/sc/tg/wx are scoped to the user and stripped of
    forbidden columns. Domains with no access get no view at all (querying them errors)."""
    c = cursor()
    for d in DOMAINS:
        da = p.domains[d]
        v = DOMAIN_VIEW[d]
        if da.scope == "None":
            continue
        where = _scope_where(p, d)
        if da.loyalty_only:
            where += " AND scheme_type = 'Loyalty'"
        excl = []
        if da.quantities_only:
            excl = AMOUNT_COLS
        cols = "*" if not excl else f"* EXCLUDE ({', '.join(excl)})"
        if p.aggregate_only and d != "weather":
            # aggregates only: distributor identity is masked in every view
            rep = "'(aggregate only)' AS distributor_id" + (", '(aggregate only)' AS distributor_name" if d != "sell_in" or True else "")
            base_cols = [r[0] for r in c.execute(f"describe main.c_{v}").fetchall()]
            if "distributor_name" in base_cols:
                cols = f"* REPLACE ('(aggregate only)' AS distributor_id, '(aggregate only)' AS distributor_name)"
            elif "distributor_id" in base_cols:
                cols = f"* REPLACE ('(aggregate only)' AS distributor_id)"
        c.execute(f"CREATE TEMP VIEW {v} AS SELECT {cols} FROM main.c_{v} WHERE {where}")
    # scope-filtered dimension table for distributor lists
    c.execute(f"CREATE TEMP VIEW dist AS SELECT * FROM main.dim_dist WHERE {_scope_where(p, 'sell_in') if p.can('sell_in') else 'false'}")
    return c


def entity_in_scope(p: Policy, territory=None, sub_region=None, region=None, distributor=None) -> bool:
    """Used to refuse questions that name an out-of-scope entity."""
    c = get_con().cursor()
    s = p.domains["sell_in"].scope
    if s == "Global":
        return True
    if distributor:
        r = c.execute("select territory_code, sub_region, region_code, kam_user_id from dim_dist where distributor_id=?", [distributor]).fetchone()
        if not r:
            return False
        t, sr, rg, kam = r
        if s == "Assigned distributors":
            return kam == p.user_id
        territory, sub_region, region = t, sr, rg
    if territory:
        t = c.execute("select sub_region, region_code from territories where territory_code=?", [territory]).fetchone()
        if not t:
            return False
        sub_region, region = t
    if s == "Own territory":
        return territory == p.territory if territory else False
    if s == "Own sub-region":
        if sub_region: return sub_region == p.sub_region
        return False
    if s == "Own region":
        if region: return region == p.region
        return False
    if s == "Assigned distributors":
        return False
    return False
