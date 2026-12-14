import frappe

# Stock Entry Types the BTC rules refer to by name (btc/entry_types.py). They were only ever created by hand, so a
# site restored from a backup had no "BTC Material Transfer" to pick and every BTC transfer was refused.
TYPES = (
	("BTC Material Transfer", "Material Transfer"),
	("BTC Material Issue", "Material Issue"),  # the network fee of a BTC transfer
)

WORKSPACE = "BTC Inventory"
BTC_ROLES = ("BTC User", "BTC Manager")


def execute():
	for name, purpose in TYPES:
		if frappe.db.exists("Stock Entry Type", name):
			continue
		frappe.get_doc({"doctype": "Stock Entry Type", "name": name, "purpose": purpose}).insert(ignore_permissions=True)

	# the Digital Asset Process workspace is for the BTC roles only (its apps-screen tile is hidden by a hook)
	if frappe.db.exists("Workspace", WORKSPACE):
		have = set(frappe.get_all("Has Role", filters={"parenttype": "Workspace", "parent": WORKSPACE}, pluck="role"))
		for role in BTC_ROLES:
			if role not in have and frappe.db.exists("Role", role):
				# written straight to the table: saving a Workspace in developer mode exports a copy of it to the app
				frappe.get_doc(
					{"doctype": "Has Role", "parenttype": "Workspace", "parentfield": "roles", "parent": WORKSPACE, "role": role}
				).db_insert()
	frappe.clear_cache()
