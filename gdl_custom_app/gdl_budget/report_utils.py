"""Shared data layer for the GDL Budget script reports and dashboard cards.

CAPEX / Inventory figures come from submitted Budget Allocations and the Budget Utilization ledger; Opex figures
come from the standard ERPNext Budget (budget amount vs GL Entry actuals and open Purchase Orders)."""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from gdl_custom_app.gdl_budget import engine

TYPES = ("CAPEX", "Inventory", "Opex")

COMMON_FILTERS = [
	{"fieldname": "company", "label": "Company", "fieldtype": "Link", "options": "Company", "reqd": 1, "default": "__default_company"},
	{"fieldname": "fiscal_year", "label": "Fiscal Year", "fieldtype": "Link", "options": "Fiscal Year", "reqd": 1, "default": "__default_fiscal_year"},
	{"fieldname": "budget_type", "label": "Type", "fieldtype": "Select", "options": "\nCAPEX\nOpex\nInventory"},
	{"fieldname": "cost_center", "label": "Cost Center", "fieldtype": "Link", "options": "Cost Center"},
	{"fieldname": "gl_account", "label": "GL Account", "fieldtype": "Link", "options": "Account"},
]

NUMBER_COLS = [
	("approved", "Approved Budget"),
	("actual", "Actual"),
	("commitment", "Commitment"),
	("available", "Available"),
]


def num_col(fieldname, label, width=130):
	return {"fieldname": fieldname, "label": _(label), "fieldtype": "Currency", "width": width}


def util_col():
	return {"fieldname": "utilization", "label": _("Utilization %"), "fieldtype": "Percent", "width": 110}


def _wanted(filters, key):
	return not filters.get("budget_type") or filters.get("budget_type") == key


def _fy_dates(fiscal_year):
	return frappe.db.get_value("Fiscal Year", fiscal_year, ["year_start_date", "year_end_date"])


def _match(row, filters):
	if filters.get("cost_center") and row["cost_center"] != filters["cost_center"]:
		return False
	if filters.get("gl_account") and row["gl_account"] != filters["gl_account"]:
		return False
	return True


def _finish(row):
	row["available"] = flt(row["approved"]) - flt(row["actual"]) - flt(row["commitment"])
	used = flt(row["actual"]) + flt(row["commitment"])
	row["utilization"] = (used / row["approved"] * 100) if row["approved"] else (100.0 if used else 0.0)
	return row


def get_budget_rows(filters):
	"""One row per type x cost center x GL with approved / actual / commitment / available / utilization."""
	company, fiscal_year = filters.get("company"), filters.get("fiscal_year")
	rows = []

	items = frappe.db.sql(
		"""select i.cost_center, i.gl_account, i.budget_amount, i.adjustment_amount, a.budget_category, c.category_type
		from `tabBudget Allocation Item` i
		join `tabBudget Allocation` a on a.name = i.parent
		join `tabBudget Category` c on c.name = a.budget_category
		where a.docstatus = 1 and a.company = %s and a.fiscal_year = %s
		order by i.cost_center, i.gl_account""",
		(company, fiscal_year),
		as_dict=True,
	)
	for it in items:
		if not _wanted(filters, it.category_type):
			continue
		row = {"budget_type": it.category_type, "cost_center": it.cost_center, "gl_account": it.gl_account}
		if not _match(row, filters):
			continue
		pos = engine.get_position(company, fiscal_year, it.cost_center, it.gl_account)
		row.update(
			approved=flt(it.budget_amount) + flt(it.adjustment_amount),
			actual=pos.actual,
			commitment=pos.commitment,
		)
		rows.append(_finish(row))

	if _wanted(filters, "Opex"):
		rows.extend(_opex_rows(filters))
	return rows


def _opex_rows(filters):
	company, fiscal_year = filters.get("company"), filters.get("fiscal_year")
	start, end = _fy_dates(fiscal_year)
	budgets = frappe.db.sql(
		"""select cost_center, account, sum(budget_amount) as amount
		from `tabBudget`
		where docstatus = 1 and company = %s and budget_against = 'Cost Center'
			and budget_start_date <= %s and budget_end_date >= %s
		group by cost_center, account""",
		(company, end, start),
		as_dict=True,
	)
	out = []
	for b in budgets:
		row = {"budget_type": "Opex", "cost_center": b.cost_center, "gl_account": b.account}
		if not b.cost_center or not _match(row, filters):
			continue
		actual = frappe.db.sql(
			"""select sum(debit) - sum(credit) from `tabGL Entry`
			where company = %s and account = %s and cost_center = %s and is_cancelled = 0
				and posting_date between %s and %s""",
			(company, b.account, b.cost_center, start, end),
		)[0][0]
		commitment = frappe.db.sql(
			"""select sum(poi.base_net_amount * greatest(0, 1 - greatest(
					ifnull(poi.received_qty / nullif(poi.qty, 0), 0), ifnull(poi.billed_amt / nullif(poi.amount, 0), 0))))
			from `tabPurchase Order Item` poi join `tabPurchase Order` po on po.name = poi.parent
			where po.docstatus = 1 and po.status != 'Closed' and po.company = %s
				and poi.expense_account = %s and poi.cost_center = %s and po.transaction_date between %s and %s""",
			(company, b.account, b.cost_center, start, end),
		)[0][0]
		row.update(approved=flt(b.amount), actual=flt(actual), commitment=flt(commitment))
		out.append(_finish(row))
	return out


