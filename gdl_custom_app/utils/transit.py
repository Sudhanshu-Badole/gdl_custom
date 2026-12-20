"""Stock transfers through a Transit warehouse: Final Target Warehouse.

A Material Transfer that is added to transit (ERPNext "Add to Transit") records the Final Target Warehouse it is going
to. The users of that warehouse are told when the goods reach the Transit warehouse, and the receiving entry that
completes the transfer (Stock Entry > End Transit) takes the Final Target Warehouse as its target."""

import frappe
from frappe import _

FIELD = "custom_final_target_warehouse"


def _is_transit_entry(doc):
	return doc.get("purpose") == "Material Transfer" and doc.get("add_to_transit")


def validate(doc, method=None):
	if _is_transit_entry(doc):
		final = doc.get(FIELD)
		if not final:
			frappe.throw(_("Final Target Warehouse is mandatory when the transfer goes through Transit."))
		if final in {r.get("t_warehouse") for r in doc.get("items") or []} | {doc.get("to_warehouse")}:
			frappe.throw(_("The Final Target Warehouse cannot be the Transit warehouse itself."))
	elif doc.get("purpose") == "Material Transfer" and doc.get("outgoing_stock_entry"):
		final = frappe.db.get_value("Stock Entry", doc.outgoing_stock_entry, FIELD)
		if not final:
			return
		doc.set(FIELD, final)
		if not doc.get("to_warehouse"):
			doc.to_warehouse = final
		for row in doc.get("items") or []:
			if not row.get("t_warehouse"):
				row.t_warehouse = final  # the final warehouse is updated when the transfer is completed


def transit_users(warehouse):
	"""Enabled users whose Warehouse User Permissions include the warehouse."""
	users = frappe.get_all("User Permission", filters={"allow": "Warehouse", "for_value": warehouse}, pluck="user")
	return [u for u in set(users) if frappe.db.get_value("User", u, "enabled")]


def notify_arrival(doc, method=None):
	"""The goods have reached the Transit warehouse: tell the users of the Final Target Warehouse."""
	if not _is_transit_entry(doc) or not doc.get(FIELD):
		return
	users = [u for u in transit_users(doc.get(FIELD)) if u != frappe.session.user]
	if not users:
		return
	transit = next((r.get("t_warehouse") for r in doc.items if r.get("t_warehouse")), doc.get("to_warehouse"))
	subject = _("Stock has arrived at Transit Warehouse {0} for {1}").format(transit, doc.get(FIELD))
	for user in users:
		frappe.get_doc(
			{
				"doctype": "Notification Log",
				"for_user": user,
				"type": "Alert",
				"subject": subject,
				"document_type": doc.doctype,
				"document_name": doc.name,
			}
		).insert(ignore_permissions=True)
	frappe.sendmail(
		recipients=users,
		subject=subject,
		message=_(
			"The stock transfer {0} has reached the Transit warehouse {1}. Its Final Target Warehouse is {2}. "
			"Open it and use Create > End Transit to receive it."
		).format(doc.name, transit, doc.get(FIELD)),
		reference_doctype=doc.doctype,
		reference_name=doc.name,
	)
