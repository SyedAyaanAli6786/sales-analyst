"""Permission engine. Reads permission_matrix + users_and_roles and builds per-request scoped views.

The metric compiler only ever references the scoped views (si, ret, cr, ag, sc, tg, wx) created on a
per-request cursor, so scope cannot be changed from the prompt. Every value interpolated below (region,
sub-region, territory, user id) comes from the users table of an already-verified user, never from the question.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from warehouse.db import cursor, get_con


class Scope:
    """Values of permission_matrix.access_scope."""

    NONE = "None"
    GLOBAL = "Global"
    OWN_REGION = "Own region"
    OWN_SUB_REGION = "Own sub-region"
    OWN_TERRITORY = "Own territory"
    ASSIGNED = "Assigned distributors"
    OWN_LEVELS = (OWN_REGION, OWN_SUB_REGION, OWN_TERRITORY)  # scopes tied to the user's own place in the hierarchy


DOMAINS = ["sell_in", "returns", "targets", "dealer_scans", "receivables", "schemes_credits", "weather"]
# which scoped view serves which domain
DOMAIN_VIEW = {
    "sell_in": "si", "returns": "ret", "targets": "tg", "dealer_scans": "sc",
    "receivables": "ag", "schemes_credits": "cr", "weather": "wx",
}  # fmt: skip
AMOUNT_COLUMNS = ["amt_local", "amt_usd", "unit_price_local", "discount_pct"]  # removed for quantities-only roles
MASKED = "(aggregate only)"
AGGREGATE_ONLY_ROLE = "Chief Digital Officer"
BI_ROLE = "BI Analyst"
LOYALTY_ROLE = "Loyalty Program Manager"


@dataclass
class DomainAccess:
    scope: str = Scope.NONE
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

    def can(self, domain: str) -> bool:
        return self.domains[domain].scope != Scope.NONE

    def scope_label(self) -> str:
        """Short name of what this user can see in sell-in, for notes and messages."""
        return {
            Scope.GLOBAL: "Global",
            Scope.OWN_TERRITORY: self.territory,
            Scope.OWN_SUB_REGION: self.sub_region,
            Scope.OWN_REGION: self.region,
            Scope.ASSIGNED: "Assigned distributors",
        }.get(self.domains["sell_in"].scope, "No sell-in access")


class UnknownUser(Exception):
    pass


def load_policy(user_id: str) -> Policy:
    """The user's role and, per data domain, what they may see. Raises UnknownUser for ids not in users_and_roles."""
    c = get_con().cursor()
    user = c.execute(
        "select user_id, role, region, sub_region, territory_code, primary_language from users_and_roles where user_id=?",
        [user_id],
    ).fetchone()
    if not user:
        raise UnknownUser(user_id)
    uid, role, region, sub_region, territory, language = user
    rows = c.execute(
        "select data_domain, access_scope, coalesce(notes,'') from permission_matrix where role=?", [role]
    ).fetchall()
    default = next(((scope, note) for domain, scope, note in rows if domain == "*"), (Scope.NONE, ""))
    specific = {domain: (scope, note) for domain, scope, note in rows if domain != "*"}
    policy = Policy(uid, role, region, sub_region, territory, language)
    for domain in DOMAINS:
        scope, note = specific.get(domain, default)
        policy.domains[domain] = DomainAccess(
            scope=scope,
            note=note,
            quantities_only="Quantities only" in note or (role == LOYALTY_ROLE and domain == "sell_in"),
            loyalty_only=role == LOYALTY_ROLE and domain == "schemes_credits",
        )
    policy.aggregate_only = role == AGGREGATE_ONLY_ROLE
    policy.business_questions_allowed = role != BI_ROLE
    return policy


def _scope_where(p: Policy, domain: str) -> str:
    """Row filter for a domain, as SQL over the clean view's columns."""
    scope = p.domains[domain].scope
    if scope == Scope.GLOBAL:
        return "true"
    if scope == Scope.OWN_REGION:
        return f"region_code = '{p.region}'"
    if scope == Scope.OWN_SUB_REGION:
        return f"sub_region = '{p.sub_region}'"
    if scope == Scope.OWN_TERRITORY:
        return f"territory_code = '{p.territory}'"
    if scope == Scope.ASSIGNED:
        return f"distributor_id IN (SELECT distributor_id FROM distributors WHERE kam_user_id = '{p.user_id}')"
    return "false"


def _view_columns(c, p: Policy, domain: str) -> str:
    """The SELECT list of a scoped view: all columns, minus amounts for quantities-only roles, distributor identity masked for aggregate-only."""
    access = p.domains[domain]
    columns = "*" if not access.quantities_only else f"* EXCLUDE ({', '.join(AMOUNT_COLUMNS)})"
    if p.aggregate_only and domain != "weather":
        base = {r[0] for r in c.execute(f"describe main.c_{DOMAIN_VIEW[domain]}").fetchall()}
        masked = [f"'{MASKED}' AS {col}" for col in ("distributor_id", "distributor_name") if col in base]
        if masked:
            columns += f" REPLACE ({', '.join(masked)})"
    return columns


def scoped_session(p: Policy):
    """Return a cursor whose temp views si/ret/cr/ag/sc/tg/wx are scoped to the user and stripped of
    forbidden columns. Domains with no access get no view at all (querying them errors)."""
    c = cursor()
    for domain in DOMAINS:
        access = p.domains[domain]
        if access.scope == Scope.NONE:
            continue
        where = _scope_where(p, domain) + (" AND scheme_type = 'Loyalty'" if access.loyalty_only else "")
        view = DOMAIN_VIEW[domain]
        c.execute(f"CREATE TEMP VIEW {view} AS SELECT {_view_columns(c, p, domain)} FROM main.c_{view} WHERE {where}")
    # scope-filtered dimension table for distributor lists
    c.execute(
        f"CREATE TEMP VIEW dist AS SELECT * FROM main.dim_dist WHERE {_scope_where(p, 'sell_in') if p.can('sell_in') else 'false'}"
    )
    return c


def entity_in_scope(p: Policy, territory=None, sub_region=None, region=None, distributor=None) -> bool:
    """True if the named place or distributor is inside the user's sell-in scope. Used to refuse out-of-scope questions."""
    scope = p.domains["sell_in"].scope
    if scope == Scope.GLOBAL:
        return True
    c = get_con().cursor()
    if distributor:
        row = c.execute(
            "select territory_code, sub_region, region_code, kam_user_id from dim_dist where distributor_id=?", [distributor]
        ).fetchone()
        if not row:
            return False
        territory, sub_region, region, key_account_manager = row
        if scope == Scope.ASSIGNED:
            return key_account_manager == p.user_id
    if territory:
        row = c.execute("select sub_region, region_code from territories where territory_code=?", [territory]).fetchone()
        if not row:
            return False
        sub_region, region = row
    # a user scoped to a level can only name entities known at that level or below
    own = {
        Scope.OWN_TERRITORY: (territory, p.territory),
        Scope.OWN_SUB_REGION: (sub_region, p.sub_region),
        Scope.OWN_REGION: (region, p.region),
    }
    named, mine = own.get(scope, (None, None))
    return bool(named) and named == mine
