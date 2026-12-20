"""Who may see and post a Stock Entry, given the user's Warehouse / Cost Center User Permissions.

A Material Transfer is restricted at its source only: a Gedu user moves stock out of Gedu to any warehouse, and the
receiving warehouse's users see the transfer without being able to change it. Frappe applies a User Permission to
every Link to the doctype, so the four warehouse fields of a Stock Entry are set to "Ignore User Permissions"
(patches/v1_0/stock_access_setup.py) and the rules are enforced here instead:

    Material Transfer   every source warehouse must be permitted; the target is free.
    other purposes      every warehouse on the document must be permitted (as standard ERPNext).
    read                a transfer is visible to the users of its source and of its target warehouse.

Controller hooks can only deny, so the list filter (permission_query_conditions) is what lets a receiver find the
transfer, and has_permission denies everyone who is neither side. Users without Warehouse User Permissions are not
restricted. "Administrator" never is.
"""

import frappe
from frappe import _
from frappe.core.doctype.user_permission.user_permission import get_user_permissions
from frappe.permissions import filter_allowed_docs_for_doctype

READ_ONLY = ("read", "print", "email", "export", "report", "select", "share")


def _allowed(doctype, for_doctype, user=None):
	"""(allowed docs, default doc) of the user's User Permissions on doctype, or (None, None) if unrestricted."""
	rules = get_user_permissions(user or frappe.session.user).get(doctype)
	if not rules:
		return None, None
	allowed, default = filter_allowed_docs_for_doctype(rules, for_doctype)
	return (allowed or None), default


def allowed_warehouses(user=None):
	return _allowed("Warehouse", "Stock Entry", user)[0]


def _header_and_rows(doc):
	"""(source warehouses, target warehouses) used on the document; blanks dropped."""
	sources = {doc.get("from_warehouse")} | {r.get("s_warehouse") for r in doc.get("items") or []}
	targets = {doc.get("to_warehouse"), doc.get("custom_final_target_warehouse")} | {
		r.get("t_warehouse") for r in doc.get("items") or []
	}
	return sources - {None, ""}, targets - {None, ""}


def validate(doc, method=None):
	"""Stock Entry validate: warehouses must be inside the user's permissions (target of a transfer excepted)."""
	allowed = allowed_warehouses()
	if allowed is None:
		return
	sources, targets = _header_and_rows(doc)
	checked = sources if doc.get("purpose") == "Material Transfer" else sources | targets
	if doc.get("outgoing_stock_entry"):
		# receiving a transit transfer: the receiver takes the goods out of the Transit warehouse
		checked = {w for w in checked if frappe.get_cached_value("Warehouse", w, "warehouse_type") != "Transit"}
	for warehouse in sorted(checked - set(allowed)):
		frappe.throw(
			_("You are not permitted to use Warehouse {0} in a {1}.").format(
				frappe.bold(warehouse), _(doc.get("purpose") or "Stock Entry")
			),
			frappe.PermissionError,
		)


def has_permission(doc, ptype=None, user=None, debug=False):
	allowed = allowed_warehouses(user)
	if allowed is None:
		return True
	sources, targets = _header_and_rows(doc)
	touched = sources | targets
	if not touched:
		return True  # a blank draft
	if doc.get("purpose") == "Material Transfer":
		if ptype in READ_ONLY:
			return bool(touched & set(allowed))  # either side may look at it
		if doc.get("outgoing_stock_entry"):  # receiving a transit transfer: the receiving side acts
			return bool((targets | sources) & set(allowed))
		return not sources or bool(sources & set(allowed))  # only the source side may change it
	return touched <= set(allowed)


def get_permission_query_conditions(user=None):
	user = user or frappe.session.user
	allowed = allowed_warehouses(user)
	if allowed is None:
		return ""
	names = ", ".join(frappe.db.escape(w) for w in allowed)
	return (
		f"(`tabStock Entry`.owner = {frappe.db.escape(user)}"
		f" or `tabStock Entry`.from_warehouse in ({names}) or `tabStock Entry`.to_warehouse in ({names})"
		f" or `tabStock Entry`.custom_final_target_warehouse in ({names})"
		f" or exists (select 1 from `tabStock Entry Detail` sed where sed.parent = `tabStock Entry`.name"
		f" and (sed.s_warehouse in ({names}) or sed.t_warehouse in ({names}))))"
	)


@frappe.whitelist()
def get_user_stock_context():
	"""What the Stock Entry form needs to pre-fill and filter for the current user.

	warehouses: the user's permitted warehouses (None = unrestricted); warehouse / cost_center: the single
	one to pre-fill (their only permission, or the one marked default)."""
	allowed, default_warehouse = _allowed("Warehouse", "Stock Entry")
	cost_centers, default_cost_center = _allowed("Cost Center", "Stock Entry")

	warehouse = default_warehouse or (allowed[0] if allowed and len(allowed) == 1 else None)
	cost_center = default_cost_center or (cost_centers[0] if cost_centers and len(cost_centers) == 1 else None)
	if warehouse and not cost_center:
		cost_center = frappe.get_cached_value("Warehouse", warehouse, "custom_cost_center")
	return {"warehouses": allowed, "warehouse": warehouse, "cost_center": cost_center}


def default_row_cost_center(doc, method=None):
	"""Stock Entry validate (after the cost-center auto-fill): a user restricted to cost centers must stay inside
	them. A blank / company-default row takes their single (or default) cost center; any other row outside the
	permission is refused. (The row's cost center ignores User Permissions in Frappe's own check, see the setup
	patch, so that the receiving side of a transfer can read it.)"""
	cost_centers, default = _allowed("Cost Center", "Stock Entry")
	if not cost_centers:
		return
	fallback = default or (cost_centers[0] if len(cost_centers) == 1 else None)
	company_cost_center = frappe.get_cached_value("Company", doc.company, "cost_center")
	for row in [doc, *(doc.get("items") or [])]:
		if fallback and (not row.cost_center or (row.cost_center == company_cost_center and row.cost_center not in cost_centers)):
			row.cost_center = fallback
		if row.cost_center and row.cost_center not in cost_centers:
			frappe.throw(
				_("You are not permitted to use Cost Center {0}.").format(frappe.bold(row.cost_center)),
				frappe.PermissionError,
			)
