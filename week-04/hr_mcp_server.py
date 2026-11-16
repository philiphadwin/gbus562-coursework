"""MCP server for an organization's HR data: policy search and leave balances.

Tools:
  search_policy(query)       The 4 HR-document sections closest to the query, with source files.
  get_leave_balance(email)   An employee's leave balances (HR staff mode).
  get_leave_balance()        In --as-employee mode: only that one employee's balances, no inputs.

Usage (from the top of the repository):
    .venv\\Scripts\\python.exe week-04\\hr_mcp_server.py
    .venv\\Scripts\\python.exe week-04\\hr_mcp_server.py --org ridgeline-hotels
    .venv\\Scripts\\python.exe week-04\\hr_mcp_server.py --as-employee dana.whitfield@hartwellfoods.example
    .venv\\Scripts\\python.exe week-04\\hr_mcp_server.py --org ridgeline-hotels --rebuild   # re-index, then exit

--org names an organization folder (a path, or a folder name inside week-04) holding hr-docs/,
employees.csv and system_prompt.txt; see orgs.py. Without it, week-04/hartwell-hr is used.

The server talks MCP over stdio, so an AI app (Claude Code, or an agent) starts it; running it by
hand just waits for input. Each organization has its own Chroma index in
week-04/chroma_db/<folder name>/ (ignored by Git), rebuilt automatically when a document changes.

employees.csv column names are not fixed. From the header row the server works out which column
holds the work email address and which columns hold leave balances (see EmployeeFile).
"""

import argparse
import csv
import logging
import re
import sys

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

