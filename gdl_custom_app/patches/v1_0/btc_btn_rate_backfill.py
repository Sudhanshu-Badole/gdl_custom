"""The company currency is USD, so BTC entries posted since then carry a USD to BTN rate of 1 and the BTN value of
the reports equals the USD value. Give those ledger rows the real USD to BTN rate of their posting date and
recompute the BTN value. A date without a rate in Currency Exchange is left as it is."""

import frappe

from gdl_custom_app.btc.exchange import get_btn_rate
from gdl_custom_app.btc.usd_valuation import rebuild


def execute():
	if not frappe.db.exists("DocType", "BTC USD Valuation Ledger"):
		return
	rows = frappe.get_all(
		"BTC USD Valuation Ledger",
		filters={"btn_exchange_rate": ["between", [0, 1]], "is_cancelled": 0},
		fields=["name", "company", "item_code", "posting_date", "posting_datetime", "direction"],
	)
	earliest = {}
	for r in rows:
		try:
			rate = get_btn_rate(r.posting_date, "for_buying" if r.direction == "In" else "for_selling")
		except frappe.ValidationError:
			frappe.clear_messages()
			continue
		frappe.db.set_value("BTC USD Valuation Ledger", r.name, "btn_exchange_rate", rate, update_modified=False)
		key = (r.company, r.item_code)
		earliest[key] = min(earliest.get(key, r.posting_datetime), r.posting_datetime)
	for (company, item_code), when in earliest.items():
		try:
			rebuild(company, item_code, when)
		except Exception:  # never stop the migration: the BTN values are reporting only
			frappe.log_error(title="BTC BTN rate backfill")
