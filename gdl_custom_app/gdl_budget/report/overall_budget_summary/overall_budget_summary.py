from gdl_custom_app.gdl_budget import report_utils as ru


def execute(filters=None):
	filters = filters or {}
	columns, data = ru.budget_vs_actual(filters, show=("budget_type",), by=("budget_type",))
	return columns, data, None, ru.chart_for(data, "budget_type")
