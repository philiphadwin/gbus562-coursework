"""MCP server with Brookfield Bicycle Company's supply data (read-only).

Reads the CSV files in week-05/brookfield-bikes and offers three tools:

  get_part(part_id)
      Stock on hand, scheduled shipments, and the bike models that use the part.
  get_orders_for_part(part_id)
      Open orders that need the part: units needed (bikes x parts per bike), ship day, late penalty.
  check_coverage(part_id, arrivals)
      `arrivals` (quantity and day) replaces the part's scheduled shipments. Orders are filled
      complete, in ship-day order, so a short order holds up the ones after it. Each order comes
      back covered, or with units short and the first day it can ship.

Days are counted from today (day 0). Stock on hand is available on day 0; an arrival can be used
from the day it arrives. Each part is checked on its own (a Cargo E needs both MC-500 and BP-48,
but check_coverage("MC-500", ...) only looks at MC-500).

Run it from the top of the repository with the course virtual environment:
    .venv\\Scripts\\python.exe week-05\\supply_mcp_server.py
It speaks MCP over stdio, so on its own it just waits for a client. Logs go to stderr.
"""

import argparse
import csv
import logging
import sys
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import BaseModel, Field

DATA_DIR = Path(__file__).resolve().parent / "brookfield-bikes"
READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
log = logging.getLogger("supply-mcp")


class DataError(ValueError):
    """Bad input (unknown part, bad arrival); the server reports it as a tool error."""