def group_rows(rows, by):
	"""Sum rows by one or more of budget_type / cost_center / gl_account."""
	grouped = {}
	for r in rows:
		key = tuple(r[k] for k in by)
		g = grouped.setdefault(key, {**{k: r[k] for k in by}, "approved": 0.0, "actual": 0.0, "commitment": 0.0})
		for f in ("approved", "actual", "commitment"):
			g[f] += flt(r[f])
	return [_finish(g) for g in grouped.values()]


def detail_columns(show=("budget_type", "cost_center", "gl_account")):
	cols = []
	if "budget_type" in show:
		cols.append({"fieldname": "budget_type", "label": _("Type"), "fieldtype": "Data", "width": 90})
	if "cost_center" in show:
		cols.append({"fieldname": "cost_center", "label": _("Cost Center"), "fieldtype": "Link", "options": "Cost Center", "width": 200})
	if "gl_account" in show:
		cols.append({"fieldname": "gl_account", "label": _("GL Account"), "fieldtype": "Link", "options": "Account", "width": 240})
	cols += [num_col(f, l) for f, l in NUMBER_COLS] + [util_col()]
	return cols


# ---- report implementations ---------------------------------------------------------------------------------


def _apply_utilization_filter(rows, filters):
	minimum = flt(filters.get("min_utilization"))
	return [r for r in rows if r["utilization"] >= minimum] if minimum else rows


def budget_vs_actual(filters, show=("budget_type", "cost_center", "gl_account"), by=None, force_type=None):
	filters = frappe._dict(filters)
	if force_type:
		filters["budget_type"] = force_type
	rows = get_budget_rows(filters)
	if by:
		rows = group_rows(rows, by)
	rows = _apply_utilization_filter(rows, filters)
	return detail_columns(show), rows


def chart_for(rows, label_field, limit=10):
	top = sorted(rows, key=lambda r: r["utilization"], reverse=True)[:limit]
	return {
		"data": {
			"labels": [r[label_field] for r in top],
			"datasets": [{"name": _("Utilization %"), "values": [flt(r["utilization"], 1) for r in top]}],
		},
		"type": "bar",
	}


def monthly_utilization(filters):
	"""Month-wise budget (CAPEX / Inventory distribution) against actual and commitment."""
	filters = frappe._dict(filters)
	company, fiscal_year = filters.company, filters.fiscal_year
	cond, args = "", [company, fiscal_year]
	for field, col in (("cost_center", "cost_center"), ("gl_account", "gl_account")):
		if filters.get(field):
			cond += f" and {col} = %s"
			args.append(filters[field])
	type_cond = ""
	if filters.get("budget_type"):
		type_cond = " and c.category_type = %s"

	budget = frappe.db.sql(
		f"""select d.month_start, sum(d.amount * (i.budget_amount + i.adjustment_amount) / nullif(i.budget_amount, 0)) as budget
		from `tabBudget Monthly Distribution` d
		join `tabBudget Allocation` a on a.name = d.parent
		join `tabBudget Allocation Item` i on i.parent = d.parent and i.cost_center = d.cost_center and i.gl_account = d.gl_account
		join `tabBudget Category` c on c.name = a.budget_category
		where a.docstatus = 1 and a.company = %s and a.fiscal_year = %s
			{cond.replace("cost_center", "d.cost_center").replace("gl_account", "d.gl_account")} {type_cond}
		group by d.month_start""",
		args + ([filters.budget_type] if filters.get("budget_type") else []),
		as_dict=True,
	)
	used = frappe.db.sql(
		f"""select u.month_start, u.entry_type, sum(u.amount) as amount
		from `tabBudget Utilization` u {engine._ACTIVE_JOIN}
		join `tabBudget Category` c on c.name = u.budget_category
		where u.company = %s and u.fiscal_year = %s {cond.replace("cost_center", "u.cost_center").replace("gl_account", "u.gl_account")}
			{type_cond} {engine._ACTIVE_COND}
		group by u.month_start, u.entry_type""",
		args + ([filters.budget_type] if filters.get("budget_type") else []),
		as_dict=True,
	)
	months = {}
	for b in budget:
		months.setdefault(b.month_start, {"budget": 0.0, "actual": 0.0, "commitment": 0.0})["budget"] = flt(b.budget)
	for u in used:
		m = months.setdefault(u.month_start, {"budget": 0.0, "actual": 0.0, "commitment": 0.0})
		m["actual" if u.entry_type == "Actual" else "commitment"] += flt(u.amount)

	data, cum_budget, cum_used = [], 0.0, 0.0
	for month in sorted(months):
		m = months[month]
		cum_budget += m["budget"]
		cum_used += m["actual"] + m["commitment"]
		data.append(
			{
				"month": month,
				"budget": m["budget"],
				"actual": m["actual"],
				"commitment": m["commitment"],
				"available": m["budget"] - m["actual"] - m["commitment"],
				"cumulative_budget": cum_budget,
				"cumulative_available": cum_budget - cum_used,
				"utilization": ((m["actual"] + m["commitment"]) / m["budget"] * 100) if m["budget"] else 0.0,
			}
		)
	columns = [
		{"fieldname": "month", "label": _("Month"), "fieldtype": "Date", "width": 110},
		num_col("budget", "Monthly Budget"),
		num_col("actual", "Actual"),
		num_col("commitment", "Commitment"),
		num_col("available", "Available (Month)"),
		num_col("cumulative_budget", "Cumulative Budget"),
		num_col("cumulative_available", "Cumulative Available"),
		util_col(),
	]
	return columns, data


