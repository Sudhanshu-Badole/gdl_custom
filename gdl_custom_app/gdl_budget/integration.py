"""Document-event handlers that connect procurement documents to the budget engine, plus the client API."""

import json

import frappe
from frappe import _
from frappe.utils import flt, nowdate

from gdl_custom_app.gdl_budget import engine

# ---- Material Request ------------------------------------------------------------------------------------------


def _mr_amount(row):
	return flt(row.amount) or flt(row.qty) * flt(row.rate)


def validate_material_request(doc, method=None):
	if doc.get("material_request_type") != "Purchase":
		return
	settings = engine.get_settings()
	amounts = engine.collect_amounts(doc, _mr_amount)
	on_date = doc.get("transaction_date") or nowdate()
	engine.check_budget(doc, amounts, settings.material_request_validation, _("Material Request"), on_date)


# ---- Purchase Order --------------------------------------------------------------------------------------------


def _po_amount(row):
	"""Outstanding (unreceived, unbilled) value, so edits after receipts compare like with like."""
	return flt(row.base_net_amount) * engine.po_row_outstanding_fraction(row)


def validate_purchase_order_limit(doc, method=None):
	"""The one-time purchase limit applies when the order is saved, not only when it is submitted."""
	engine.check_one_time_limit(doc)


def check_purchase_order(doc, method=None):
	"""Primary commitment control point: runs before submission with the allocation rows locked."""
	engine.check_one_time_limit(doc)
	settings = engine.get_settings()
	amounts = engine.collect_amounts(doc, _po_amount)
	engine.check_budget(
		doc, amounts, settings.purchase_order_validation, _("Purchase Order"), doc.transaction_date, lock=True
	)


def sync_purchase_order(doc, method=None):
	engine.sync_purchase_order(doc)


# ---- Purchase Receipt ------------------------------------------------------------------------------------------


def _pr_relief(row):
	"""Share of the PO commitment this receipt row relieves, so only the net new spend is validated."""
	po_detail = row.get("purchase_order_item")
	if not po_detail:
		return 0.0
	po_row = frappe.db.get_value(
		"Purchase Order Item", po_detail, ["qty", "amount", "base_net_amount", "received_qty", "billed_amt"], as_dict=True
	)
	if not po_row:
		return 0.0
	outstanding = flt(po_row.base_net_amount) * engine.po_row_outstanding_fraction(po_row)
	return min(flt(row.base_net_amount), outstanding)


def validate_purchase_receipt(doc, method=None):
	if doc.get("is_return"):
		return
	settings = engine.get_settings()

	def net_new(row):
		amount = flt(row.valuation_rate) * flt(row.stock_qty) or flt(row.base_net_amount)
		return amount - _pr_relief(row)

	amounts = engine.collect_amounts(doc, net_new)
	engine.check_budget(doc, amounts, settings.purchase_receipt_validation, _("Purchase Receipt"), doc.posting_date)


def submit_purchase_receipt(doc, method=None):
	engine.sync_purchase_receipt(doc)


def cancel_purchase_receipt(doc, method=None):
	engine.sync_purchase_receipt(doc, cancel=True)


# ---- Purchase Invoice ------------------------------------------------------------------------------------------


def submit_purchase_invoice(doc, method=None):
	engine.sync_purchase_invoice(doc)


def cancel_purchase_invoice(doc, method=None):
	engine.sync_purchase_invoice(doc, cancel=True)


# ---- Client API --------------------------------------------------------------------------------------------------


@frappe.whitelist()
def get_budget_status(doc):
	"""Budget position of every budgeted row of an (unsaved) Material Request / Purchase Order form."""
	doc = frappe.get_doc(json.loads(doc) if isinstance(doc, str) else doc)
	if doc.doctype == "Material Request":
		amount_fn, on_date = _mr_amount, doc.get("transaction_date") or nowdate()
	else:
		amount_fn, on_date = _po_amount, doc.get("transaction_date") or nowdate()
	frappe.has_permission(doc.doctype, "read", throw=True)

	company = doc.company
	fiscal_year = engine.fiscal_year_for(on_date, company)
	out = []
	for (cost_center, gl_account, category), requested in sorted(engine.collect_amounts(doc, amount_fn).items()):
		pos = engine.get_position(company, fiscal_year, cost_center, gl_account, on_date)
		out.append(
			{
				"cost_center": cost_center,
				"gl_account": gl_account,
				"budget_category": category,
				"approved": pos.effective,
				"actual": pos.actual,
				"commitment": pos.commitment,
				"available": pos.available,
				"requested": requested,
				"exceeds": bool(requested > pos.available + 1e-6),
			}
		)
	return {"currency": engine.get_company_currency(company), "rows": out}
