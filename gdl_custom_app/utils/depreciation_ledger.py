"""Asset Depreciation Ledger rows.

ERPNext 16 posts each depreciation Journal Entry against the Asset Depreciation Schedule ("<asset>-<n>", a
different name from the asset), but the standard Asset Depreciation Ledger report looks the GL entries up by the
asset name, so it lists nothing. This rebuilds the rows with the schedule resolved to its asset.
"""

import frappe
from erpnext.accounts.report.asset_depreciation_ledger.asset_depreciation_ledger import get_assets_details
from frappe.utils import cstr, flt


def get_rows(filters):
	filters = frappe._dict(filters or {})
	depreciation_accounts = frappe.get_all("Account", {"account_type": "Depreciation"}, pluck="name")
	if not depreciation_accounts:
		return []

	conditions = [
		["company", "=", filters.company],
		["posting_date", ">=", filters.from_date],
		["posting_date", "<=", filters.to_date],
		["against_voucher_type", "=", "Asset"],
		["account", "in", depreciation_accounts],
		["is_cancelled", "=", 0],
	]
	company_fb = frappe.get_cached_value("Company", filters.company, "default_finance_book")
	finance_book = company_fb if filters.include_default_book_assets and company_fb else filters.finance_book
	# no finance book chosen and no company default: show every book, with a Finance Book column
	book_filter = [["finance_book", "in", ["", finance_book]]] if finance_book else []

	entries = frappe.get_all(
		"GL Entry",
		filters=conditions,
		or_filters=book_filter + [["finance_book", "is", "not set"]] if book_filter else None,
		fields=["against_voucher", "debit_in_account_currency as debit", "voucher_no", "posting_date", "finance_book"],
		order_by="against_voucher, finance_book, posting_date",
	)

	# the reference is an Asset (older entries) or an Asset Depreciation Schedule
	references = {e.against_voucher for e in entries}
	schedule_asset = dict(
		frappe.get_all(
			"Asset Depreciation Schedule", {"name": ["in", list(references)]}, ["name", "asset"], as_list=True
		)
	)
	for e in entries:
		e.asset = schedule_asset.get(e.against_voucher, e.against_voucher)

	if filters.asset:
		entries = [e for e in entries if e.asset == filters.asset]
	if filters.asset_category:
		in_category = set(
			frappe.get_all(
				"Asset",
				{"asset_category": filters.asset_category, "docstatus": 1, "name": ["in", [e.asset for e in entries]]},
				pluck="name",
			)
		)
		entries = [e for e in entries if e.asset in in_category]

	details = get_assets_details([e.asset for e in entries])
	accumulated = {}  # per asset and finance book
	rows = []
	for e in entries:
		asset = details.get(e.asset)
		if not asset:
			continue
		# running total of what the ledger shows for the asset, from the opening accumulated depreciation
		key = (e.asset, e.finance_book)
		opening = accumulated.get(key, flt(asset.opening_accumulated_depreciation))
		total = opening + flt(e.debit)
		accumulated[key] = total
		row = frappe._dict(asset)
		row.update(
			{
				"opening_accumulated_depreciation": opening,
				"accumulated_depreciation_amount": total,
				"depreciation_amount": e.debit,
				"depreciation_date": e.posting_date,
				"value_after_depreciation": flt(row.net_purchase_amount) - total,
				"depreciation_entry": e.voucher_no,
				"finance_book": e.finance_book,
				"cost_center": row.cost_center,
			}
		)
		rows.append(row)
	return rows
