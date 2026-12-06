"""BOQ -> Material Request / Purchase Order / Purchase Invoice, the BOQ quantity limits, and the procurement progress
kept on every BOQ line.

Each purchase row made from a BOQ carries custom_project_boq and custom_boq_detail (the BOQ line); the standard
mappers copy both along Material Request -> Purchase Order -> Purchase Receipt -> Purchase Invoice.

	Committed qty of a BOQ line = qty on submitted Purchase Orders (a closed order counts only what was received)
	                              + qty on submitted Purchase Invoices that are not against a Purchase Order
	Balance qty                 = BOQ qty - committed qty

A new order or a direct bill may not take a line past its BOQ quantity. Bills against an order are already held to the
order by ERPNext. Rows for non-stock, non-asset items are charged to the BOQ's CWIP account."""

from collections import defaultdict

import frappe
from frappe import _
from frappe.model.mapper import get_mapped_doc
from frappe.utils import flt, nowdate

from gdl_custom_app.gdl_project.project import NO_NEW_COMMITMENT, get_stage

TOLERANCE = 1e-6


def _boq_rows(doc):
	return [d for d in doc.get("items") or [] if d.get("custom_boq_detail")]


def _boq_lines(names):
	if not names:
		return {}
	rows = frappe.db.sql(
		"""select d.name, d.parent, d.item_code, d.uom, d.qty, b.docstatus, b.project, b.company, b.cost_center,
			b.cwip_account
		from `tabProject BOQ Detail` d join `tabProject BOQ` b on b.name = d.parent
		where d.name in %(names)s and d.parenttype = 'Project BOQ'""",
		{"names": tuple(names)},
		as_dict=True,
	)
	return {r.name: r for r in rows}


def get_committed_qty(names, exclude_doctype=None, exclude_name=None):
	"""Committed qty per BOQ line (see the module docstring), leaving one document out."""
	if not names:
		return {}
	args = {
		"names": tuple(names),
		"po": exclude_name if exclude_doctype == "Purchase Order" else "",
		"pi": exclude_name if exclude_doctype == "Purchase Invoice" else "",
	}
	committed = defaultdict(float)
	for name, qty in frappe.db.sql(
		"""select i.custom_boq_detail, sum(if(p.status = 'Closed', i.received_qty, i.qty))
		from `tabPurchase Order Item` i join `tabPurchase Order` p on p.name = i.parent
		where p.docstatus = 1 and p.name != %(po)s and i.custom_boq_detail in %(names)s
		group by i.custom_boq_detail""",
		args,
	):
		committed[name] += flt(qty)
	for name, qty in frappe.db.sql(
		"""select i.custom_boq_detail, sum(i.qty)
		from `tabPurchase Invoice Item` i join `tabPurchase Invoice` p on p.name = i.parent
		where p.docstatus = 1 and p.name != %(pi)s and ifnull(i.po_detail, '') = ''
			and i.custom_boq_detail in %(names)s
		group by i.custom_boq_detail""",
		args,
	):
		committed[name] += flt(qty)
	return committed


def get_balances(boq):
	lines = frappe.get_all(
		"Project BOQ Detail", filters={"parent": boq, "parenttype": "Project BOQ"}, fields=["name", "qty"]
	)
	committed = get_committed_qty([d.name for d in lines])
	return {d.name: flt(d.qty) - committed.get(d.name, 0) for d in lines}


def _is_service_item(item_code):
	item = frappe.get_cached_value("Item", item_code, ["is_stock_item", "is_fixed_asset"], as_dict=True)
	return bool(item) and not item.is_stock_item and not item.is_fixed_asset


def _set_cwip(row, account):
	"""Stock items post to inventory and fixed asset items to their Asset Category; everything else to CWIP."""
	if account and _is_service_item(row.item_code):
		row.expense_account = account


# ---- Create from BOQ -------------------------------------------------------------------------------------------


