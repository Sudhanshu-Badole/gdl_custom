from gdl_custom_app.gdl_budget import report_utils as ru


def execute(filters=None):
	filters = filters or {}
	columns, data = ru.budget_vs_actual(filters, show=("gl_account",), by=("gl_account",), force_type="Inventory")
	return columns, data, None, None
