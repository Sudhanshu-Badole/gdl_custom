"""Project Budget Revision: the approved way to change a Project Budget.

On approval the revised amounts of the budget lines are set (new Cost Category / Fiscal Year lines are added with an
original amount of zero); the original budget never changes. Cancelling the latest revision puts the amounts back."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.naming import getseries
from frappe.utils import flt


class ProjectBudgetRevision(Document):
	def autoname(self):
		prefix = f"{self.project_budget}-R"
		self.name = prefix + getseries(prefix, 2)

	def validate(self):
		if frappe.db.get_value("Project Budget", self.project_budget, "docstatus") != 1:
			frappe.throw(_("Only an approved Project Budget can be revised."))
		if not (self.reason or "").strip():
			frappe.throw(_("Enter the Reason for Revision."))
		self.set_current_amounts()

	def before_submit(self):
		# another revision may have been approved since this one was prepared
		self.set_current_amounts()

	def set_current_amounts(self):
		lines = {
			(r.cost_category, r.fiscal_year): r
			for r in frappe.get_all(
				"Project Budget Item",
				filters={"parent": self.project_budget, "parenttype": "Project Budget"},
				fields=["name", "cost_category", "fiscal_year", "revised_amount"],
			)
		}
		seen = set()
		for row in self.items:
			key = (row.cost_category, row.fiscal_year)
			if key in seen:
				frappe.throw(_("Row {0}: {1} / {2} appears twice.").format(row.idx, *key))
			seen.add(key)
			line = lines.get(key)
			row.current_amount = flt(line.revised_amount) if line else 0
			row.budget_item = line.name if line else None
			row.is_new_line = 0 if line else 1
			if flt(row.revised_amount) == flt(row.current_amount) and flt(row.change):
				row.revised_amount = flt(row.current_amount) + flt(row.change)  # an increase / decrease was entered
			if flt(row.revised_amount) < 0:
				frappe.throw(_("Row {0}: the revised amount cannot be negative.").format(row.idx))
			row.change = flt(row.revised_amount) - flt(row.current_amount)
		self.items = [row for row in self.items if flt(row.change)]  # unchanged lines are left out
		if not self.items:
			frappe.throw(_("The revision does not change any amount."))
		for i, row in enumerate(self.items, 1):
			row.idx = i
		self.total_change = sum(flt(row.change) for row in self.items)

	def on_submit(self):
		budget = frappe.get_doc("Project Budget", self.project_budget)
		for row in self.items:
			if row.budget_item:
				frappe.db.set_value("Project Budget Item", row.budget_item, "revised_amount", row.revised_amount)
				continue
			line = frappe.get_doc(
				{
					"doctype": "Project Budget Item",
					"parent": budget.name,
					"parenttype": "Project Budget",
					"parentfield": "items",
					"idx": len(budget.items) + 1,
					"cost_category": row.cost_category,
					"fiscal_year": row.fiscal_year,
					"original_amount": 0,
					"revised_amount": row.revised_amount,
				}
			)
			line.db_insert()
			budget.items.append(line)
			row.db_set("budget_item", line.name)
		update_budget_totals(budget.name)

	def before_cancel(self):
		later = frappe.db.get_value(
			"Project Budget Revision",
			{"project_budget": self.project_budget, "docstatus": 1, "creation": [">", self.creation]},
		)
		if later:
			frappe.throw(
				_("Cancel the later revision {0} first: revisions are undone newest first.").format(frappe.bold(later))
			)

	def on_cancel(self):
		for row in self.items:
			if not row.budget_item:
				continue
			if row.is_new_line:
				frappe.db.delete("Project Budget Item", row.budget_item)
			else:
				frappe.db.set_value("Project Budget Item", row.budget_item, "revised_amount", row.current_amount)
		update_budget_totals(self.project_budget)


def update_budget_totals(budget):
	totals = frappe.db.sql(
		"""select sum(original_amount), sum(revised_amount) from `tabProject Budget Item`
		where parent = %s and parenttype = 'Project Budget'""",
		budget,
	)[0]
	frappe.db.set_value(
		"Project Budget", budget, {"total_original": flt(totals[0]), "total_revised": flt(totals[1])}
	)


@frappe.whitelist()
def get_budget_lines(project_budget):
	"""Current lines of an approved budget, to start a revision from."""
	frappe.has_permission("Project Budget", "read", project_budget, throw=True)
	return frappe.get_all(
		"Project Budget Item",
		filters={"parent": project_budget, "parenttype": "Project Budget"},
		fields=["cost_category", "fiscal_year", "revised_amount as current_amount", "revised_amount"],
		order_by="idx",
	)