def _make(source_name, target_doctype, target_doc=None, set_row=None, set_doc=None):
	balances = get_balances(source_name)

	def update_row(source, target, source_parent):
		target.qty = balances[source.name]
		target.project = source_parent.project
		if source_parent.cost_center:
			target.cost_center = source_parent.cost_center
		_set_cwip(target, source_parent.cwip_account)
		if set_row:
			set_row(target)

	def postprocess(source, target):
		if set_doc:
			set_doc(target)
		if target_doctype != "Material Request":
			target.run_method("set_missing_values")
			target.run_method("calculate_taxes_and_totals")

	doc = get_mapped_doc(
		"Project BOQ",
		source_name,
		{
			"Project BOQ": {
				"doctype": target_doctype,
				"validation": {"docstatus": ["=", 1]},
				"field_no_map": ["remarks"],
			},
			"Project BOQ Detail": {
				"doctype": f"{target_doctype} Item",
				"field_map": {"name": "custom_boq_detail", "parent": "custom_project_boq"},
				"postprocess": update_row,
				"condition": lambda d: balances.get(d.name, 0) > TOLERANCE,
			},
		},
		target_doc,
		postprocess,
	)
	if not doc.get("items"):
		frappe.throw(_("Everything on BOQ {0} is already ordered or billed.").format(frappe.bold(source_name)))
	return doc


@frappe.whitelist()
def make_material_request(source_name, target_doc=None):
	def set_doc(target):
		target.material_request_type = "Purchase"
		target.schedule_date = nowdate()

	def set_row(target):
		target.schedule_date = nowdate()

	return _make(source_name, "Material Request", target_doc, set_row, set_doc)


@frappe.whitelist()
def make_purchase_order(source_name, target_doc=None):
	def set_doc(target):
		target.schedule_date = nowdate()

	def set_row(target):
		target.schedule_date = nowdate()

	return _make(source_name, "Purchase Order", target_doc, set_row, set_doc)


@frappe.whitelist()
def make_purchase_invoice(source_name, target_doc=None):
	return _make(source_name, "Purchase Invoice", target_doc)


# ---- Validation on the purchase documents ----------------------------------------------------------------------


def before_validate(doc, method=None):
	"""Material Request / Purchase Order / Purchase Invoice: project, cost center and CWIP account of BOQ rows."""
	rows = _boq_rows(doc)
	if not rows:
		return
	lines = _boq_lines({d.custom_boq_detail for d in rows})
	for d in rows:
		line = lines.get(d.custom_boq_detail)
		if not line:
			continue  # reported by validate
		d.custom_project_boq = line.parent
		if not d.get("project"):
			d.project = line.project
		if not d.get("cost_center") and line.cost_center:
			d.cost_center = line.cost_center
		_set_cwip(d, line.cwip_account)


def validate(doc, method=None):
	"""Every BOQ row must stay true to its approved BOQ line; orders and direct bills within the BOQ quantity."""
	rows = _boq_rows(doc)
	if not rows:
		return
	lines = _boq_lines({d.custom_boq_detail for d in rows})
	projects = set()
	for d in rows:
		line = lines.get(d.custom_boq_detail)
		if not line:
			frappe.throw(
				_("Row {0}: its BOQ line no longer exists (was BOQ {1} amended?). Remove the row and add it again from "
				"the BOQ.").format(d.idx, frappe.bold(d.get("custom_project_boq")))
			)
		if line.docstatus != 1:
			frappe.throw(_("Row {0}: BOQ {1} is not approved.").format(d.idx, frappe.bold(line.parent)))
		if d.item_code != line.item_code:
			frappe.throw(
				_("Row {0}: item {1} is not the item {2} of the BOQ line on {3}.").format(
					d.idx, frappe.bold(d.item_code), frappe.bold(line.item_code), line.parent
				)
			)
		if d.uom != line.uom:
			frappe.throw(_("Row {0}: UOM must be {1}, as on BOQ {2}.").format(d.idx, frappe.bold(line.uom), line.parent))
		if d.get("project") != line.project:
			frappe.throw(
				_("Row {0}: Project must be {1}, the project of BOQ {2}.").format(
					d.idx, frappe.bold(line.project), line.parent
				)
			)
		if doc.company != line.company:
			frappe.throw(_("Row {0}: BOQ {1} belongs to company {2}.").format(d.idx, line.parent, line.company))
		projects.add(line.project)

	if doc.doctype in ("Material Request", "Purchase Order") and not doc.get("is_return"):
		for project in projects:
			stage = get_stage(project)
			if stage and stage.custom_is_gdl_project and stage.custom_project_stage in NO_NEW_COMMITMENT:
				frappe.throw(
					_("Project {0} is {1}: nothing new can be ordered for it.").format(
						frappe.bold(project), _(stage.custom_project_stage)
					)
				)
	check_limits(doc, rows, lines)


def before_submit(doc, method=None):
	"""Purchase Order / Purchase Invoice: re-check the limits with the BOQ lines locked against parallel submits."""
	check_limits(doc, lock=True)


