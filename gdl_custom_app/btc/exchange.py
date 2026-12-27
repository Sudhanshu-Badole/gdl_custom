"""USD -> company-currency rate (1 when the company currency is USD) and the USD -> BTN reporting rate from ERPNext's Currency Exchange master.

Uses the same filters as erpnext.setup.utils.get_exchange_rate (latest entry on
or before the date, optional for_buying / for_selling flag, stale-rate window)
but never calls the external rate API and never returns 0 or a "current" rate:
a missing rate is an error so the user fixes the master data.
"""

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate

USD = "USD"


def get_usd_rate(posting_date, side=None, company=None):
	"""Return the USD->company currency rate for posting_date.

	side: "for_buying" (receipts/purchases), "for_selling" (sales) or None.
	"""
	company_currency = frappe.get_cached_value(
		"Company", company or frappe.defaults.get_user_default("Company"), "default_currency"
	)
	if company_currency == USD:
		return 1.0

	posting_date = getdate(posting_date)
	filters = [
		["date", "<=", posting_date],
		["from_currency", "=", USD],
		["to_currency", "=", company_currency],
	]
	if side in ("for_buying", "for_selling"):
		filters.append([side, "=", 1])

	settings = frappe.get_cached_doc("Accounts Settings")
	if not settings.get("allow_stale"):
		filters.append(["date", ">", add_days(posting_date, -(settings.get("stale_days") or 0))])

	rows = frappe.get_all(
		"Currency Exchange",
		filters=filters,
		fields=["exchange_rate"],
		order_by="date desc, creation desc",
		limit=1,
	)
	if not rows or not flt(rows[0].exchange_rate):
		frappe.throw(
			_("No {0} to {1} exchange rate found on or before {2}{3}. Add it in Currency Exchange.").format(
				USD, company_currency, posting_date, f" ({side})" if side else ""
			),
			title=_("Missing Exchange Rate"),
		)
	return flt(rows[0].exchange_rate)


BTN = "BTN"


def _latest_rate(posting_date, from_currency, to_currency, side=None):
	"""Latest Currency Exchange rate on or before the date (stale-rate window applies); the buying / selling flag is
	preferred but not required, because the master is often entered with one or both flags."""
	settings = frappe.get_cached_doc("Accounts Settings")
	base = [
		["date", "<=", posting_date],
		["from_currency", "=", from_currency],
		["to_currency", "=", to_currency],
	]
	if not settings.get("allow_stale"):
		base.append(["date", ">", add_days(posting_date, -(settings.get("stale_days") or 0))])
	flagged = [[[side, "=", 1]]] if side in ("for_buying", "for_selling") else []
	for extra in flagged + [[]]:
		rows = frappe.get_all(
			"Currency Exchange",
			filters=base + extra,
			fields=["exchange_rate"],
			order_by="date desc, creation desc",
			limit=1,
		)
		if rows and flt(rows[0].exchange_rate):
			return flt(rows[0].exchange_rate)
	return 0.0


def get_btn_rate(posting_date, side=None):
	"""USD -> BTN (Ngultrum) rate, for the BTN value shown beside the USD books.

	The company currency is USD, so the ledger never needs it; it only turns USD amounts into BTN for reporting.
	Reads a USD -> BTN entry, or a BTN -> USD entry (inverted), of the Currency Exchange master."""
	posting_date = getdate(posting_date)
	rate = _latest_rate(posting_date, USD, BTN, side)
	if not rate:
		inverse = _latest_rate(posting_date, BTN, USD, side)
		rate = 1 / inverse if inverse else 0.0
	if not rate:
		frappe.throw(
			_("No {0} to {1} exchange rate found on or before {2}. Add it in Currency Exchange.").format(
				USD, BTN, posting_date
			),
			title=_("Missing Exchange Rate"),
		)
	return rate


@frappe.whitelist()
def get_btn_rate_for_form(posting_date, side=None):
	"""USD -> BTN rate for the BTC forms; 0 (no error) when the master has none yet."""
	try:
		return get_btn_rate(posting_date, side)
	except frappe.ValidationError:
		frappe.clear_messages()
		return 0
