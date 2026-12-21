"""GDL Asset Depreciation Ledger: the standard ledger with the asset's location, custodian, useful life, end of life,
the value added during the period and the depreciation booked for a termination, in the column order GDL asked for,
and a total row.

Rows come from utils/depreciation_ledger.py (one row per depreciation entry of an asset and finance book).

Assumptions to confirm with GDL:
  Useful Life            years: number of depreciations x months between them / 12, from the asset's schedule.
  End of Life Date       the last schedule date of that schedule.
  Additional Value       capitalized Asset Repairs completed in the period plus increases from Asset Value
                         Adjustments dated in the period. Shown once per asset and finance book.
  Depreciation for Termination  the depreciation entry posted on the Asset's Disposal Date (sale or scrap).
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from gdl_custom_app.utils.depreciation_ledger import get_rows

AMOUNT_COLUMNS = ("additional_value", "depreciation_amount", "termination_depreciation")


def execute(filters=None):
	filters = frappe._dict(filters or {})
	rows = get_rows(filters)
	if filters.cost_center:
		rows = [r for r in rows if r.cost_center == filters.cost_center]
	assets = sorted({r.asset for r in rows})
	asset_info = get_asset_info(assets)
	schedules = get_schedules(assets)
	additions = get_additional_values(assets, filters)
	data, seen = [], set()
	for r in rows:
		info = asset_info.get(r.asset, {})
		schedule = schedules.get((r.asset, r.finance_book or "")) or schedules.get((r.asset, None)) or {}
		key = (r.asset, r.finance_book or "")
		first = key not in seen
		seen.add(key)
		on_termination = bool(info.get("disposal_date")) and getdate(r.depreciation_date) == getdate(info.disposal_date)
		data.append(
			{
				"asset": r.asset,
				"asset_name": r.asset_name,
				"asset_category": r.asset_category,
				"location": info.get("location"),
				"custodian_name": info.get("custodian_name"),
				"purchase_date": r.purchase_date,
				"depreciation_date": r.depreciation_date,
				"useful_life": schedule.get("useful_life"),
				"end_of_life_date": schedule.get("end_of_life_date"),
				"status": r.status,
				"finance_book": r.finance_book,
				"net_purchase_amount": r.net_purchase_amount,
				"additional_value": additions.get(r.asset, 0) if first else 0,
				"depreciation_amount": r.depreciation_amount,
				"accumulated_depreciation_amount": r.accumulated_depreciation_amount,
				"termination_depreciation": r.depreciation_amount if on_termination else 0,
				"value_after_depreciation": r.value_after_depreciation,
				"depreciation_entry": r.depreciation_entry,
			}
		)
	if data:
		data.append(total_row(data))
	return get_columns(), data


def total_row(data):
	"""Depreciation and additions add up over all rows. Purchase Amount, Accumulated Depreciation and Value After
	Depreciation repeat on every row of an asset, so they are taken once per asset and finance book: the purchase
	amount, and the closing figures (the last row)."""
	last = {}
	for d in data:
		last[(d["asset"], d["finance_book"] or "")] = d
	total = {"asset": _("Total"), "bold": 1}
	for field in AMOUNT_COLUMNS:
		total[field] = sum(flt(d.get(field)) for d in data)
	for field in ("net_purchase_amount", "accumulated_depreciation_amount", "value_after_depreciation"):
		total[field] = sum(flt(d.get(field)) for d in last.values())
	return total


def get_asset_info(assets):
	if not assets:
		return {}
	info = {}
	for a in frappe.get_all("Asset", filters={"name": ["in", assets]}, fields=["name", "location", "custodian", "disposal_date"]):
		a["custodian_name"] = frappe.db.get_value("Employee", a.custodian, "employee_name") if a.custodian else None
		info[a.name] = a
	return info


def get_schedules(assets):
	"""Useful life and end of life per (asset, finance book) from the asset's depreciation schedule."""
	if not assets:
		return {}
	out = {}
	for s in frappe.get_all(
		"Asset Depreciation Schedule",
		filters={"asset": ["in", assets], "docstatus": ["<", 2]},
		fields=["name", "asset", "finance_book", "total_number_of_depreciations", "frequency_of_depreciation"],
		order_by="creation",
	):
		last = frappe.db.get_value(
			"Depreciation Schedule",
			{"parent": s.name, "parenttype": "Asset Depreciation Schedule"},
			"schedule_date",
			order_by="schedule_date desc",
		)
		months = flt(s.total_number_of_depreciations) * flt(s.frequency_of_depreciation)
		out[(s.asset, s.finance_book or "")] = {"useful_life": flt(months / 12, 2), "end_of_life_date": last}
		out.setdefault((s.asset, None), out[(s.asset, s.finance_book or "")])
	return out


def get_additional_values(assets, filters):
	"""Value added to each asset in the period: capitalized repairs and increases from value adjustments."""
	if not assets:
		return {}
	out = {}
	repairs = frappe.get_all(
		"Asset Repair",
		filters={
			"asset": ["in", assets],
			"docstatus": 1,
			"capitalize_repair_cost": 1,
			"completion_date": ["between", [filters.from_date, filters.to_date]],
		},
		fields=["asset", "total_repair_cost"],
	)
	for r in repairs:
		out[r.asset] = out.get(r.asset, 0) + flt(r.total_repair_cost)
	adjustments = frappe.get_all(
		"Asset Value Adjustment",
		filters={"asset": ["in", assets], "docstatus": 1, "date": ["between", [filters.from_date, filters.to_date]]},
		fields=["asset", "difference_amount"],
	)
	for a in adjustments:
		if flt(a.difference_amount) > 0:  # a decrease is not value added
			out[a.asset] = out.get(a.asset, 0) + flt(a.difference_amount)
	return out


def get_columns():
	def col(label, fieldname, fieldtype="Data", width=120, **extra):
		return {"label": _(label), "fieldname": fieldname, "fieldtype": fieldtype, "width": width, **extra}

	return [
		col("Asset", "asset", "Link", 130, options="Asset"),
		col("Asset Name", "asset_name", width=150),
		col("Asset Category", "asset_category", "Link", 140, options="Asset Category"),
		col("Location", "location", "Link", 130, options="Location"),
		col("Assigned to (Custodian)", "custodian_name", width=150),
		col("Purchase Date", "purchase_date", "Date"),
		col("Depreciation Date", "depreciation_date", "Date"),
		col("Useful Life (Years)", "useful_life", "Float", 110, precision=2),
		col("End of Life Date", "end_of_life_date", "Date"),
		col("Status", "status", width=100),
		col("Finance Book", "finance_book", "Link", 110, options="Finance Book"),
		col("Purchase Amount", "net_purchase_amount", "Currency", 130),
		col("Additional Value During the Year", "additional_value", "Currency", 150),
		col("Depreciation Amount", "depreciation_amount", "Currency", 130),
		col("Accumulated Depreciation Amount", "accumulated_depreciation_amount", "Currency", 170),
		col("Depreciation for Termination", "termination_depreciation", "Currency", 150),
		col("Value After Depreciation", "value_after_depreciation", "Currency", 150),
		col("Depreciation Entry", "depreciation_entry", "Link", 140, options="Journal Entry"),
	]
