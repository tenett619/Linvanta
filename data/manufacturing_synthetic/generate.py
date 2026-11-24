"""Build the offline synthetic scenario. No service or database access."""

import argparse
from collections import Counter, defaultdict, deque
import csv
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
from math import pi, sin
from pathlib import Path
from random import Random
import shutil
from tempfile import TemporaryDirectory

from validate import validate

ROOT = Path(__file__).resolve().parent
D = Decimal


def days(value):
    return timedelta(days=value)


def rounded(value, digits):
    return D(str(value)).quantize(D(10) ** -digits, rounding=ROUND_HALF_UP)


class Scenario:
    def __init__(self, config):
        self.cfg = config
        self.rng = Random(config["seed"])
        self.prefix = config["dataset_id"]
        self.first = date.fromisoformat(config["start_week"])
        self.end = self.first + days(config["weeks"] * 7 - 1)
        self.policy = config["policy"]
        self.tables = defaultdict(list)
        self.raw_warehouse = self.code("WH-RAW")
        self.fg_warehouse = self.code("WH-FG")
        self.customer = self.code("CUS-01")
        self.items = {}
        self.recipes = {}
        self.base = {}
        self.on_hand = defaultdict(Decimal)
        self.lots = defaultdict(deque)
        self.backlog = defaultdict(deque)
        self.arrivals = defaultdict(list)
        self.jobs = []
        self.purchase_calendar = defaultdict(list)
        self.sales = {}
        self.history = defaultdict(list)
        self.shipped = Counter()

    def code(self, kind, number=None):
        return f"{self.prefix}-{kind}" + (f"-{number:03d}" if number is not None else "")

    def week(self, day):
        return (day - self.first).days // 7

    def add(self, table, **values):
        row = {"classification": self.cfg["classification"], **values}
        self.tables[table].append(row)
        return row

    def masters(self):
        self.add("warehouses", id=self.raw_warehouse, name=self.raw_warehouse, role="raw_material")
        self.add("warehouses", id=self.fg_warehouse, name=self.fg_warehouse, role="finished_goods")
        self.add("customers", id=self.customer, name=f"{self.prefix} Synthetic Wholesale Customer")
        raw_names = [
            "Aluminum billet", "Sheet steel", "Copper bar", "Galvanized coil", "Brass stock", "Polymer resin",
            "Control cable", "Copper winding wire", "Shielded signal wire", "Heat-shrink tubing", "Braided sleeve",
            "Conduit", "Bearing", "Fastener kit", "Control relay", "Fuse module", "Terminal block", "Seal kit",
            "Drive shaft", "Gear set", "Encoder module", "Circuit board", "Cooling fan", "Power connector",
            "Mounting bracket", "Gasket", "Housing cover", "Motor stator", "Torque sensor", "Insulation panel",
        ]
        suppliers = ["Alloy Works", "Cable Systems", "Motion Components", "Drive Electronics", "Assembly Supply"]
        for index, name in enumerate(suppliers, 1):
            self.add("suppliers", id=self.code("SUP", index), name=f"{self.prefix} {name}",
                     quoted_lead_days=[9, 12, 15, 17, 20][index - 1])
        for index, name in enumerate(raw_names, 1):
            sku = self.code("RM", index)
            uom = "Kg" if index <= 6 else "Meter" if index <= 12 else "Nos"
            self.items[sku] = self.add("items", id=sku, name=name, item_type="raw_material", stock_uom=uom,
                warehouse_id=self.raw_warehouse, supplier_id=self.code("SUP", (index - 1) // 6 + 1),
                valuation_rate_usd=rounded(self.rng.uniform(2.5, 48), 2), family="")
        fg_names = ["Precision actuator", "Linear drive", "Valve actuator", "Rotary drive", "Control panel",
                    "Sensor panel", "Motor controller", "Pump assembly", "Servo assembly", "Inspection unit"]
        for index, name in enumerate(fg_names, 1):
            sku = self.code("FG", index)
            family = (index - 1) % 3
            self.base[sku] = self.cfg["family_baselines"][family] + self.rng.randint(-4, 6)
            self.items[sku] = self.add("items", id=sku, name=name, item_type="finished_good", stock_uom="Nos",
                warehouse_id=self.fg_warehouse, supplier_id="", valuation_rate_usd="", family=family)
            bom = self.code("BOM", index)
            self.add("boms", id=bom, sku=sku, output_qty=1, stock_uom="Nos")
            parts = [(index - 1) * 3 + offset for offset in range(1, 4)]
            shared = sorted(set(range(1, 31)) - set(parts))
            parts.extend(self.rng.sample(shared, 2))
            self.recipes[sku] = []
            for line, part in enumerate(sorted(parts), 1):
                material = self.code("RM", part)
                uom = self.items[material]["stock_uom"]
                quantity = D(self.rng.randint(1, 3)) if uom == "Nos" else rounded(self.rng.uniform(.4, 3.2), 3)
                self.recipes[sku].append(self.add("bom_lines", id=f"{bom}-{line:02}", bom_id=bom,
                    sku=material, qty=quantity, stock_uom=uom))
            valuation = sum(row["qty"] * self.items[row["sku"]]["valuation_rate_usd"] for row in self.recipes[sku])
            self.items[sku]["valuation_rate_usd"] = rounded(valuation * D("1.15"), 2)

    def demand(self):
        for week in range(self.cfg["weeks"]):
            placed = self.first + days(week * 7)
            order = self.code("SO", week + 1)
            self.add("sales_orders", id=order, customer_id=self.customer, order_date=placed,
                     requested_date=placed + days(4))
            self.sales[placed] = []
            shock = [self.rng.gauss(0, .08) for _ in range(3)]
            for index, (sku, baseline) in enumerate(self.base.items(), 1):
                family = self.items[sku]["family"]
                trend = (.0012 + .0008 * family) * week * (-.5 if index in (4, 7) else 1)
                annual = (.11 + .047 * family) * sin(2 * pi * (week + 5 * family) / 52)
                event = .23 if placed.month == 11 and family == 1 else -.17 if placed.month == 2 and family == 2 else 0
                item_noise = self.rng.gauss(0, .16) + (self.rng.uniform(.28, .6) if self.rng.random() < .055 else 0)
                qty = max(2, round(baseline * (1 + trend + annual + event + shock[family] + item_noise)))
                self.sales[placed].append(self.add("sales_lines", id=f"{order}-{index:02}", order_id=order,
                    sku=sku, warehouse_id=self.fg_warehouse, qty=qty, stock_uom="Nos",
                    rate_usd=rounded(self.items[sku]["valuation_rate_usd"] * D("1.40"), 2)))

    def expected_usage(self, average):
        result = Counter()
        for sku, average_qty in average.items():
            for component in self.recipes[sku]:
                result[component["sku"]] += component["qty"] * D(str(average_qty))
        return result

    def rounded_stock(self, sku, amount):
        return max(D(1), rounded(amount, 0 if self.items[sku]["stock_uom"] == "Nos" else 3))

    def seed_opening(self):
        usage = self.expected_usage(self.base)
        for sku, item in self.items.items():
            if sku in usage:
                qty = self.rounded_stock(sku, usage[sku] * D(str(self.policy["raw_opening_coverage_weeks"])))
            else:
                qty = self.rounded_stock(sku, self.base[sku] * self.policy["finished_opening_coverage_weeks"])
            opening_id = self.code("OPEN", 1 if sku in usage else 2)
            row = self.add("opening_stock", id=f"{opening_id}-{sku}", opening_id=opening_id,
                           posting_date=self.first, sku=sku, warehouse_id=item["warehouse_id"], qty=qty,
                           stock_uom=item["stock_uom"], valuation_rate_usd=item["valuation_rate_usd"])
            self.move(self.first, "opening", opening_id, row, qty)

    def purchase_schedule(self):
        completed = self.cfg["purchase_orders"] - self.cfg["open_purchase_orders"]
        split = set(self.rng.sample(range(completed), self.cfg["split_purchase_orders"]))
        cutoff = (self.end - self.first).days
        for index in range(self.cfg["purchase_orders"]):
            supplier = index % 5 + 1
            lane = (index // 5) % 2
            if index < completed:
                period = index // 10
                # One order per supplier/lane per cycle, with independently sampled dates.
                offset = round(period * (cutoff - 42) / ((completed - 1) // 10))
                offset = max(0, offset + self.rng.randint(-4, 4))
            else:
                offset = cutoff - self.rng.randint(0, 5)
            when = self.first + days(offset)
            self.purchase_calendar[when].append((index, supplier, lane, index in split, index >= completed))

    def average(self, sku):
        recent = self.history[sku][-self.policy["demand_lookback_weeks"]:]
        return sum(recent) / len(recent) if recent else self.base[sku]

    def disruption(self, key, field, identity, day):
        week = self.week(day)
        return sum(event["extra_days"] for event in self.cfg[key] if event[field] == identity
                   and event["start_week"] <= week < event["start_week"] + event["weeks"])

    def book_purchase(self, day, index, supplier, lane, split, open_at_cutoff):
        purchase = self.code("PO", index + 1)
        quoted = self.tables["suppliers"][supplier - 1]["quoted_lead_days"]
        promised = day + days(quoted + self.rng.randint(-2, 2))
        disruption = self.disruption("procurement_disruptions", "supplier_index", supplier, day)
        actual = day + days(max(3, quoted + self.rng.randint(-4, 7) + disruption))
        if not open_at_cutoff and actual + days(7 if split else 0) > self.end:
            raise ValueError(f"Receipt window infeasible for {purchase}")
        self.add("purchase_orders", id=purchase, supplier_id=self.code("SUP", supplier), order_date=day,
                 promised_date=promised, currency=self.cfg["currency"], simulated_disruption_days=disruption)
        forecasts = self.expected_usage({sku: self.average(sku) for sku in self.base})
        lines = []
        for line in range(1, 4):
            sku = self.code("RM", (supplier - 1) * 6 + lane * 3 + line)
            qty = self.rounded_stock(sku, forecasts[sku] * D(str(
                self.policy["purchase_cycle_coverage_weeks"] * self.rng.uniform(.83, 1.19))))
            item = self.items[sku]
            lines.append(self.add("purchase_lines", id=f"{purchase}-{line:02}", order_id=purchase, sku=sku,
                qty=qty, stock_uom=item["stock_uom"], warehouse_id=self.raw_warehouse, promised_date=promised,
                rate_usd=rounded(item["valuation_rate_usd"] * D(str(self.rng.uniform(.91, 1.13))), 2)))
        if not open_at_cutoff:
            if split:
                fractions = [min(line["qty"] - self.step(line["sku"]), self.rounded_stock(
                    line["sku"], line["qty"] * D(str(self.rng.uniform(.34, .68))))) for line in lines]
                self.arrivals[actual].append((purchase, 1, lines, fractions))
                self.arrivals[actual + days(self.rng.randint(3, 7))].append(
                    (purchase, 2, lines, [row["qty"] - part for row, part in zip(lines, fractions)]))
            else:
                self.arrivals[actual].append((purchase, 1, lines, [row["qty"] for row in lines]))

    def step(self, sku):
        return D(1) if self.items[sku]["stock_uom"] == "Nos" else D(".001")

    def receive(self, day, order, part, lines, quantities):
        identifier = order.replace("-PO-", "-PR-") + f"-{part}"
        self.add("purchase_receipts", id=identifier, purchase_order_id=order, posting_date=day, sequence=part)
        for index, (line, qty) in enumerate(zip(lines, quantities), 1):
            row = self.add("receipt_lines", id=f"{identifier}-{index:02}", receipt_id=identifier,
                           purchase_line_id=line["id"], sku=line["sku"], warehouse_id=line["warehouse_id"],
                           qty=qty, stock_uom=line["stock_uom"])
            self.move(day, "purchase_receipt", identifier, row, qty)

    def move(self, day, kind, source, row, quantity):
        sku = row["sku"]
        warehouse = row["warehouse_id"]
        key = sku, warehouse
        identifier = self.code("MV", len(self.tables["inventory_movements"]) + 1)
        self.on_hand[key] += quantity
        if self.on_hand[key] < 0:
            raise ValueError(f"Negative inventory for {sku} on {day}")
        self.add("inventory_movements", id=identifier, posting_date=day, event_type=kind, source_id=source,
                 source_line_id=row["id"], sku=sku, warehouse_id=warehouse, qty_delta=quantity,
                 stock_after=self.on_hand[key], stock_uom=row["stock_uom"])
        if quantity > 0:
            self.lots[key].append((identifier, quantity))
            return
        remaining = -quantity
        while remaining:
            incoming, available = self.lots[key].popleft()
            used = min(available, remaining)
            if available > used:
                self.lots[key].appendleft((incoming, available - used))
            self.add("stock_allocations", id=self.code("ALLOC", len(self.tables["stock_allocations"]) + 1),
                     source_movement_id=incoming, outgoing_movement_id=identifier, qty=used, stock_uom=row["stock_uom"])
            remaining -= used

    def book_sales_and_plan(self, day):
        week = self.week(day)
        for index, line in enumerate(self.sales[day]):
            sku, qty = line["sku"], line["qty"]
            self.backlog[sku].append((line, qty))
            prior_average = self.average(sku)
            if week % 2 == index % 2:
                outstanding = sum(amount for _, amount in self.backlog[sku])
                scheduled = sum(job["planned_qty"] for job, _ in self.jobs if job["sku"] == sku)
                stock = self.on_hand[sku, self.fg_warehouse]
                target = round(prior_average * self.policy["production_target_coverage_weeks"])
                planned = max(2, min(round(prior_average * 4.3), target + outstanding - int(stock) - scheduled))
                due = day + days(2 + self.rng.randint(0, 2))
                disruption = self.disruption("production_disruptions", "family_index", self.items[sku]["family"], day)
                ready = due + days(self.rng.choices([0, 1, 2, 4], weights=[79, 13, 6, 2])[0] + disruption)
                job = self.add("work_orders", id=self.code("WO", len(self.tables["work_orders"]) + 1),
                               sku=sku, bom_id=self.recipes[sku][0]["bom_id"], planning_sales_line_id=line["id"],
                               start_date=day, planned_finish=due, planned_qty=planned, completion_date="",
                               simulated_disruption_days=disruption,
                               completed_qty=0, status="open", planned_stock_uom="Nos",
                               source_warehouse_id=self.raw_warehouse, target_warehouse_id=self.fg_warehouse,
                               prior_mean_demand=rounded(prior_average, 3), backlog_at_plan=outstanding,
                               on_hand_at_plan=stock, open_work_qty_at_plan=scheduled)
                self.jobs.append((job, ready))
                for component in self.recipes[sku]:
                    self.add("work_order_materials", id=f"{job['id']}-{component['id']}", work_order_id=job["id"],
                             bom_line_id=component["id"], sku=component["sku"],
                             qty=component["qty"] * D(planned), stock_uom=component["stock_uom"])
            self.history[sku].append(qty)

    def manufacture(self, day):
        still_open = []
        for job, ready in self.jobs:
            sku, qty = job["sku"], D(job["planned_qty"])
            recipe = self.recipes[sku]
            if day < ready or any(self.on_hand[part["sku"], self.raw_warehouse] < part["qty"] * qty for part in recipe):
                still_open.append((job, ready))
                continue
            job.update(completion_date=day, completed_qty=qty, status="completed")
            entry = job["id"].replace("-WO-", "-MFG-")
            self.add("manufacturing_entries", id=entry, work_order_id=job["id"], posting_date=day,
                     purpose="Manufacture", output_qty=qty)
            for index, part in enumerate(recipe, 1):
                row = self.add("manufacturing_lines", id=f"{entry}-{index:02}", entry_id=entry,
                               bom_line_id=part["id"], role="consume", sku=part["sku"],
                               warehouse_id=self.raw_warehouse, qty=part["qty"] * qty, stock_uom=part["stock_uom"])
                self.move(day, "manufacturing_consumption", entry, row, -row["qty"])
            row = self.add("manufacturing_lines", id=f"{entry}-FG", entry_id=entry, bom_line_id="", role="produce",
                           sku=sku, warehouse_id=self.fg_warehouse, qty=qty, stock_uom="Nos")
            self.move(day, "manufacturing_output", entry, row, qty)
        self.jobs = still_open

    def deliver(self, day):
        identifier = self.code("DN", self.week(day) + 1)
        sequence = 0
        for sku in self.base:
            backlog = self.backlog[sku]
            while backlog and self.on_hand[sku, self.fg_warehouse] > 0:
                sale, demand = backlog.popleft()
                qty = min(self.on_hand[sku, self.fg_warehouse], demand)
                if qty < demand:
                    backlog.appendleft((sale, demand - qty))
                sequence += 1
                row = self.add("delivery_lines", id=f"{identifier}-{sequence:02}", delivery_id=identifier,
                    sales_line_id=sale["id"], sales_order_id=sale["order_id"], sku=sku,
                    warehouse_id=self.fg_warehouse, qty=qty, stock_uom="Nos")
                self.move(day, "delivery", identifier, row, -qty)
                self.shipped[sale["id"]] += qty
        if sequence:
            self.add("delivery_notes", id=identifier, customer_id=self.customer, posting_date=day)

    def simulate(self):
        self.seed_opening()
        self.purchase_schedule()
        for offset in range((self.end - self.first).days + 1):
            day = self.first + days(offset)
            for args in self.purchase_calendar[day]:
                self.book_purchase(day, *args)
            if day in self.sales:
                self.book_sales_and_plan(day)
            for args in self.arrivals[day]:
                self.receive(day, *args)
            self.manufacture(day)
            if day.weekday() == 4:
                self.deliver(day)

    def analytical_tables(self):
        po_headers = {r["id"]: r for r in self.tables["purchase_orders"]}
        po_lines = {r["id"]: r for r in self.tables["purchase_lines"]}
        receipt_dates = {r["id"]: r["posting_date"] for r in self.tables["purchase_receipts"]}
        received = defaultdict(list)
        for row in self.tables["receipt_lines"]:
            received[row["purchase_line_id"]].append((receipt_dates[row["receipt_id"]], row["qty"]))
        for identifier, line in po_lines.items():
            order = po_headers[line["order_id"]]
            arrivals = sorted(received[identifier])
            total = sum(qty for _, qty in arrivals)
            first = arrivals[0][0] if arrivals else None
            final = arrivals[-1][0] if arrivals and total == line["qty"] else None
            self.add("supplier_lead_times", id=identifier, purchase_order_id=order["id"], supplier_id=order["supplier_id"],
                     sku=line["sku"], order_date=order["order_date"], promised_date=line["promised_date"],
                     first_receipt=first or "", final_receipt=final or "",
                     planned_days=(line["promised_date"] - order["order_date"]).days,
                     first_days=(first - order["order_date"]).days if first else "",
                     final_days=(final - order["order_date"]).days if final else "",
                     ordered_qty=line["qty"], received_qty=total, outstanding_qty=line["qty"] - total,
                     stock_uom=line["stock_uom"], right_censored="yes" if final is None else "no")
        delivered, consumed, produced, ordered_in_week = Counter(), Counter(), Counter(), Counter()
        ship_dates = {row["id"]: row["posting_date"] for row in self.tables["delivery_notes"]}
        so_dates = {row["id"]: row["order_date"] for row in self.tables["sales_orders"]}
        sales = {row["id"]: row for row in self.tables["sales_lines"]}
        for row in self.tables["delivery_lines"]:
            week = self.week(ship_dates[row["delivery_id"]])
            delivered[week, row["sku"]] += row["qty"]
            if week == self.week(so_dates[row["sales_order_id"]]):
                ordered_in_week[row["sales_line_id"]] += row["qty"]
        for row in self.tables["inventory_movements"]:
            key = self.week(row["posting_date"]), row["sku"]
            if row["event_type"] == "manufacturing_consumption":
                consumed[key] -= row["qty_delta"]
            if row["event_type"] == "manufacturing_output":
                produced[key] += row["qty_delta"]
        for week in range(self.cfg["weeks"]):
            start = self.first + days(week * 7)
            for line in self.sales[start]:
                sku = line["sku"]
                key = week, sku
                self.add("weekly_demand", id=f"{line['id']}-DEMAND", week_start=start, sku=sku, stock_uom="Nos",
                         sales_line_id=line["id"], ordered_qty=line["qty"])
                self.add("weekly_fulfillment", id=f"{line['id']}-FULFIL", week_start=start, sku=sku, stock_uom="Nos",
                         sales_line_id=line["id"], delivered_qty=delivered[key],
                         same_week_fulfilled_qty=ordered_in_week[line["id"]],
                         same_week_unmet_qty=line["qty"] - ordered_in_week[line["id"]],
                         produced_qty=produced[key])
            for sku in self.items:
                if sku not in self.base:
                    self.add("weekly_consumption", id=f"{sku}-W{week+1:03}", week_start=start, sku=sku,
                             stock_uom=self.items[sku]["stock_uom"], consumed_qty=consumed[week, sku])
        for identifier, row in sales.items():
            self.add("sales_reconciliation", id=identifier, sku=row["sku"], stock_uom=row["stock_uom"],
                     ordered_qty=row["qty"], fulfilled_qty=self.shipped[identifier],
                     outstanding_qty=row["qty"] - self.shipped[identifier])
        for (sku, warehouse), balance in sorted(self.on_hand.items()):
            self.add("ending_inventory", id=f"{sku}-END", as_of=self.end, sku=sku, warehouse_id=warehouse,
                     stock_uom=self.items[sku]["stock_uom"], qty=balance)

    def build(self):
        self.masters()
        self.demand()
        self.simulate()
        self.analytical_tables()
        return self.tables


def write_csvs(directory, tables):
    for name, rows in sorted(tables.items()):
        if not rows:
            raise ValueError(f"Generated empty table {name}")
        with (directory / f"{name}.csv").open("x", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="A new directory")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output directory already exists. Choose a new directory.")
    config_bytes = (ROOT / "config.json").read_bytes()
    config = json.loads(config_bytes)
    scenario = Scenario(config)
    tables = scenario.build()
    with TemporaryDirectory(prefix="linvanta-mfg-") as tmp:
        staged = Path(tmp)
        write_csvs(staged, tables)
        (staged / "config.json").write_bytes(config_bytes)
        report = validate(staged)
        (staged / "quality_report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        manifest = {
            "dataset_id": scenario.prefix, "classification": config["classification"], "seed": config["seed"],
            "company": config["company"], "currency": config["currency"], "start": str(scenario.first), "end": str(scenario.end),
            "erpnext_import_status": "NOT_IMPORTED", "generator_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
            "validator_sha256": sha256((ROOT / "validate.py").read_bytes()).hexdigest(),
            "files": {path.name: {"sha256": sha256(path.read_bytes()).hexdigest(),
                                  **({"rows": len(tables[path.stem])} if path.suffix == ".csv" else {})}
                      for path in sorted(staged.iterdir())},
        }
        (staged / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        shutil.copytree(staged, args.output)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
