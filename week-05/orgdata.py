"""Read one company's supply data without assuming its file or column names.

A company folder (e.g. week-05/brookfield-bikes) holds five CSV files, a prompts/ folder
and a supplier-emails/ folder. The CSV files are recognised by their header rows, not their
names, and each column is matched to a concept (part, product, quantity, parts per unit,
ship day, ...) from its header. Matching is by keywords, so "qty_per_bike",
"parts_per_machine" and "Units per unit" all count as parts per unit.

If a needed column can't be found, or two columns fit equally well, load_org raises
OrgDataError naming the file, its headers and what was missing, rather than guessing.

    org = load_org("copperline-coffee")   # a folder under week-05, or any path
    org.parts, org.bom, org.inbound, org.orders, org.suppliers   # rows with standard keys
    org.column_map                        # which header became which concept, per file
"""

import csv
import re
from datetime import date
from pathlib import Path

WEEK05 = Path(__file__).resolve().parent
DEFAULT_ORG = "brookfield-bikes"


class OrgDataError(ValueError):
    pass


# ---------- finding the folder ----------

def resolve_org(org=None):
    """A folder path, or the name of a folder under week-05. None means Brookfield."""
    org = org or DEFAULT_ORG
    for p in (Path(org), WEEK05 / org):
        if p.is_dir():
            p = p.resolve()
            missing = [n for n in ("prompts", "supplier-emails") if not (p / n).is_dir()]
            if missing:
                raise OrgDataError(f"{p} has no {' or '.join(missing)} folder.")
            return p
    raise OrgDataError(f"No company folder {org!r} (looked in {Path(org).resolve()} and "
                       f"{WEEK05 / org}).")


def display_name(folder):
    """'copperline-coffee' -> 'Copperline Coffee'."""
    return " ".join(w.capitalize() for w in re.split(r"[-_ ]+", Path(folder).name) if w)


# ---------- matching headers to concepts ----------

def _norm(header):
    """'Qty_Per-Bike ' -> 'qty per bike'."""
    return re.sub(r"[^a-z0-9]+", " ", header.lower()).strip()


# concept -> (patterns, best first; a pattern that rules a column out)
CONCEPTS = {
    "part_id": ([r"^(part|component|sku)( (id|no|num|number|code))?$",
                 r"\b(part|component)\b.*\b(id|no|num|number|code)\b", r"\bsku\b"],
                r"\bper\b|desc|name|qty|quantity"),
    "description": ([r"desc", r"^(part|component)( name)?$", r"\bname\b"],
                    r"supplier|vendor|contact|customer|\bid\b"),
    "on_hand": ([r"on ?hand", r"\b(in stock|stock|inventory|available)\b"], None),
    "supplier": ([r"^(supplier|vendor)( name)?$", r"\b(supplier|vendor)\b"],
                 r"contact|e ?mail|phone|\bid\b"),
    "contact_name": ([r"^contact( name)?$", r"\bcontact\b.*\bname\b",
                      r"\b(rep|representative|account manager)\b"], r"e ?mail|phone"),
    "contact_email": ([r"e ?mail"], None),
    "product": ([r"^(model|product|machine|item)( (name|id|code))?$",
                 r"\b(model|product|machine)\b"], r"\bper\b|qty|quantity|count"),
    "per_unit": ([r"\bper\b", r"\b(usage|each)\b"], None),
    "qty": ([r"^(qty|quantity|units|count)$",
             r"\b(qty|quantity|units|count)\b",
             r"^(bikes|machines|bicycles)$"], r"\bper\b|on ?hand|short"),
    "ship_day": ([r"\bship", r"\b(due|deliver|delivery|promised)\b"], r"arriv"),
    "arrival_day": ([r"arriv", r"\beta\b", r"\b(due|expected)\b"], r"\bship"),
    "po_number": ([r"^po\b", r"purchase order", r"\bpo (no|num|number|id)\b"], None),
    "order_id": ([r"^order( (id|no|num|number))?$", r"\border\b.*\b(id|no|num|number)\b"],
                 r"purchase|\bpo\b"),
    "customer": ([r"^(customer|client|account)( name)?$", r"\b(customer|client)\b"],
                 r"e ?mail|phone|\bid\b|contact"),
    "penalty": ([r"penalt", r"late fee", r"liquidated"], None),
}

# Each file type: a concept only that file has (to recognise it), then the columns it needs
# and the ones it can do without.
ROLES = {
    "bom":       ("per_unit", ["product", "part_id", "per_unit"], []),
    "orders":    ("customer", ["order_id", "customer", "product", "qty", "ship_day"],
                  ["penalty", "contact_email"]),
    "parts":     ("on_hand", ["part_id", "on_hand", "supplier"], ["description"]),
    "inbound":   ("arrival_day", ["part_id", "qty", "arrival_day"], ["po_number", "supplier"]),
    "suppliers": ("contact_email", ["supplier", "contact_name", "contact_email"], ["part_id"]),
}
ROLE_ORDER = ["bom", "orders", "parts", "inbound", "suppliers"]