def _read(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [{k.strip(): (v or "").strip() for k, v in row.items()} for row in csv.DictReader(f)]


class SupplyData:
    """The five CSV files, and the three questions the tools answer. No AI here."""

    def __init__(self, data_dir=DATA_DIR):
        d = Path(data_dir)
        self.parts = {r["part_id"]: {"part_id": r["part_id"], "description": r["description"],
                                     "on_hand": int(r["on_hand"]), "supplier": r["supplier"]}
                      for r in _read(d / "parts.csv")}
        self.bom = [{"model": r["model"], "part_id": r["part_id"],
                     "qty_per_bike": int(r["qty_per_bike"])}
                    for r in _read(d / "bill-of-materials.csv")]
        self.inbound = [{"po_number": r["po_number"], "part_id": r["part_id"],
                         "supplier": r["supplier"], "qty": int(r["qty"]),
                         "arrives_in_days": int(r["arrives_in_days"])}
                        for r in _read(d / "inbound.csv")]
        self.orders = [{"order_id": r["order_id"], "customer": r["customer"],
                        "contact_email": r["contact_email"], "model": r["model"],
                        "qty": int(r["qty"]), "ship_in_days": int(r["ship_in_days"]),
                        "late_penalty": r["late_penalty"].lower() == "yes"}
                       for r in _read(d / "orders.csv")]
        self.suppliers = [{"supplier": r["supplier"], "contact_name": r["contact_name"],
                           "contact_email": r["contact_email"], "part_id": r["part_id"]}
                          for r in _read(d / "suppliers.csv")]

    def _part_id(self, part_id):
        part_id = (part_id or "").strip().upper()
        if part_id not in self.parts:
            raise DataError(f"Unknown part_id {part_id!r}. Known parts: {', '.join(self.parts)}.")
        return part_id

    def get_part(self, part_id):
        part_id = self._part_id(part_id)
        shipments = sorted(
            ({"po_number": s["po_number"], "qty": s["qty"], "arrives_in_days": s["arrives_in_days"]}
             for s in self.inbound if s["part_id"] == part_id),
            key=lambda s: s["arrives_in_days"])
        models = [{"model": b["model"], "qty_per_bike": b["qty_per_bike"]}
                  for b in self.bom if b["part_id"] == part_id]
        return {**self.parts[part_id], "scheduled_shipments": shipments, "used_in_models": models}

    def get_orders_for_part(self, part_id):
        part_id = self._part_id(part_id)
        per_bike = {b["model"]: b["qty_per_bike"] for b in self.bom if b["part_id"] == part_id}
        orders = [{"order_id": o["order_id"], "customer": o["customer"], "model": o["model"],
                   "bikes": o["qty"], "units_needed": o["qty"] * per_bike[o["model"]],
                   "ship_day": o["ship_in_days"], "late_penalty": o["late_penalty"]}
                  for o in self.orders if o["model"] in per_bike]
        orders.sort(key=lambda o: (o["ship_day"], o["order_id"]))
        return {"part_id": part_id, "orders": orders}

    def check_coverage(self, part_id, arrivals):
        part_id = self._part_id(part_id)
        on_hand = self.parts[part_id]["on_hand"]
        clean = []
        for i, a in enumerate(arrivals or [], start=1):
            try:
                qty, day = int(a["qty"]), int(a["arrives_in_days"])
            except (KeyError, TypeError, ValueError):
                raise DataError(f"Arrival {i} needs whole numbers qty and arrives_in_days.")
            if qty < 0 or day < 0:
                raise DataError(f"Arrival {i}: qty and arrives_in_days can't be negative.")
            clean.append({"qty": qty, "arrives_in_days": day})
        clean.sort(key=lambda a: a["arrives_in_days"])

        def supply_by(day):
            return on_hand + sum(a["qty"] for a in clean if a["arrives_in_days"] <= day)

        # The running supply only changes today and on arrival days.
        steps = sorted({0} | {a["arrives_in_days"] for a in clean})

        # Orders go out complete and in ship-day order: an order ships on the first day when
        # all units for it, and for every order before it, are on hand. So a short order holds
        # up the ones after it, even if the later ones could have been filled on their own.
        results, needed_so_far = [], 0
        for o in self.get_orders_for_part(part_id)["orders"]:
            taken_before = needed_so_far
            needed_so_far += o["units_needed"]
            ready = next((d for d in steps if supply_by(d) >= needed_so_far), None)
            row = {k: o[k] for k in ("order_id", "customer", "model", "units_needed",
                                     "ship_day", "late_penalty")}
            if ready is not None and ready <= o["ship_day"]:
                row["covered"] = True
            else:
                # Units this order lacks on its ship day, after earlier orders take theirs.
                available = max(0, min(o["units_needed"], supply_by(o["ship_day"]) - taken_before))
                row.update({
                    "covered": False,
                    "units_short": o["units_needed"] - available,
                    "first_ship_day": ready,  # None: these arrivals never cover it
                    "days_late": None if ready is None else ready - o["ship_day"],
                })
            results.append(row)

        return {
            "part_id": part_id,
            "on_hand": on_hand,
            "arrivals": clean,
            "orders": results,
            "orders_short": [r["order_id"] for r in results if not r["covered"]],
        }


# ---------- MCP server ----------

class Arrival(BaseModel):
    qty: int = Field(description="Number of parts arriving.")
    arrives_in_days: int = Field(description="Arrival day, in days from today (today = 0).")


def build_server(data):
    mcp = MCPServer(
        "brookfield-supply",
        instructions=(
            "Brookfield Bicycle Company's parts, scheduled shipments and customer orders. Days are "
            "counted from today (day 0). Use check_coverage for every coverage question rather "
            "than working shortages out yourself."
        ),
    )

    def run(fn, *args):
        try:
            return fn(*args)
        except DataError as e:
            raise ToolError(str(e)) from None

    @mcp.tool(annotations=READ_ONLY)
    def get_part(part_id: str) -> dict:
        """Get one part: description, stock on hand (available today), supplier, scheduled
        shipments (purchase order, quantity, arrival in days from today), and the bike models
        that use it with how many each bike needs.

        Args:
            part_id: The part number, e.g. "MC-500".
        """
        return run(data.get_part, part_id)

    @mcp.tool(annotations=READ_ONLY)
    def get_orders_for_part(part_id: str) -> dict:
        """List the open customer orders that need a part, in ship-day order: order id,
        customer, model, bikes, units_needed (bikes x parts per bike), ship_day (days from
        today), and late_penalty (true if the order carries a penalty for shipping late).

        Args:
            part_id: The part number, e.g. "TR-29".
        """
        return run(data.get_orders_for_part, part_id)

    @mcp.tool(annotations=READ_ONLY)
    def check_coverage(part_id: str, arrivals: list[Arrival]) -> dict:
        """Check which orders for a part can ship on time if the part's arrivals are `arrivals`.

        `arrivals` REPLACES all of the part's scheduled shipments, so list every shipment you
        expect (a split shipment is two entries; an empty list means nothing more arrives).
        Stock on hand counts from today. Orders are filled complete, in ship-day order, so a
        short order holds up the orders after it.

        Each order comes back with covered: true, or covered: false with units_short (units it
        lacks on its ship day), first_ship_day (the first day it can ship complete; null if
        these arrivals never cover it) and days_late. To compare a supplier's options, call
        this once per option.

        Args:
            part_id: The part number, e.g. "MC-500".
            arrivals: Each arrival's qty and arrives_in_days (days from today).
        """
        return run(data.check_coverage, part_id, [a.model_dump() for a in arrivals])

    return mcp


def main():
    parser = argparse.ArgumentParser(description="MCP server for Brookfield's supply data (stdio).")
    parser.add_argument("--data", default=str(DATA_DIR),
                        help="folder holding the CSV files (default: week-05/brookfield-bikes)")
    args = parser.parse_args()
    # stdout carries the MCP protocol, so all logging goes to stderr.
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(name)s: %(message)s")
    data = SupplyData(args.data)
    log.info("Loaded %d parts, %d orders, %d scheduled shipments from %s",
             len(data.parts), len(data.orders), len(data.inbound), args.data)
    build_server(data).run("stdio")


if __name__ == "__main__":
    main()
