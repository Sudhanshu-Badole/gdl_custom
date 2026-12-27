"""Item Default (also used by Item Group and Brand defaults) keeps a copy of its inventory account's currency, taken
when the row was saved. After an account's currency changed (BTC accounts moved from BTN to USD) the copy stays
stale and ERPNext refuses the stock entry: "Account ... with currency: BTN can not be selected". Refresh the copy
from the account."""

import frappe


def execute():
	if not frappe.get_meta("Item Default").has_field("inventory_account_currency"):
		return
	rows = frappe.get_all(
		"Item Default",
		filters={"default_inventory_account": ["is", "set"]},
		fields=["name", "default_inventory_account", "inventory_account_currency"],
	)
	for r in rows:
		currency = frappe.db.get_value("Account", r.default_inventory_account, "account_currency")
		if currency and currency != r.inventory_account_currency:
			frappe.db.set_value("Item Default", r.name, "inventory_account_currency", currency, update_modified=False)
