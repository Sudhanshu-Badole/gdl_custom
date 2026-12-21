import frappe
from hrms.hr.doctype.employee_separation.employee_separation import EmployeeSeparation


class CustomEmployeeSeparation(EmployeeSeparation):
	"""Clearance is a tick list on the form, so submitting opens no Project and no Tasks."""

	def on_submit(self):
		self.db_set("boarding_status", "Completed")

	def on_update_after_submit(self):
		pass

	def on_cancel(self):
		# separations submitted before the tick list still own a project and tasks
		if self.project:
			super().on_cancel()
