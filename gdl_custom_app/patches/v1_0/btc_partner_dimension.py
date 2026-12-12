import frappe


def execute():
	"""Partner: Inventory Dimension on Supplier (source `partner` / target `to_partner` on every stock row), so a
	premium's source or a transfer's counterparty is recorded per line. Only suppliers with Alias "BTC" can be
	picked (btc/partners.py). Unlike Zone and Wallet it does not validate negative stock per value."""
	if frappe.db.exists("Inventory Dimension", "Partner"):
		return
	frappe.get_doc(
		{
			"doctype": "Inventory Dimension",
			"dimension_name": "Partner",
			"reference_document": "Supplier",
			"apply_to_all_doctypes": 1,
			"type_of_transaction": "Both",
			"validate_negative_stock": 0,
			"reqd": 0,
		}
	).insert(ignore_permissions=True)
	frappe.db.commit()
