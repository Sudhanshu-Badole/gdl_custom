import frappe

ROLES = ("BTC User", "BTC Manager")


def execute():
	"""BTC User (works with BTC transactions and reports) and BTC Manager (also the BTC masters and settings)."""
	for role in ROLES:
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(ignore_permissions=True)
