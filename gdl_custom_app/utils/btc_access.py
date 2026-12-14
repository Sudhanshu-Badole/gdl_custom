"""BTC access: BTC transactions, details and reports are for users holding the BTC User or BTC Manager role.

Documents are shared with normal stock / sales / purchase work (the BTC item is one item among others), so a plain
DocPerm cannot hide them. Instead, for users without a BTC role:

  - a document containing a BTC item row is hidden from lists and refused on open (permission hooks below);
  - BTC rows are dropped from the standard stock reports (overrides/query_report.py);
  - the BTC doctypes and reports are limited to the roles in their DocPerm / Report roles.

Only active while GDL Setting "Enable BTC Rules" is ticked and a BTC item is set. Administrator is never restricted.
"""

import frappe

BTC_ROLES = ("BTC User", "BTC Manager")

# doctype -> its item table
ITEM_TABLES = {
	"Stock Entry": "Stock Entry Detail",
	"Stock Reconciliation": "Stock Reconciliation Item",
	"Delivery Note": "Delivery Note Item",
	"Sales Order": "Sales Order Item",
	"Sales Invoice": "Sales Invoice Item",
	"Purchase Order": "Purchase Order Item",
	"Purchase Receipt": "Purchase Receipt Item",
	"Purchase Invoice": "Purchase Invoice Item",
}


def btc_item():
	"""The BTC item when access rules are on, else None."""
	settings = frappe.get_cached_doc("GDL Setting")
	return settings.btc_item if settings.enable_btc_rules and settings.btc_item else None


def is_btc_user(user=None):
	user = user or frappe.session.user
	return user == "Administrator" or bool(set(frappe.get_roles(user)) & set(BTC_ROLES))


def can_see_app(user=None):
	"""Apps screen: the Digital Asset Process tile is for users with a BTC role (and Administrator)."""
	return is_btc_user(user)


def has_permission(doc, ptype=None, user=None, debug=False):
	"""Controller permission: deny a BTC document to a user without a BTC role."""
	item = btc_item()
	if not item or is_btc_user(user):
		return True
	return not any(row.get("item_code") == item for row in doc.get("items") or [])


def get_permission_query_conditions(user=None, doctype=None):
	item = btc_item()
	if not item or is_btc_user(user):
		return ""
	child = ITEM_TABLES[doctype]
	return (
		f"not exists (select 1 from `tab{child}` btc_row where btc_row.parent = `tab{doctype}`.name"
		f" and btc_row.item_code = {frappe.db.escape(item)})"
	)


def stock_ledger_entry_conditions(user=None):
	item = btc_item()
	if not item or is_btc_user(user):
		return ""
	return f"`tabStock Ledger Entry`.item_code != {frappe.db.escape(item)}"


def hide_btc_rows(result):
	"""Drop BTC item rows from a standard report result for a user without a BTC role."""
	item = btc_item()
	if not item or is_btc_user() or not isinstance(result, dict):
		return
	rows = result.get("result")
	if isinstance(rows, list):
		result["result"] = [r for r in rows if not (isinstance(r, dict) and r.get("item_code") == item)]


# one module-level function per doctype, as hooks.py needs dotted paths
def stock_entry_conditions(user=None):
	return get_permission_query_conditions(user, "Stock Entry")


def stock_reconciliation_conditions(user=None):
	return get_permission_query_conditions(user, "Stock Reconciliation")


def delivery_note_conditions(user=None):
	return get_permission_query_conditions(user, "Delivery Note")


def sales_order_conditions(user=None):
	return get_permission_query_conditions(user, "Sales Order")


def sales_invoice_conditions(user=None):
	return get_permission_query_conditions(user, "Sales Invoice")


def purchase_order_conditions(user=None):
	return get_permission_query_conditions(user, "Purchase Order")


def purchase_receipt_conditions(user=None):
	return get_permission_query_conditions(user, "Purchase Receipt")


def purchase_invoice_conditions(user=None):
	return get_permission_query_conditions(user, "Purchase Invoice")
