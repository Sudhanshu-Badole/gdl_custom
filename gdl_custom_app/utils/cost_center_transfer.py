"""Material Transfer: the stock value moves from the source warehouse's cost center to the target warehouse's.

Every warehouse carries a cost center (Warehouse.custom_cost_center). A Material Transfer between warehouses of
different cost centers adds two GL lines per row to the Stock Entry's own voucher:

    Dr Stock account (target warehouse)   @ target cost center
    Cr Stock account (source warehouse)   @ source cost center      amount = outgoing stock value (valuation rate x qty)

Because the lines belong to the Stock Entry voucher, they are reversed with it on cancel and rebuilt on a
valuation repost. ERPNext posts the stock lines themselves under the row's cost center, so the lines added here are
the difference between that and where the stock should sit; the net effect is that the stock account balance does
not change, only its split by cost center. Rows between warehouses of the same cost center add nothing.

BTC rows work the same way but between Zones instead of warehouses: a BTC transfer usually stays in the one BTC
warehouse, so the cost centers are the default cost centers of the From Zone and the To Zone (utils/btc.py puts the
row itself on the To Zone's). Moving BTC from Dagapela to Head Office therefore moves its value from the Dagapela cost
center to the Head Office one, on the same stock account.
"""

import frappe
from frappe import _
from frappe.utils import flt

PURPOSE = "Material Transfer"


def _is_btc_row(settings, row):
	return bool(settings.enable_btc_rules and settings.btc_item and row.item_code == settings.btc_item)


def _transfer_rows(doc):
	"""Rows that move stock between two warehouses, or BTC between two zones."""
	if doc.get("purpose") != PURPOSE:
		return []
	settings = frappe.get_cached_doc("GDL Setting")
	return [
		row
		for row in doc.get("items") or []
		if row.s_warehouse and row.t_warehouse
	]


def _warehouse_cost_center(warehouse):
	return frappe.get_cached_value("Warehouse", warehouse, "custom_cost_center")


def _row_cost_centers(row, settings):
	"""(source, target) cost centers of a transfer row. BTC follows the Zones, anything else the warehouses."""
	if _is_btc_row(settings, row):
		source = row.get("zone") and frappe.get_cached_value("Internal Zone", row.zone, "default_cost_center")
		target = row.get("to_zone") and frappe.get_cached_value("Internal Zone", row.to_zone, "default_cost_center")
		return (
			source or _warehouse_cost_center(row.s_warehouse),
			target or _warehouse_cost_center(row.t_warehouse),
		)
	return _warehouse_cost_center(row.s_warehouse), _warehouse_cost_center(row.t_warehouse)


def validate_warehouse_cost_centers(doc, method=None):
	"""Stock Entry validate: a transfer needs a cost center on both of its warehouses."""
	settings = frappe.get_cached_doc("GDL Setting")
	for row in _transfer_rows(doc):
		if _is_btc_row(settings, row):
			continue  # BTC takes its cost center from the Zone, checked in utils/btc.py
		for warehouse in (row.s_warehouse, row.t_warehouse):
			if not _warehouse_cost_center(warehouse):
				frappe.throw(
					_("Row #{0}: Warehouse {1} has no Cost Center. Set one on the Warehouse before transferring stock.").format(
						row.idx, frappe.bold(warehouse)
					),
					title=_("Cost Center Missing"),
				)


def get_cost_center_gl_entries(doc, inventory_account_map):
	"""GL lines that move the value of this Stock Entry's transfer rows between cost centers."""
	entries = []
	precision = doc.get_debit_field_precision()
	settings = frappe.get_cached_doc("GDL Setting")

	for row in _transfer_rows(doc):
		source_cc, target_cc = _row_cost_centers(row, settings)
		if not source_cc or not target_cc or source_cc == target_cc:
			continue

		value = _outgoing_value(doc.name, row)
		if not flt(value, precision):
			continue

		source_account = doc.get_inventory_account_dict(row, inventory_account_map, "s_warehouse")["account"]
		target_account = doc.get_inventory_account_dict(row, inventory_account_map, "t_warehouse")["account"]
		row_cc = row.cost_center

		# ERPNext posted +value to the target account and -value to the source account, both under the row's cost
		# center. Move each leg to its warehouse's cost center; legs that cancel out (same account) drop away.
		delta = {}
		for account, cost_center, amount in (
			(target_account, target_cc, value),
			(target_account, row_cc, -value),
			(source_account, source_cc, -value),
			(source_account, row_cc, value),
		):
			key = (account, cost_center)
			delta[key] = delta.get(key, 0) + amount

		remarks = _("Stock moved from cost center {0} to {1}").format(source_cc, target_cc)
		for (account, cost_center), amount in delta.items():
			amount = flt(amount, precision)
			if not amount:
				continue
			side, other = ("debit", "credit") if amount > 0 else ("credit", "debit")
			entries.append(
				doc.get_gl_dict(
					{
						"account": account,
						"against": source_account if account == target_account else target_account,
						"cost_center": cost_center,
						"remarks": remarks,
						side: abs(amount),
						f"{side}_in_account_currency": abs(amount),
					},
					item=row,
				)
			)
	return entries


def _outgoing_value(voucher_no, row):
	"""Value that left the source warehouse for this row, at the valuation rate of the Stock Ledger."""
	value = frappe.db.sql(
		"""select sum(stock_value_difference) from `tabStock Ledger Entry`
		where voucher_type='Stock Entry' and voucher_no=%s and voucher_detail_no=%s
			and warehouse=%s and actual_qty < 0 and is_cancelled=0""",
		(voucher_no, row.name, row.s_warehouse),
	)[0][0]
	return -flt(value)
