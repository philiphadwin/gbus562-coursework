"""Find and check an organization folder for the HR agent and MCP server.

An organization folder holds, directly inside it:
    hr-docs/            the HR policy documents (.html, .htm, .md or .txt)
    employees.csv       one row per employee: an email column plus leave-balance columns
    system_prompt.txt   the agent's instructions for this organization

--org takes the folder's path, or just its name if it sits in week-04 (e.g. --org ridgeline-hotels).
Without --org, week-04/hartwell-hr is used.
"""

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_ORG = "hartwell-hr"
REQUIRED = ("hr-docs", "employees.csv", "system_prompt.txt")
DB_ROOT = HERE / "chroma_db"  # one subfolder per organization; ignored by Git (chroma_db/)


class OrgError(Exception):
    pass


class Org:
    def __init__(self, folder):
        self.dir = folder
        self.name = folder.name
        self.docs_dir = folder / "hr-docs"
        self.employees_csv = folder / "employees.csv"
        self.system_prompt_file = folder / "system_prompt.txt"
        slug = re.sub(r"[^A-Za-z0-9_-]+", "-", folder.name).strip("-") or "org"
        self.db_dir = DB_ROOT / slug


def resolve_org(value=None):
    """Return an Org for --org VALUE (a path, or a folder name in week-04). Raises OrgError."""
    value = (value or DEFAULT_ORG).strip()
    candidates = [Path(value), HERE / value]
    folder = next((p.resolve() for p in candidates if p.is_dir()), None)
    if folder is None:
        raise OrgError(f"Organization folder not found: {value} "
                       f"(looked in the current folder and in {HERE.name}).")

    missing = [name for name in REQUIRED if not (folder / name).exists()]
    if missing:
        hint = ""
        nested = [p for p in folder.iterdir() if p.is_dir() and all((p / n).exists() for n in REQUIRED)]
        if nested:
            hint = (f" They are one level down, in {nested[0].name}/; move them up so they sit "
                    f"directly in {folder.name}/.")
        raise OrgError(f"{folder.name}/ is missing {', '.join(missing)}.{hint}")
    return Org(folder)
