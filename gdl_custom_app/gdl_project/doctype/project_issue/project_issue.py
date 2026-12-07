"""Project Issue: issue and risk register of a project. Critical items alert the Project Manager at once, feed the
Critical Issues card of the project dashboard and are escalated when they stay open."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate, nowdate

OPEN = ("Open", "In Progress")


class ProjectIssue(Document):
	def validate(self):
		if self.task and frappe.db.get_value("Task", self.task, "project") != self.project:
			frappe.throw(_("Task {0} does not belong to project {1}.").format(self.task, self.project))
		if self.due_date and self.raised_on and getdate(self.due_date) < getdate(self.raised_on):
			frappe.throw(_("Due Date cannot be before Raised On."))
		if self.status == "Closed":
			self.closed_on = self.closed_on or nowdate()
		else:
			self.closed_on = None

	def on_update(self):
		became_critical = self.severity == "Critical" and (
			self.is_new() or self.has_value_changed("severity") or self.flags.get("in_insert")
		)
		if became_critical and self.status in OPEN:
			from gdl_custom_app.gdl_project.alerts import notify, project_manager

			notify(
				[project_manager(self.project), self.responsible],
				_("Critical {0} on project {1}: {2}").format(_(self.issue_type), self.project, self.subject),
				self,
			)
