import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, nowdate

from gdl_custom_app.gdl_budget import engine


class BudgetTransfer(Document):
	def validate(self):
		if self.source_cost_center == self.destination_cost_center:
			frappe.throw(_("Source and destination cost centers must be different."))
		if flt(self.amount) <= 0:
			frappe.throw(_("Transfer amount must be greater than zero."))
		mapped = frappe.db.get_value(
			"Budget GL Mapping", {"company": self.company, "gl_account": self.gl_account, "enabled": 1}, "budget_category"
		)
		if mapped != self.budget_category:
			frappe.throw(_("Account {0} is not mapped to the {1} budget category.").format(self.gl_account, self.budget_category))
		for cc in (self.source_cost_center, self.destination_cost_center):
			if not engine._find_item(self.company, self.fiscal_year, cc, self.gl_account):
				frappe.throw(
					_("No approved budget exists for {0} under {1} Cost Center in {2}.").format(
						frappe.bold(self.gl_account), frappe.bold(cc), self.fiscal_year
					)
				)
		if self.docstatus == 0:
			pos = engine.get_position(self.company, self.fiscal_year, self.source_cost_center, self.gl_account)
			self.source_available = pos.available
			self.check_source(pos)

	def check_source(self, pos):
		if flt(self.amount) > flt(pos.available) + 1e-6:
			frappe.throw(
				_("Source Cost Center {0} has only {1} available for {2}; cannot transfer {3}.").format(
					frappe.bold(self.source_cost_center), flt(pos.available, 2), self.gl_account, flt(self.amount, 2)
				)
			)

	def before_submit(self):
		self.approved_by = frappe.session.user
		self.approval_date = nowdate()

	def on_submit(self):
		# lock both allocation items in a fixed order so two transfers can never deadlock
		for cc in sorted((self.source_cost_center, self.destination_cost_center)):
			engine._find_item(self.company, self.fiscal_year, cc, self.gl_account, lock=True)
		self.check_source(engine.get_position(self.company, self.fiscal_year, self.source_cost_center, self.gl_account, lock=True))
		engine.adjust_budget(self.company, self.fiscal_year, self.source_cost_center, self.gl_account, -flt(self.amount))
		engine.adjust_budget(self.company, self.fiscal_year, self.destination_cost_center, self.gl_account, flt(self.amount))

	def on_cancel(self):
		for cc in sorted((self.source_cost_center, self.destination_cost_center)):
			engine._find_item(self.company, self.fiscal_year, cc, self.gl_account, lock=True)
		pos = engine.get_position(self.company, self.fiscal_year, self.destination_cost_center, self.gl_account, lock=True)
		if flt(self.amount) > flt(pos.available) + 1e-6:
			frappe.throw(
				_("Cannot cancel: the destination cost center has already used part of the transferred budget (available {0}).").format(
					flt(pos.available, 2)
				)
			)
		engine.adjust_budget(self.company, self.fiscal_year, self.destination_cost_center, self.gl_account, -flt(self.amount))
		engine.adjust_budget(self.company, self.fiscal_year, self.source_cost_center, self.gl_account, flt(self.amount))
