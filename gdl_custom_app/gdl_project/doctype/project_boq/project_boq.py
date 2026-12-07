import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.naming import getseries

from gdl_custom_app.gdl_project import boq
from gdl_custom_app.gdl_project.budget import check_boq_budget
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
		before = self.get_doc_before_save()
		if self.workflow_state == "Pending Approval" and (before and before.workflow_state) != "Pending Approval":
			check_boq_budget(self)  # the Budget Validation step

	def before_submit(self):
		if not self.cwip_account:
			frappe.throw(
				_("Set the CWIP Account before the BOQ is approved: bills for its non-stock items are charged to it."),
				title=_("CWIP Account Required"),
			)
		check_boq_budget(self)  # the budget may have been revised since validation

	# Cancelling is blocked by Frappe while a submitted purchase document links to this BOQ.
