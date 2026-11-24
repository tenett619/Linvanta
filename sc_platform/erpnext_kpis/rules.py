"""Date windows, decimal aggregation and purchase line fulfillment rules."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

ZERO = Decimal(0)
TERMINAL = {"closed", "completed", "cancelled", "stopped"}


@dataclass(frozen=True)
class Filters:
    supplier: str | None = None
    item: str | None = None
    warehouse: str | None = None
    date_from: date | None = None
    date_to: date | None = None

    def includes(self, day):
        return day is not None and (self.date_from is None or day >= self.date_from) and (
            self.date_to is None or day <= self.date_to
        )

    def line(self, row):
        return (self.item is None or row["item_code"] == self.item) and (
            self.warehouse is None or row["warehouse"] == self.warehouse
        )

    def vendor(self, row):
        return self.supplier is None or row["supplier"] == self.supplier

    @property
    def line_filtered(self):
        return self.item is not None or self.warehouse is not None


def sum_complete(values):
    values = list(values)
    return None if None in values else sum(values, ZERO)


def ratio(numerator, denominator):
    if numerator is None or not denominator:
        return None
    return Decimal(numerator) / Decimal(denominator)


def mean(values):
    values = list(values)
    return ratio(sum(values, ZERO), len(values))


def group(rows, key):
    groups = defaultdict(list)
    for row in rows:
        groups[key(row)].append(row)
    return groups


def status(row):
    return (row["status"] or "").casefold()


def line_delivery(line, receipts, as_of):
    """Use signed receipt stock quantities with a daily completion clock."""
    ordered = line["stock_qty"]
    daily = defaultdict(Decimal)
    first = completed = None
    for day, rows in group(receipts, lambda row: row["posting_date"]).items():
        if day is None:
            return {"line": line, "ordered": ordered, "received": None, "first": None, "completed": None}
        if day > as_of:
            continue
        for row in rows:
            if row["stock_qty"] is None:
                return {"line": line, "ordered": ordered, "received": None, "first": None, "completed": None}
            qty = row["stock_qty"]
            daily[day] += qty
            if qty > ZERO and (first is None or day < first):
                first = day
    net = ZERO
    for day, qty in sorted(daily.items()):
        net += qty
        if ordered is not None and ordered > ZERO and net >= ordered:
            completed = completed or day
        else:
            completed = None
    return {"line": line, "ordered": ordered, "received": max(ZERO, net), "first": first, "completed": completed}
