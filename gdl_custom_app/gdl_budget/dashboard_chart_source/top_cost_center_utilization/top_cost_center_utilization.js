frappe.provide("frappe.dashboards.chart_sources");

frappe.dashboards.chart_sources["Top Cost Center Utilization"] = {
	method: "gdl_custom_app.gdl_budget.dashboard_chart_source.top_cost_center_utilization.top_cost_center_utilization.get_data",
	filters: [],
};