def check_limits(doc, rows=None, lines=None, lock=False):
	if doc.doctype not in ("Purchase Order", "Purchase Invoice") or doc.get("is_return"):
		return
	rows = _boq_rows(doc) if rows is None else rows
	if doc.doctype == "Purchase Invoice":
		rows = [d for d in rows if not d.get("po_detail")]
	if not rows:
		return
	names = sorted({d.custom_boq_detail for d in rows})
	if lock:
		frappe.db.sql("select name from `tabProject BOQ Detail` where name in %s for update", [tuple(names)])
	lines = lines or _boq_lines(names)
	committed = get_committed_qty(names, doc.doctype, doc.name)
	requested = defaultdict(float)
	for d in rows:
		requested[d.custom_boq_detail] += flt(d.qty)
	for name, qty in requested.items():
		line = lines[name]
		left = flt(line.qty) - committed.get(name, 0)
		if qty > left + TOLERANCE:
			frappe.throw(
				_("Item {0} on BOQ {1}: {2} {3} is left to order or bill, this {4} has {5}.").format(
					frappe.bold(line.item_code), line.parent, flt(left, 3), line.uom, _(doc.doctype), flt(qty, 3)
				),
				title=_("BOQ Quantity Exceeded"),
			)


# ---- Progress on the BOQ ---------------------------------------------------------------------------------------


def update_progress(doc, method=None):
	"""on_change of Purchase Order / Receipt / Invoice: covers submit, cancel, Update Items and Close / Re-open."""
	if doc.docstatus == 0:
		return
	for boq in {d.custom_project_boq for d in doc.get("items") or [] if d.get("custom_project_boq")}:
		refresh_boq_progress(boq)


def refresh_boq_progress(boq):
	lines = frappe.get_all(
		"Project BOQ Detail",
		filters={"parent": boq, "parenttype": "Project BOQ"},
		fields=["name", "qty", "ordered_qty", "received_qty", "billed_qty", "billed_amount", "balance_qty"],
	)
	if not lines:
		return
	args = {"boq": boq}
	ordered = {
		r[0]: r[1:]
		for r in frappe.db.sql(
			"""select i.custom_boq_detail, sum(if(p.status = 'Closed', i.received_qty, i.qty)),
				sum(if(p.status = 'Closed', i.received_qty * i.base_net_rate, i.base_net_amount))
			from `tabPurchase Order Item` i join `tabPurchase Order` p on p.name = i.parent
			where p.docstatus = 1 and i.custom_project_boq = %(boq)s
			group by i.custom_boq_detail""",
			args,
		)
	}
	received = defaultdict(float)
	for name, qty in frappe.db.sql(
		"""select i.custom_boq_detail, sum(i.qty)
		from `tabPurchase Receipt Item` i join `tabPurchase Receipt` p on p.name = i.parent
		where p.docstatus = 1 and i.custom_project_boq = %(boq)s
		group by i.custom_boq_detail
		union all
		select i.custom_boq_detail, sum(i.qty)
		from `tabPurchase Invoice Item` i join `tabPurchase Invoice` p on p.name = i.parent
		where p.docstatus = 1 and p.update_stock = 1 and i.custom_project_boq = %(boq)s
		group by i.custom_boq_detail""",
		args,
	):
		received[name] += flt(qty)
	billed = {
		r[0]: r[1:]
		for r in frappe.db.sql(
			"""select i.custom_boq_detail, sum(i.qty), sum(i.base_net_amount),
				sum(if(ifnull(i.po_detail, '') = '', i.qty, 0))
			from `tabPurchase Invoice Item` i join `tabPurchase Invoice` p on p.name = i.parent
			where p.docstatus = 1 and i.custom_project_boq = %(boq)s
			group by i.custom_boq_detail""",
			args,
		)
	}

	ordered_amount = billed_amount = 0
	for line in lines:
		o_qty, o_amount = ordered.get(line.name, (0, 0))
		b_qty, b_amount, direct_qty = billed.get(line.name, (0, 0, 0))
		values = {
			"ordered_qty": flt(o_qty),
			"received_qty": flt(received.get(line.name)),
			"billed_qty": flt(b_qty),
			"billed_amount": flt(b_amount),
			"balance_qty": flt(line.qty) - flt(o_qty) - flt(direct_qty),
		}
		if any(flt(line[k], 6) != flt(v, 6) for k, v in values.items()):
			frappe.db.set_value("Project BOQ Detail", line.name, values, update_modified=False)
		ordered_amount += flt(o_amount)
		billed_amount += flt(b_amount)
	frappe.db.set_value(
		"Project BOQ", boq, {"ordered_amount": ordered_amount, "billed_amount": billed_amount}, update_modified=False
	)
