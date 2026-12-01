from frappe.model.document import Document


class BudgetUtilization(Document):
	"""System-written ledger. Rows are created and replaced by gdl_budget.engine only."""
