"""Project Budget: Project -> Cost Category -> Financial Year (-> Month), approved before execution.

The original amounts are fixed once the budget is approved; later changes go through Project Budget Revision, which
moves only the revised amounts, so original and revised budget both stay available for audit and reporting."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.naming import getseries
from frappe.utils import add_months, flt, get_first_day, getdate

from gdl_custom_app.gdl_project.project import CLOSED_STAGES, get_stage


class ProjectBudget(Document):
	def autoname(self):
		prefix = f"PB-{self.project}-"
		self.name = prefix + getseries(prefix, 2)

	def validate(self):
		self.validate_project()
		self.validate_lines()
		self.validate_months()
		if self.docstatus == 0:
			for row in self.items:
				row.revised_amount = row.original_amount
		set_totals(self)

	def validate_project(self):
		stage = get_stage(self.project)
		if not stage or not stage.custom_is_gdl_project:
			frappe.throw(_("Project {0} is not a GDL project.").format(frappe.bold(self.project)))
		if stage.custom_project_stage in CLOSED_STAGES:
			frappe.throw(
				_("Project {0} is {1}: it takes no new budget.").format(
					frappe.bold(self.project), _(stage.custom_project_stage)
				)
			)
		other = frappe.db.get_value(
			"Project Budget", {"project": self.project, "docstatus": ["<", 2], "name": ["!=", self.name]}
		)
		if other:
			frappe.throw(
				_("Project {0} already has Project Budget {1}. Change it with a Project Budget Revision.").format(
					frappe.bold(self.project), frappe.bold(other)
				),
				title=_("Budget Exists"),
			)

	def validate_lines(self):
		seen = set()
		for row in self.items:
			key = (row.cost_category, row.fiscal_year)
			if key in seen:
				frappe.throw(
					_("Row {0}: {1} / {2} appears twice. Keep one line per Cost Category and Fiscal Year.").format(
						row.idx, row.cost_category, row.fiscal_year
					)
				)
			seen.add(key)
			if flt(row.original_amount) <= 0:
				frappe.throw(_("Row {0}: the budget amount must be greater than zero.").format(row.idx))
			if frappe.db.get_value("Project Cost Category", row.cost_category, "disabled"):
				frappe.throw(_("Row {0}: Cost Category {1} is disabled.").format(row.idx, row.cost_category))

	def validate_months(self):
		lines = {(r.cost_category, r.fiscal_year): flt(r.original_amount) for r in self.items}
		split, seen = {}, set()
		for row in self.monthly:
			key = (row.cost_category, row.fiscal_year)
			if key not in lines:
				frappe.throw(
					_("Monthly row {0}: there is no budget line for {1} / {2}.").format(row.idx, *key)
				)
			start, end = fiscal_year_dates(row.fiscal_year)
			row.month = get_first_day(row.month)
			if not (get_first_day(start) <= getdate(row.month) <= end):
				frappe.throw(
					_("Monthly row {0}: {1} is outside fiscal year {2}.").format(
						row.idx, getdate(row.month).strftime("%b %Y"), row.fiscal_year
					)
				)
			if (key, row.month) in seen:
				frappe.throw(_("Monthly row {0}: the month appears twice for {1} / {2}.").format(row.idx, *key))
			seen.add((key, row.month))
			split[key] = split.get(key, 0.0) + flt(row.amount)
		for key, amount in split.items():
			if abs(amount - lines[key]) > 0.01:
				frappe.throw(
					_("The months of {0} / {1} add up to {2}, but the line is {3}.").format(
						key[0], key[1], frappe.format(amount, "Currency"), frappe.format(lines[key], "Currency")
					),
					title=_("Monthly Split Does Not Match"),
				)

	@frappe.whitelist()
	def split_evenly(self):
		"""Spread every line evenly over the months of its fiscal year that fall within the project dates."""
		project = frappe.db.get_value(
			"Project", self.project, ["expected_start_date", "expected_end_date"], as_dict=True
		)
		self.set("monthly", [])
		for row in self.items:
			start, end = fiscal_year_dates(row.fiscal_year)
			if project and project.expected_start_date:
				start = max(start, getdate(project.expected_start_date))
			if project and project.expected_end_date:
				end = min(end, getdate(project.expected_end_date))
			months = []
			month = get_first_day(start)
			while month <= end:
				months.append(month)
				month = add_months(month, 1)
			if not months:
				continue
			share = flt(flt(row.original_amount) / len(months), 2)
			for i, month in enumerate(months):
				amount = share if i < len(months) - 1 else flt(row.original_amount) - share * (len(months) - 1)
				self.append(
					"monthly",
					{"cost_category": row.cost_category, "fiscal_year": row.fiscal_year, "month": month, "amount": amount},
				)


def fiscal_year_dates(fiscal_year):
	start, end = frappe.get_cached_value("Fiscal Year", fiscal_year, ["year_start_date", "year_end_date"])
	return getdate(start), getdate(end)


def set_totals(doc):
	doc.total_original = sum(flt(r.original_amount) for r in doc.items)
	doc.total_revised = sum(flt(r.revised_amount) for r in doc.items)