def _matches(concept, headers):
    """Headers matching a concept at its best rank (usually one)."""
    patterns, exclude = CONCEPTS[concept]
    for pat in patterns:
        hits = [h for h in headers
                if re.search(pat, _norm(h)) and not (exclude and re.search(exclude, _norm(h)))]
        if hits:
            return hits
    return []


def _map_columns(path, headers, role):
    _, required, optional = ROLES[role]
    mapping, used = {}, set()
    for concept in required + optional:
        hits = [h for h in _matches(concept, headers) if h not in used]
        if len(hits) > 1:
            raise OrgDataError(f"{path.name}: can't tell which column holds {concept}; "
                               f"{hits} all fit. Headers: {headers}")
        if hits:
            mapping[concept] = hits[0]
            used.add(hits[0])
        elif concept in required:
            raise OrgDataError(f"{path.name} looks like the {role} file, but no column holds "
                               f"{concept}. Headers: {headers}")
    return mapping


def _role_of(path, headers, taken):
    for role in ROLE_ORDER:
        if role not in taken and _matches(ROLES[role][0], headers):
            return role
    return None


# ---------- reading values ----------

def to_int(value, what):
    v = (value or "").replace(",", "").strip()
    try:
        return int(float(v))
    except ValueError:
        m = re.fullmatch(r"(-?\d+)\s*(days?)?", v, re.I)
        if m:
            return int(m.group(1))
        raise OrgDataError(f"{what}: {value!r} is not a whole number.")


def to_day(value, what, today=None):
    """Days from today. Accepts a number of days, or a date (YYYY-MM-DD or M/D/YYYY)."""
    v = (value or "").strip()
    for parse in (date.fromisoformat, _us_date):
        try:
            return (parse(v) - (today or date.today())).days
        except ValueError:
            pass
    return to_int(v, what)


def _us_date(v):
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", v)
    if not m:
        raise ValueError(v)
    return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))


def to_bool(value):
    return (value or "").strip().lower() in {"yes", "y", "true", "t", "1", "x"}


# ---------- loading a company ----------

class Org:
    def __init__(self, folder):
        self.folder = resolve_org(folder)
        self.name = display_name(self.folder)
        self.prompts = self.folder / "prompts"
        self.emails = self.folder / "supplier-emails"
        self.column_map = {}   # role -> (file name, {concept: header})
        self._load()

    def _load(self):
        tables = {}
        for path in sorted(self.folder.glob("*.csv")):
            with open(path, newline="", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                headers = [h.strip() for h in (reader.fieldnames or [])]
                rows = [{(k or "").strip(): (v or "").strip() for k, v in r.items()}
                        for r in reader]
            role = _role_of(path, headers, tables)
            if role is None:
                raise OrgDataError(f"Can't tell what {path.name} holds. Headers: {headers}")
            cols = _map_columns(path, headers, role)
            self.column_map[role] = (path.name, cols)
            tables[role] = [{c: r.get(h, "") for c, h in cols.items()} for r in rows
                            if any(r.values())]
        missing = [r for r in ROLES if r not in tables]
        if missing:
            raise OrgDataError(f"{self.folder} is missing a CSV file for: {', '.join(missing)}. "
                               f"Found: {[f for f, _ in self.column_map.values()]}")

        f = lambda role: self.column_map[role][0]
        self.parts = {}
        for r in tables["parts"]:
            pid = r["part_id"].upper()
            self.parts[pid] = {"part_id": pid, "description": r.get("description", ""),
                               "on_hand": to_int(r["on_hand"], f"{f('parts')} on hand"),
                               "supplier": r["supplier"]}
        self.bom = [{"product": r["product"], "part_id": r["part_id"].upper(),
                     "qty_per_unit": to_int(r["per_unit"], f"{f('bom')} parts per unit")}
                    for r in tables["bom"]]
        self.inbound = [{"po_number": r.get("po_number", ""), "part_id": r["part_id"].upper(),
                         "supplier": r.get("supplier", ""),
                         "qty": to_int(r["qty"], f"{f('inbound')} quantity"),
                         "arrives_in_days": to_day(r["arrival_day"], f"{f('inbound')} arrival")}
                        for r in tables["inbound"]]
        self.orders = [{"order_id": r["order_id"], "customer": r["customer"],
                        "contact_email": r.get("contact_email", ""), "product": r["product"],
                        "qty": to_int(r["qty"], f"{f('orders')} quantity"),
                        "ship_in_days": to_day(r["ship_day"], f"{f('orders')} ship day"),
                        "late_penalty": to_bool(r.get("penalty"))}
                       for r in tables["orders"]]
        self.suppliers = [{"supplier": r["supplier"], "contact_name": r["contact_name"],
                           "contact_email": r["contact_email"],
                           "part_id": r.get("part_id", "").upper()}
                          for r in tables["suppliers"]]

    def describe_columns(self):
        lines = []
        for role in ROLE_ORDER:
            name, cols = self.column_map[role]
            lines.append(f"{name} ({role}): " +
                         ", ".join(f"{c}={h!r}" for c, h in cols.items()))
        return "\n".join(lines)


def load_org(folder=None):
    return Org(folder)


if __name__ == "__main__":
    import sys
    org = load_org(sys.argv[1] if len(sys.argv) > 1 else None)
    print(f"{org.name}: {org.folder}\n{org.describe_columns()}")
