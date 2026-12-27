import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate

from gdl_custom_app.btc import usd_valuation
from gdl_custom_app.btc.balance import get_restricted_qty
from gdl_custom_app.btc.exchange import get_btn_rate


def execute(filters=None):
	filters = frappe._dict(filters or {})
	as_of = getdate(filters.posting_date or nowdate())
	item = filters.item_code or frappe.db.get_single_value("GDL Setting", "btc_item")
	cond, params = "", {"company": filters.company, "item": item, "as_of": as_of}
	for f, c in (("warehouse", "warehouse"), ("zone", "zone"), ("wallet", "wallet")):
		if filters.get(f):
			cond += f" and {c} = %({f})s"
			params[f] = filters[f]

	# the stock ledger is in the company currency (USD): the BTN value converts every movement at the USD to BTN
	# rate of its posting date
	movements = frappe.db.sql(
		f"""select warehouse, zone, wallet, posting_date, actual_qty > 0 as is_in, sum(actual_qty) as qty,
		sum(stock_value_difference) as usd_change
		from `tabStock Ledger Entry`
		where company=%(company)s and item_code=%(item)s and is_cancelled=0 and posting_date <= %(as_of)s{cond}
		group by warehouse, zone, wallet, posting_date, is_in""",
		params, as_dict=True,
	)
	by_place, missing = {}, False
	for m in movements:
		try:
			rate = get_btn_rate(m.posting_date, "for_buying" if m.is_in else "for_selling")
		except frappe.ValidationError:
			frappe.clear_messages()
			rate, missing = 0, True
		r = by_place.setdefault(
			(m.warehouse, m.zone, m.wallet),
			frappe._dict(warehouse=m.warehouse, zone=m.zone, wallet=m.wallet, qty=0.0, btn_value=0.0, last_date=None),
		)
		r.qty += flt(m.qty)
		r.btn_value += flt(m.usd_change) * rate
		r.last_date = max(r.last_date or m.posting_date, m.posting_date)
	rows = [r for _k, r in sorted(by_place.items(), key=lambda kv: tuple(x or "" for x in kv[0])) if round(r.qty, 8) != 0]
	if missing:
		frappe.msgprint(
			_("Some movements have no USD to BTN rate in Currency Exchange; their BTN value is left out."), indicator="orange"
		)
	_q, _v, avg = usd_valuation.get_usd_balance(filters.company, item, f"{as_of} 23:59:59")
	zone_cc = dict(frappe.get_all("Internal Zone", fields=["name", "default_cost_center"], as_list=True))
	wallet_info = {w.name: w for w in frappe.get_all("BTC Wallet", fields=["name", "custodian", "category"])}
	for r in rows:
		r.restricted = get_restricted_qty(item, r.warehouse, r.zone, r.wallet, as_of) if r.zone and r.wallet else 0
		r.available = flt(r.qty - r.restricted, 9)
		r.cost_center = zone_cc.get(r.zone)
		r.custodian = (wallet_info.get(r.wallet) or {}).get("custodian")
		r.btn_rate = flt(r.btn_value / r.qty, 4) if r.qty else 0
		r.usd_rate = avg
		r.usd_value = flt(r.qty * avg, 4)
	if rows:
		rows.append(total_row(rows))
	columns = [
		{"fieldname": "warehouse", "label": _("Warehouse"), "fieldtype": "Link", "width": 160, "options": "Warehouse"},
		{"fieldname": "zone", "label": _("Zone"), "fieldtype": "Link", "width": 120, "options": "Internal Zone"},
		{"fieldname": "cost_center", "label": _("Zone Cost Center (current)"), "fieldtype": "Link", "width": 160, "options": "Cost Center"},
		{"fieldname": "custodian", "label": _("Custodian"), "fieldtype": "Link", "width": 120, "options": "BTC Custodian"},
		{"fieldname": "wallet", "label": _("Wallet"), "fieldtype": "Link", "width": 120, "options": "BTC Wallet"},
		{"fieldname": "qty", "label": _("BTC Quantity"), "fieldtype": "Float", "width": 130, "precision": 8},
		{"fieldname": "restricted", "label": _("Restricted Quantity"), "fieldtype": "Float", "width": 130, "precision": 8},
		{"fieldname": "available", "label": _("Available Quantity"), "fieldtype": "Float", "width": 130, "precision": 8},
		{"fieldname": "btn_value", "label": _("BTN Valuation"), "fieldtype": "Currency", "precision": 2, "width": 140},
		{"fieldname": "btn_rate", "label": _("BTN Cost per BTC"), "fieldtype": "Currency", "precision": 2, "width": 140},
		{"fieldname": "usd_value", "label": _("USD Valuation"), "fieldtype": "Float", "width": 130, "precision": 2},
		{"fieldname": "usd_rate", "label": _("USD Cost per BTC"), "fieldtype": "Float", "width": 130, "precision": 2},
		{"fieldname": "last_date", "label": _("Last Transaction"), "fieldtype": "Date", "width": 120},
	]
	return columns, rows


def total_row(rows):
	"""Bold total line: quantities and values summed, per-BTC costs = value / qty."""
	total = frappe._dict(warehouse=_("Total"), bold=1)
	for f in ("qty", "restricted", "available", "btn_value", "usd_value"):
		total[f] = flt(sum(flt(r.get(f)) for r in rows), 8 if f in ("qty", "restricted", "available") else 4)
	total.btn_rate = flt(total.btn_value / total.qty, 4) if total.qty else 0
	total.usd_rate = flt(total.usd_value / total.qty, 4) if total.qty else 0
	return total
