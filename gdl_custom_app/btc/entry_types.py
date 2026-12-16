"""BTC Stock Entry Types: BTC moves only through BTC entry types.

    BTC Transfer                       BTC transfers (a Material Transfer of the BTC item must use it)
    BTC Issue (or BTC Material Issue)           BTC issues, including the network fee of a transfer (utils/fee.py)
    BTC Mining / BTC Premium Received /
    BTC Put Exercised  (and the plain names)    BTC receipts, each with its own revenue account

A BTC entry type holds BTC rows only, so a BTC transfer is never mixed with ordinary stock. Other Material Issues
are not affected."""

import frappe
from frappe import _

from gdl_custom_app.btc.receipts import RECEIPT_TYPES, get_settings, is_btc_row

TRANSFER_TYPE = "BTC Transfer"
ISSUE_TYPE = "BTC Issue"
ISSUE_TYPES = (ISSUE_TYPE, "BTC Material Issue")  # the second is the earlier name
BTC_ENTRY_TYPES = {TRANSFER_TYPE, *ISSUE_TYPES, *RECEIPT_TYPES}


def validate_entry_type(doc, method=None):
	"""Stock Entry validate."""
	settings = get_settings()
	if not settings.enable_btc_rules:
		return

	rows = doc.get("items") or []
	btc_rows = [r for r in rows if is_btc_row(settings, r)]

	if doc.get("purpose") == "Material Transfer" and btc_rows and doc.stock_entry_type != TRANSFER_TYPE:
		frappe.throw(
			_("Row #{0}: BTC is transferred with the Stock Entry Type {1}, not {2}.").format(
				btc_rows[0].idx, frappe.bold(TRANSFER_TYPE), frappe.bold(doc.stock_entry_type)
			)
		)

	if doc.stock_entry_type in BTC_ENTRY_TYPES:
		for row in rows:
			if not is_btc_row(settings, row):
				frappe.throw(
					_("Row #{0}: Stock Entry Type {1} is for the BTC item only.").format(
						row.idx, frappe.bold(doc.stock_entry_type)
					)
				)
