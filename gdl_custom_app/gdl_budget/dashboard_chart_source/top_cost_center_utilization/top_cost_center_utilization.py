import frappe
from frappe.utils.dashboard import cache_source

from gdl_custom_app.gdl_budget.dashboard import get_top_cost_centers


@frappe.whitelist()
@cache_source
def get_data(
	chart_name=None,
	chart=None,
	no_cache=None,
	filters=None,
	from_date=None,
	to_date=None,
	timespan=None,
	time_interval=None,
	heatmap_year=None,
):
	return get_top_cost_centers(filters)
