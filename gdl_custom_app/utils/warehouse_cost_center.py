"""Purchase Order and Material Request: the cost center of a row follows its warehouse (Warehouse.custom_cost_center).

Purchase Receipt rows already do (utils/btc.py). BTC rows are left to the Zone rule in btc/receipts.py, which runs
after this and sets them from the Zone."""

import frappe
from frappe.utils import cstr


def set_row_cost_centers(doc, method=None):
	settings = frappe.get_cached_doc("GDL Setting")
	for row in doc.get("items") or []:
		if not row.get("warehouse"):
			continue
		if settings.enable_btc_rules and settings.btc_item and row.item_code == settings.btc_item:
			continue
		cost_center = frappe.get_cached_value("Warehouse", row.warehouse, "custom_cost_center")
		if cost_center and cstr(row.cost_center) != cost_center:
			row.cost_center = cost_center
