import frappe


def execute():
	"""The BTC transfer entry type is called "BTC Transfer" (it was briefly "BTC Material Transfer"). Rename it where it
	exists so stock entries already using it follow; otherwise btc_transfer_issue_types creates it."""
	old, new = "BTC Material Transfer", "BTC Transfer"
	if frappe.db.exists("Stock Entry Type", old) and not frappe.db.exists("Stock Entry Type", new):
		frappe.rename_doc("Stock Entry Type", old, new, force=True)
	frappe.clear_cache(doctype="Stock Entry Type")