import hr_search
from orgs import OrgError, resolve_org

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Header words that mark a leave-balance column (matched against whole words of the header,
# so "employee_id" doesn't match "holiday" and "e-mail" isn't confused with anything).
LEAVE_WORDS = {"vacation", "sick", "personal", "pto", "leave", "holiday", "holidays", "floating",
               "float", "bereavement", "annual", "carryover", "carry", "flex", "comp"}
AMOUNT_WORDS = {"balance", "balances", "remaining", "left", "accrued", "available", "days", "day",
                "hours", "hrs", "hr", "used", "taken"}
NOT_BALANCE_WORDS = {"id", "phone", "date", "year", "years", "week", "weekly", "rate", "wage",
                     "salary", "pay", "scheduled", "schedule", "zip", "age", "number", "no", "per",
                     "start", "hire", "hired", "tenure", "email", "mail", "shift", "code"}
# Email-column qualifiers: the sender's address is a work address, not these.
OTHER_PERSON_WORDS = {"manager", "supervisor", "lead", "boss", "emergency", "contact", "personal",
                      "home", "alt", "alternate", "backup", "secondary", "spouse"}
WORK_WORDS = {"work", "company", "business", "corporate", "employee", "primary", "staff"}

log = logging.getLogger("hr_mcp_server")


def header_words(header):
    """'VacationDaysLeft' / 'vacation_days_left' / 'PTO Hrs (remaining)' -> lowercase words."""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", header)
    spaced = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", spaced)
    return set(re.findall(r"[a-z]+|\d+", spaced.lower()))


def to_number(value):
    value = (value or "").strip().replace(",", "")
    try:
        n = float(value)
    except ValueError:
        return None
    return int(n) if n.is_integer() else n


class EmployeeFile:
    """employees.csv with its columns worked out from the header row.

    email column:    a header containing the word "email" or "mail" (preferring work/company
                     addresses over manager, emergency, personal or home addresses); if no header
                     says so, the column whose values look like email addresses.
    balance columns: headers naming a kind of leave (vacation, sick, PTO, ...) or an amount
                     (days, hours, remaining, left, balance, ...), but not ids, dates, phone
                     numbers, pay or schedules. Their original names are kept, so units such as
                     days or hours stay visible.
    Every other column (name, department, manager, ...) is returned as-is under "details".
    The file is read on every lookup, so edits show up without restarting the server.
    """

    def __init__(self, path):
        self.path = path

    def _read(self):
        with self.path.open(newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            headers = [h.strip() for h in (reader.fieldnames or [])]
            rows = [{(k or "").strip(): (v or "").strip() for k, v in row.items() if k is not None}
                    for row in reader]
        return headers, rows

    @staticmethod
    def _email_score(header):
        words = header_words(header)
        return len(words & WORK_WORDS) - 2 * len(words & OTHER_PERSON_WORDS)

    def columns(self):
        """Return (headers, rows, email_column or None, [balance columns])."""
        headers, rows = self._read()

        named = [h for h in headers if header_words(h) & {"email", "mail"}]
        if not named:  # no header says email; look for a column of email-like values
            for h in headers:
                values = [r.get(h, "") for r in rows if r.get(h, "")]
                if values and sum(bool(EMAIL_RE.match(v)) for v in values) >= 0.8 * len(values):
                    named.append(h)
        email_col = max(named, key=self._email_score) if named else None  # max keeps the first tie

        balance_cols = []
        for h in headers:
            words = header_words(h)
            if h == email_col or words & NOT_BALANCE_WORDS:
                continue
            if words & (LEAVE_WORDS | AMOUNT_WORDS) or {"time", "off"} <= words:
                balance_cols.append(h)
        return headers, rows, email_col, balance_cols

    def describe(self):
        headers, rows, email_col, balance_cols = self.columns()
        return (f"{self.path.name}: {len(rows)} employees; email column: {email_col or 'NOT FOUND'}; "
                f"balance columns: {', '.join(balance_cols) or 'NONE FOUND'}")

    def find(self, email):
        """Return {email, balances, details} for this email (case-insensitive), or None."""
        wanted = (email or "").strip().lower()
        if not wanted:
            return None
        headers, rows, email_col, balance_cols = self.columns()
        if email_col is None:
            raise ToolError(
                f"{self.path.name} has no recognizable email column, so no balance can be looked "
                "up. Do not state or guess any leave balance; say a person from HR will check it."
            )
        for row in rows:
            if row.get(email_col, "").lower() == wanted:
                balances = {}
                for h in balance_cols:
                    n = to_number(row.get(h, ""))
                    balances[h] = n if n is not None else (row.get(h) or None)
                details = {h: (row.get(h) or None) for h in headers
                           if h != email_col and h not in balance_cols}
                return {"email": row[email_col], "balances": balances, "details": details}
        return None


def balance_for(employees, email):
    record = employees.find(email)
    if record is None:
        raise ToolError(
            f"No employee record matches '{email}'. Do not state, estimate, or guess any leave "
            "balance for this person. Say that the balance could not be found and that a person "
            "from HR will check it."
        )
    return record


BALANCE_NOTE = (
    "The result has the employee's email, \"balances\" (each leave balance under its column name "
    "from the employee file; the column name says what it is and whether it counts days or "
    "hours), and \"details\" (the other columns, such as name, department and manager). Quote "
    "balances with the unit their column name gives, and don't convert between days and hours."
)


def build_server(org, collection, employees, as_employee=None):
    mcp = MCPServer(
        f"{org.name}-hr",
        instructions=(
            f"HR data for the organization in {org.name}. Use search_policy for questions about "
            "HR policy and cite the source file of each fact you use. Use get_leave_balance for "
            "leave balances. Only state policies and numbers that these tools return."
        ),
    )

    @mcp.tool(annotations=READ_ONLY)
    def search_policy(query: str) -> dict:
        """Search this organization's HR policy documents (for example time off, sick leave,
        leave of absence, benefits, remote work, conduct, and reporting workplace concerns).

        Returns the 4 document sections closest to the query, best match first. Each has the
        source file name, the document title and section, a similarity score from 0 to 1, and the
        section text. Cite the source file for every policy fact you use, e.g.
        [leave-policy.html]. Low similarity scores mean the documents may not cover the question;
        if no section actually answers it, say so rather than guessing.

        Args:
            query: What to look up, in plain words, e.g. "carry over unused vacation days".
        """
        query = query.strip()
        if not query:
            raise ToolError("The search query is empty. Give a few words describing the policy topic.")
        return {"query": query, "results": hr_search.search(collection, query)}

    if as_employee:
        @mcp.tool(name="get_leave_balance", annotations=READ_ONLY,
                  description=(
                      "Get the leave balances of the employee this session is for. Takes no "
                      "inputs. It can only return this one employee's record; there is no way to "
                      "look up anyone else's. " + BALANCE_NOTE))
        def get_own_leave_balance() -> dict:
            return balance_for(employees, as_employee)
    else:
        @mcp.tool(annotations=READ_ONLY,
                  description=(
                      "Look up an employee's leave balances by their work email address (for HR "
                      "staff). Argument: email, the employee's work email address. " + BALANCE_NOTE))
        def get_leave_balance(email: str) -> dict:
            return balance_for(employees, email)

    return mcp


def main():
    parser = argparse.ArgumentParser(description="MCP server for an organization's HR data.")
    parser.add_argument("--org", metavar="FOLDER",
                        help="organization folder (path, or name inside week-04) with hr-docs/, "
                             "employees.csv and system_prompt.txt; default: hartwell-hr")
    parser.add_argument("--as-employee", metavar="EMAIL",
                        help="serve only this employee's leave balance; get_leave_balance takes no inputs")
    parser.add_argument("--rebuild", action="store_true",
                        help="rebuild the HR document index, then exit")
    args = parser.parse_args()

    # stdout carries the MCP protocol, so all logging goes to stderr.
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(name)s: %(message)s")

    try:
        org = resolve_org(args.org)
    except OrgError as e:
        log.error("%s", e)
        sys.exit(2)
    log.info("Organization: %s", org.name)

    if args.rebuild:
        collection = hr_search.get_collection(org.docs_dir, org.db_dir, rebuild=True)
        log.info("Rebuilt the index: %d chunks.", collection.count())
        return

    employees = EmployeeFile(org.employees_csv)
    log.info("%s", employees.describe())

    if args.as_employee:
        args.as_employee = args.as_employee.strip()
        try:
            found = employees.find(args.as_employee) is not None
        except ToolError:
            found = False
        if not found:
            log.warning("--as-employee %s matches no record in %s; get_leave_balance will return "
                        "an error.", args.as_employee, org.employees_csv.name)
        log.info("Employee mode: get_leave_balance serves only %s", args.as_employee)

    # Build or open the index, and load the embedding model, before accepting requests,
    # so the first search isn't slow enough to time out.
    collection = hr_search.get_collection(org.docs_dir, org.db_dir)
    hr_search.search(collection, "warm up")

    build_server(org, collection, employees, args.as_employee).run("stdio")


if __name__ == "__main__":
    main()