def commitment_report(filters):
	filters = frappe._dict(filters)
	cond, args = "", [filters.company, filters.fiscal_year]
	for field in ("cost_center", "gl_account"):
		if filters.get(field):
			cond += f" and u.{field} = %s"
			args.append(filters[field])
	if filters.get("budget_type"):
		cond += " and c.category_type = %s"
		args.append(filters.budget_type)
	data = frappe.db.sql(
		f"""select u.reference_name as purchase_order, po.supplier, po.transaction_date, u.cost_center, u.gl_account,
			c.category_type as budget_type, po.status, u.amount as commitment
		from `tabBudget Utilization` u {engine._ACTIVE_JOIN}
		join `tabBudget Category` c on c.name = u.budget_category
		where u.entry_type = 'Commitment' and u.company = %s and u.fiscal_year = %s {cond} {engine._ACTIVE_COND}
		order by po.transaction_date, u.reference_name""",
		args,
		as_dict=True,
	)
	columns = [
		{"fieldname": "purchase_order", "label": _("Purchase Order"), "fieldtype": "Link", "options": "Purchase Order", "width": 160},
		{"fieldname": "supplier", "label": _("Supplier"), "fieldtype": "Link", "options": "Supplier", "width": 160},
		{"fieldname": "transaction_date", "label": _("Date"), "fieldtype": "Date", "width": 100},
		{"fieldname": "budget_type", "label": _("Type"), "fieldtype": "Data", "width": 90},
		{"fieldname": "cost_center", "label": _("Cost Center"), "fieldtype": "Link", "options": "Cost Center", "width": 200},
		{"fieldname": "gl_account", "label": _("GL Account"), "fieldtype": "Link", "options": "Account", "width": 220},
		{"fieldname": "status", "label": _("PO Status"), "fieldtype": "Data", "width": 120},
		num_col("commitment", "Outstanding Commitment"),
	]
	return columns, data


