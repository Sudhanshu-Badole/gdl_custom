import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt


class GDLProjectSettings(Document):
	def validate(self):
		if not 0 < flt(self.budget_alert_percent) <= 100:
			frappe.throw(_("Budget Alert at (%) must be between 1 and 100."))
		for field in ("reminder_days", "approval_reminder_days", "escalation_days"):
			if cint(self.get(field)) < 0:
				frappe.throw(_("{0} cannot be negative.").format(_(self.meta.get_label(field))))
