"""BOQ vs Actual: every line of the approved BOQs against what was procured, received, consumed and billed.

* Procured = ordered quantity (Purchase Orders, and direct bills without an order).
* Consumed = for stock items, the quantity issued to the project (Material Issue), shared over the BOQ lines of the
  item in line order; for non-stock items (works, services) the received / billed quantity.
* Quantity Variation = procured - BOQ quantity (negative: still to be procured).
* Cost Variation = actual (billed) cost - billed quantity x BOQ rate (positive: billed above the BOQ rate)."""

import frappe
from frappe import _
from frappe.utils import flt


def execute(filters=None):
	filters = frappe._dict(filters or {})
	return columns(), data(filters)


def columns():
	qty = lambda name, label, width=90: {  # noqa: E731
		"fieldname": name,
		"label": label,
		"fieldtype": "Float",
		"width": width,
		"disable_total": True,  # the lines are in different units
	}
	money = lambda name, label: {"fieldname": name, "label": label, "fieldtype": "Currency", "width": 120}  # noqa: E731
	return [
		{"fieldname": "project", "label": _("Project"), "fieldtype": "Link", "options": "Project", "width": 130},
		{"fieldname": "boq", "label": _("BOQ"), "fieldtype": "Link", "options": "Project BOQ", "width": 160},
		{"fieldname": "segregation", "label": _("Segregation"), "fieldtype": "Data", "width": 90},
		{"fieldname": "item_group", "label": _("Item Group"), "fieldtype": "Link", "options": "Item Group", "width": 130},
		{"fieldname": "item_code", "label": _("Item"), "fieldtype": "Link", "options": "Item", "width": 130},
		{"fieldname": "item_name", "label": _("Item Name"), "fieldtype": "Data", "width": 160},
		{"fieldname": "uom", "label": _("UOM"), "fieldtype": "Link", "options": "UOM", "width": 80},
		qty("boq_qty", _("BOQ Qty")),
		dict(money("rate", _("BOQ Rate")), disable_total=True),
		money("boq_amount", _("BOQ Cost")),
		qty("procured_qty", _("Procured Qty")),
		qty("received_qty", _("Received Qty")),
		qty("consumed_qty", _("Consumed Qty")),
		qty("billed_qty", _("Billed Qty")),
		money("actual_cost", _("Actual Cost")),
		qty("balance_qty", _("Balance Qty")),
		qty("qty_variation", _("Quantity Variation"), 100),
		money("cost_variation", _("Cost Variation")),
	]


def data(filters):
	values = dict(filters)
	conditions = ["b.docstatus = 1"]
	for field, column in (
		("company", "b.company"),
		("project", "b.project"),
		("boq", "b.name"),
		("segregation", "b.segregation"),
		("item_group", "d.item_group"),
	):
		if filters.get(field):
			conditions.append(f"{column} = %({field})s")
	lines = frappe.db.sql(
		f"""select b.project, b.name as boq, b.segregation, d.item_group, d.item_code, d.item_name, d.uom,
			d.qty as boq_qty, d.rate, d.amount as boq_amount, d.ordered_qty as procured_qty, d.received_qty,
			d.billed_qty, d.billed_amount as actual_cost, ifnull(it.is_stock_item, 0) as is_stock_item
		from `tabProject BOQ Detail` d
			join `tabProject BOQ` b on b.name = d.parent
			left join `tabItem` it on it.name = d.item_code
		where {" and ".join(conditions)}
		order by b.project, b.name, d.idx""",
		values,
		as_dict=True,
	)
	issued = _issued_qty({(r.project, r.item_code) for r in lines if r.is_stock_item})
	for r in lines:
		if r.is_stock_item:
			key = (r.project, r.item_code)
			r.consumed_qty = min(flt(r.boq_qty), issued.get(key, 0.0))
			issued[key] = issued.get(key, 0.0) - r.consumed_qty
		else:
			r.consumed_qty = max(flt(r.received_qty), flt(r.billed_qty))
		r.balance_qty = flt(r.boq_qty) - flt(r.procured_qty)
		r.qty_variation = flt(r.procured_qty) - flt(r.boq_qty)
		r.cost_variation = flt(r.actual_cost) - flt(r.billed_qty) * flt(r.rate)
		r.pop("is_stock_item")
	return lines


def _issued_qty(keys):
	"""Stock quantity issued to each (project, item) by submitted Material Issues."""
	if not keys:
		return {}
	projects = tuple({k[0] for k in keys})
	items = tuple({k[1] for k in keys})
	rows = frappe.db.sql(
		"""select coalesce(nullif(d.project, ''), se.project) as project, d.item_code, sum(d.transfer_qty) as qty
		from `tabStock Entry Detail` d join `tabStock Entry` se on se.name = d.parent
		where se.docstatus = 1 and se.purpose = 'Material Issue'
			and coalesce(nullif(d.project, ''), se.project) in %s and d.item_code in %s
		group by 1, 2""",
		(projects, items),
		as_dict=True,
	)
	return {(r.project, r.item_code): flt(r.qty) for r in rows}
