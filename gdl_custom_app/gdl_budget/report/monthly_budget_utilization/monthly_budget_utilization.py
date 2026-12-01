from gdl_custom_app.gdl_budget import report_utils as ru


def execute(filters=None):
	filters = filters or {}
	columns, data = ru.monthly_utilization(filters)
	return columns, data, None, None
