"""Project Expense: the costs of a whole project that belong to no single BOQ (TADA, forest clearance, miscellaneous).

The projects manager lists them by Expense Type. Each line is checked against the approved Project Budget of its
Budget Category (blocking), and is counted as committed until the Journal Entry that books it to Capital Work in
Progress is posted. That entry puts the cost on the project's actuals. When the project is capitalized the total is
shared across all of its assets in proportion to their value."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, fmt_money

from gdl_custom_app.gdl_project import budget
from gdl_custom_app.gdl_project.project import CLOSED_STAGES, get_stage

CREATE_ROLES = ("System Manager", "Accounts Manager", "Accounts User", "Projects Manager")


class ProjectExpense(Document):
	def validate(self):
		self.validate_project()
		self.set_defaults()
		self.validate_items()

	def validate_project(self):
		stage = get_stage(self.project)
		if stage and stage.custom_is_gdl_project and stage.custom_project_stage in CLOSED_STAGES:
			frappe.throw(
				_("Project {0} is {1}: it no longer accepts expenses.").format(
					frappe.bold(self.project), _(stage.custom_project_stage)
				)
			)

	def set_defaults(self):
		if not self.company:
			self.company = frappe.db.get_value("Project", self.project, "company")
		if not self.cwip_account and self.company:
			self.cwip_account = frappe.get_cached_value("Company", self.company, "capital_work_in_progress_account")
		if not self.cost_center:
			self.cost_center = frappe.db.get_value("Project", self.project, "cost_center")

	def validate_items(self):
		for row in self.items:
			if flt(row.amount) <= 0:
				frappe.throw(_("Row {0}: the amount must be greater than zero.").format(row.idx))
			if not row.cost_category:
				row.cost_category = frappe.db.get_value("Project Expense Type", row.expense_type, "cost_category")
			if frappe.db.get_value("Project Expense Type", row.expense_type, "disabled"):
				frappe.throw(_("Row {0}: Expense Type {1} is disabled.").format(row.idx, frappe.bold(row.expense_type)))
		self.total_amount = sum(flt(r.amount) for r in self.items)

	def before_submit(self):
		self.check_budget()

	def check_budget(self):
		"""Each Budget Category must have budget left for this document's amount."""
		wanted = {}
		for row in self.items:
			wanted[row.cost_category] = wanted.get(row.cost_category, 0.0) + flt(row.amount)
		if not budget.get_active_budget(self.project):
			frappe.throw(
				_("Project {0} has no approved Project Budget. Expenses are booked within the budget.").format(
					frappe.bold(self.project)
				),
				title=_("No Budget"),
			)
		by_category = category_totals(self.project, self.company, exclude=("Project Expense", self.name))
		currency = frappe.get_cached_value("Company", self.company, "default_currency")
		for category, amount in wanted.items():
			total = by_category.get(category) or {"revised": 0.0, "actual": 0.0, "committed": 0.0}
			left = flt(total["revised"]) - flt(total["actual"]) - flt(total["committed"])
			if amount > left + 0.005:
				frappe.throw(
					_("Budget Category {0}: {1} is more than the budget left, {2}.").format(
						frappe.bold(category), fmt_money(amount, currency=currency), fmt_money(max(left, 0), currency=currency)
					),
					title=_("Over Budget"),
				)

	def before_cancel(self):
		if self.journal_entry and frappe.db.get_value("Journal Entry", self.journal_entry, "docstatus") == 1:
			frappe.throw(_("Cancel Journal Entry {0} first.").format(frappe.bold(self.journal_entry)))

	@frappe.whitelist()
	def create_journal_entry(self, credit_account):
		"""Book the expense to the CWIP account (project and budget category on each row) against `credit_account`."""
		if not set(CREATE_ROLES) & set(frappe.get_roles()):
			frappe.throw(_("Only accounts staff or the projects manager can create the Journal Entry."), frappe.PermissionError)
		if self.docstatus != 1:
			frappe.throw(_("Submit the Project Expense first."))
		if self.journal_entry and frappe.db.get_value("Journal Entry", self.journal_entry, "docstatus") != 2:
			frappe.throw(_("Journal Entry {0} was already created.").format(self.journal_entry))
		je = frappe.new_doc("Journal Entry")
		je.company = self.company
		je.posting_date = self.posting_date
		je.voucher_type = "Journal Entry"
		je.user_remark = _("Project expense {0} of project {1}").format(self.name, self.project)
		for row in self.items:
			je.append(
				"accounts",
				{
					"account": self.cwip_account,
					"debit_in_account_currency": row.amount,
					"project": self.project,
					"cost_center": self.cost_center,
					"custom_cost_category": row.cost_category,
					"user_remark": row.description or row.expense_type,
				},
			)
		je.append(
			"accounts",
			{"account": credit_account, "credit_in_account_currency": self.total_amount, "cost_center": self.cost_center},
		)
		je.insert()
		self.db_set("journal_entry", je.name)
		return je.name


def category_totals(project, company, exclude=None):
	"""{category: {revised, actual, committed}} of a project over all fiscal years."""
	out = {}
	for (_project, category, _fy), v in budget.summarize([project], company, exclude=exclude).items():
		c = out.setdefault(category, {"revised": 0.0, "actual": 0.0, "committed": 0.0})
		for key in c:
			c[key] += v[key]
	return out
