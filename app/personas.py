"""Demo personas for the 'Viewing as' selector, and which roles get which pages. Identity is mocked: real deployments map SSO to users_and_roles."""

PERSONAS = [
    ("U042", "Territory Manager, IN-W01"),
    ("U022", "Territory Manager, BR-S01"),
    ("U014", "Territory Manager, NA-C01"),
    ("U005", "Regional Sales Manager, BR-South"),
    ("U009", "Regional Sales Manager, IN-West-South"),
    ("U002", "Global Sales Head"),
    ("U003", "Global Finance Controller"),
    ("U001", "Chief Digital Officer"),
    ("U013", "Regional Finance Controller, IN"),
    ("U083", "Key Account Manager, IN"),
    ("U070", "Field Agronomist, IN-W01"),
    ("U098", "Loyalty Program Manager, BR"),
    ("U090", "Sales Operations Analyst, IN"),
]

# Roles that see the Monday pack tab (the data layer still decides what the pack contains).
PACK_ROLES = (
    "Regional Sales Manager",
    "Global Sales Head",
    "Global Finance Controller",
    "Regional Finance Controller",
    "Sales Operations Analyst",
)

REGION_NAMES = {"IN": "India", "BR": "Brazil", "EU": "Europe", "NA": "North America"}
