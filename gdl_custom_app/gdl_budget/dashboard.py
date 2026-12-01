"""Number-card and chart data for the GDL Budget workspace (management dashboard)."""

import frappe
from frappe import _
from frappe.utils import flt

from gdl_custom_app.gdl_budget import engine, report_utils

METRIC_LABELS = {"approved": "Approved", "actual": "Actual", "commitment": "Commitment", "available": "Available"}


def _rows(budget_type=None):
	company = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value("Global Defaults", "default_company")
	if not company:
		return [], None
	try:
		fiscal_year = engine.fiscal_year_for(frappe.utils.nowdate(), company)
	except Exception:
		return [], company
	filters = frappe._dict(company=company, fiscal_year=fiscal_year, budget_type=budget_type)
	return report_utils.get_budget_rows(filters), company


@frappe.whitelist()
def get_card_value(filters=None):
	"""Custom number card: totals per budget type / metric and exceeded / near-limit counts."""
	filters = frappe.parse_json(filters) or {}
	metric = filters.get("metric")
	rows, company = _rows(filters.get("budget_type"))
	if metric in ("exceeded_count", "near_limit_count"):
		near = flt(engine.get_settings().near_limit_percent) or 80
		if metric == "exceeded_count":
			count = sum(1 for r in rows if r["utilization"] > 100 or r["available"] < 0)
		else:
			count = sum(1 for r in rows if near <= r["utilization"] <= 100 and r["available"] >= 0)
		return {"value": count, "fieldtype": "Int"}
	return {
		"value": sum(flt(r[metric]) for r in rows),
		"fieldtype": "Currency",
		"options": engine.get_company_currency(company) if company else None,
	}


@frappe.whitelist()
def get_top_cost_centers(filters=None, limit=10):
	rows, _company = _rows()
	rows = report_utils.group_rows(rows, ("cost_center",))
	top = sorted(rows, key=lambda r: r["utilization"], reverse=True)[: int(limit)]
	return {
		"labels": [r["cost_center"] for r in top],
		"datasets": [{"name": _("Utilization %"), "values": [flt(r["utilization"], 1) for r in top]}],
	}
