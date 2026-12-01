import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, nowdate

from gdl_custom_app.gdl_budget import engine


class BudgetRevision(Document):
	def validate(self):
		alloc = frappe.db.get_value(
			"Budget Allocation", self.original_budget, ["docstatus", "company", "fiscal_year", "budget_category"], as_dict=True
		)
		if not alloc or alloc.docstatus != 1:
			frappe.throw(_("Budget Allocation {0} must be approved (submitted) before it can be revised.").format(self.original_budget))
		self.company, self.fiscal_year, self.budget_category = alloc.company, alloc.fiscal_year, alloc.budget_category

		item = frappe.db.get_value(
			"Budget Allocation Item",
			{"parent": self.original_budget, "cost_center": self.cost_center, "gl_account": self.gl_account},
			["name", "budget_amount", "adjustment_amount"],
			as_dict=True,
		)
		if not item:
			frappe.throw(
				_("{0} / {1} is not part of Budget Allocation {2}.").format(self.cost_center, self.gl_account, self.original_budget)
			)
		if not flt(self.additional_budget):
			frappe.throw(_("Additional Budget cannot be zero."))
		if self.docstatus == 0:
			self.current_budget = flt(item.budget_amount) + flt(item.adjustment_amount)
		self.revised_budget = flt(self.current_budget) + flt(self.additional_budget)
		if flt(self.revised_budget) < 0:
			frappe.throw(_("The revised budget cannot be negative."))

	def before_submit(self):
		self.approved_by = frappe.session.user
		self.approval_date = nowdate()

	def on_submit(self):
		engine.adjust_budget(self.company, self.fiscal_year, self.cost_center, self.gl_account, self.additional_budget)

	def on_cancel(self):
		engine.adjust_budget(self.company, self.fiscal_year, self.cost_center, self.gl_account, -flt(self.additional_budget))