def exceeded_report(filters):
	"""Allocations at or beyond a utilization threshold (default 100 % = exceeded; use 80 for near limit)."""
	filters = frappe._dict(filters)
	threshold = flt(filters.get("min_utilization") or 100)
	filters["min_utilization"] = 0
	rows = get_budget_rows(filters)
	rows = [r for r in rows if r["utilization"] >= threshold - 1e-9 and (r["actual"] or r["commitment"])]
	for r in rows:
		r["status"] = _("Exceeded") if r["utilization"] > 100 or r["available"] < 0 else (
			_("At Limit") if r["utilization"] >= 100 else _("Near Limit")
		)
	columns = detail_columns()
	columns.append({"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 100})
	return columns, rows


def revision_history(filters):
	filters = frappe._dict(filters)
	cond, args = "", [filters.company, filters.fiscal_year]
	for field in ("cost_center", "gl_account"):
		if filters.get(field):
			cond += f" and {field} = %s"
			args.append(filters[field])
	if filters.get("budget_type"):
		cond += " and budget_category in (select name from `tabBudget Category` where category_type = %s)"
		args.append(filters.budget_type)
	data = frappe.db.sql(
		f"""select name as revision, original_budget, budget_category, cost_center, gl_account, current_budget,
			additional_budget, revised_budget, justification, requested_by, approved_by, approval_date, docstatus
		from `tabBudget Revision`
		where docstatus in (1, 2) and company = %s and fiscal_year = %s {cond}
		order by approval_date desc, name desc""",
		args,
		as_dict=True,
	)
	for d in data:
		d["status"] = _("Approved") if d.docstatus == 1 else _("Cancelled")
	columns = [
		{"fieldname": "revision", "label": _("Revision"), "fieldtype": "Link", "options": "Budget Revision", "width": 140},
		{"fieldname": "original_budget", "label": _("Original Budget ID"), "fieldtype": "Link", "options": "Budget Allocation", "width": 150},
		{"fieldname": "budget_category", "label": _("Category"), "fieldtype": "Link", "options": "Budget Category", "width": 90},
		{"fieldname": "cost_center", "label": _("Cost Center"), "fieldtype": "Link", "options": "Cost Center", "width": 180},
		{"fieldname": "gl_account", "label": _("GL Account"), "fieldtype": "Link", "options": "Account", "width": 200},
		num_col("current_budget", "Original Budget"),
		num_col("additional_budget", "Additional Budget"),
		num_col("revised_budget", "Revised Budget"),
		{"fieldname": "justification", "label": _("Justification"), "fieldtype": "Data", "width": 220},
		{"fieldname": "requested_by", "label": _("Requested By"), "fieldtype": "Link", "options": "User", "width": 150},
		{"fieldname": "approved_by", "label": _("Approved By"), "fieldtype": "Link", "options": "User", "width": 150},
		{"fieldname": "approval_date", "label": _("Approval Date"), "fieldtype": "Date", "width": 110},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 90},
	]
	return columns, data


def transfer_report(filters):
	filters = frappe._dict(filters)
	cond, args = "", [filters.company, filters.fiscal_year]
	if filters.get("cost_center"):
		cond += " and (source_cost_center = %s or destination_cost_center = %s)"
		args += [filters.cost_center, filters.cost_center]
	if filters.get("gl_account"):
		cond += " and gl_account = %s"
		args.append(filters.gl_account)
	if filters.get("budget_type"):
		cond += " and budget_category in (select name from `tabBudget Category` where category_type = %s)"
		args.append(filters.budget_type)
	data = frappe.db.sql(
		f"""select name as transfer, budget_category, gl_account, source_cost_center, destination_cost_center, amount,
			reason, requested_by, approved_by, approval_date, docstatus
		from `tabBudget Transfer`
		where docstatus in (1, 2) and company = %s and fiscal_year = %s {cond}
		order by approval_date desc, name desc""",
		args,
		as_dict=True,
	)
	for d in data:
		d["status"] = _("Approved") if d.docstatus == 1 else _("Cancelled")
	columns = [
		{"fieldname": "transfer", "label": _("Transfer"), "fieldtype": "Link", "options": "Budget Transfer", "width": 140},
		{"fieldname": "budget_category", "label": _("Category"), "fieldtype": "Link", "options": "Budget Category", "width": 90},
		{"fieldname": "gl_account", "label": _("GL Account"), "fieldtype": "Link", "options": "Account", "width": 200},
		{"fieldname": "source_cost_center", "label": _("From Cost Center"), "fieldtype": "Link", "options": "Cost Center", "width": 180},
		{"fieldname": "destination_cost_center", "label": _("To Cost Center"), "fieldtype": "Link", "options": "Cost Center", "width": 180},
		num_col("amount", "Amount"),
		{"fieldname": "reason", "label": _("Reason"), "fieldtype": "Data", "width": 220},
		{"fieldname": "requested_by", "label": _("Requested By"), "fieldtype": "Link", "options": "User", "width": 150},
		{"fieldname": "approved_by", "label": _("Approved By"), "fieldtype": "Link", "options": "User", "width": 150},
		{"fieldname": "approval_date", "label": _("Approval Date"), "fieldtype": "Date", "width": 110},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 90},
	]
	return columns, data


# ---- dashboard cards -----------------------------------------------------------------------------------------


def dashboard_total(budget_type, metric, filters=None):
	"""Total approved / actual / commitment / available for one budget type in the current fiscal year."""
	company = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value("Global Defaults", "default_company")
	if not company:
		return 0
	try:
		fiscal_year = engine.fiscal_year_for(frappe.utils.nowdate(), company)
	except Exception:
		return 0
	rows = get_budget_rows(frappe._dict(company=company, fiscal_year=fiscal_year, budget_type=budget_type))
	return sum(flt(r[metric]) for r in rows)
