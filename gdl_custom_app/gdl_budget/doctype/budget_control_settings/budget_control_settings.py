import frappe
from frappe.model.document import Document


class BudgetControlSettings(Document):
	def on_update(self):
		frappe.clear_cache(doctype=self.doctype)
