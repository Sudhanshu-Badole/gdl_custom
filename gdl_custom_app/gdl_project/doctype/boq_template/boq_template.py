from frappe.model.document import Document

from gdl_custom_app.gdl_project.boq import set_line_values


class BOQTemplate(Document):
	def validate(self):
		set_line_values(self, require_qty=False)
