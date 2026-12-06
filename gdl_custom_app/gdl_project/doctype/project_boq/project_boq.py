import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.naming import getseries

from gdl_custom_app.gdl_project import boq
from gdl_custom_app.gdl_project.project import validate_cwip_account


class ProjectBOQ(Document):
	def autoname(self):
		# BOQ-<project>-01, -02 ... per project ("format:" autonames would share one site-wide counter)
		prefix = f"BOQ-{self.project}-"
		self.name = prefix + getseries(prefix, 2)

	def validate(self):
		boq.validate_project(self)
		boq.set_line_values(self)
		if self.cwip_account:
			validate_cwip_account(self.cwip_account, self.company)
		if not self.boq_title:
			self.boq_title = f"{self.segregation} BOQ - {self.project_name or self.project}"
		# nothing can be ordered against a BOQ before it is approved (validate does not run after submit)
		for row in self.items:
			row.balance_qty = row.qty

	def before_submit(self):
		if not self.cwip_account:
			frappe.throw(
				_("Set the CWIP Account before the BOQ is approved: bills for its non-stock items are charged to it."),
				title=_("CWIP Account Required"),
			)

	# Cancelling is blocked by Frappe while a submitted purchase document links to this BOQ.
