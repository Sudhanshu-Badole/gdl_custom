"""Project Budget Utilization (Budget vs Actual): original and revised budget, actual cost, open commitments, variance
and remaining budget of GDL projects, by Cost Category and Fiscal Year, or totalled per project or department."""

import frappe
from frappe import _
from frappe.utils import flt

from gdl_custom_app.gdl_project import budget

GROUPS = ("Cost Category", "Project", "Department")


def execute(filters=None):
	filters = frappe._dict(filters or {})
	group = filters.group_by if filters.group_by in GROUPS else "Cost Category"
	return columns(group), data(filters, group)


def columns(group):
	cols = []
	if group != "Department":
		cols += [
			{"fieldname": "project", "label": _("Project"), "fieldtype": "Link", "options": "Project", "width": 140},
			{"fieldname": "project_name", "label": _("Project Name"), "fieldtype": "Data", "width": 180},
		]
	cols.append(
		{"fieldname": "department", "label": _("Department"), "fieldtype": "Link", "options": "Department", "width": 140}
	)
	if group == "Cost Category":
		cols += [
			{
				"fieldname": "cost_category",
				"label": _("Cost Category"),
				"fieldtype": "Link",
				"options": "Project Cost Category",
				"width": 140,
			},
			{"fieldname": "fiscal_year", "label": _("Fiscal Year"), "fieldtype": "Link", "options": "Fiscal Year", "width": 100},
		]
	money = lambda name, label: {"fieldname": name, "label": label, "fieldtype": "Currency", "width": 130}  # noqa: E731
	cols += [
		money("original", _("Original Budget")),
		money("revised", _("Revised Budget")),
		money("actual", _("Actual Cost")),
		money("committed", _("Committed")),
		money("variance", _("Budget Variance")),
		{"fieldname": "variance_percent", "label": _("Variance %"), "fieldtype": "Percent", "width": 90, "disable_total": True},
		money("remaining", _("Remaining Budget")),
		{"fieldname": "used_percent", "label": _("Used %"), "fieldtype": "Percent", "width": 80, "disable_total": True},
	]
	return cols


def data(filters, group):
	conditions = {"custom_is_gdl_project": 1}
	for field in ("company", "department"):
		if filters.get(field):
			conditions[field] = filters.get(field)
	if filters.project:
		conditions["name"] = filters.project
	projects = {
		p.name: p
		for p in frappe.get_all("Project", filters=conditions, fields=["name", "project_name", "department"])
	}
	if not projects:
		return []

	rows = {}
	for (project, category, fy), v in budget.summarize(projects, filters.company).items():
		if filters.fiscal_year and fy != filters.fiscal_year:
			continue
		if filters.cost_category and category != filters.cost_category:
			continue
		p = projects[project]
		key = {
			"Cost Category": (project, category, fy),
			"Project": (project,),
			"Department": (p.department or "",),
		}[group]
		row = rows.setdefault(
			key,
			{
				"project": project if group != "Department" else None,
				"project_name": p.project_name if group != "Department" else None,
				"department": p.department,
				"cost_category": category if group == "Cost Category" else None,
				"fiscal_year": fy if group == "Cost Category" else None,
				"original": 0.0,
				"revised": 0.0,
				"actual": 0.0,
				"committed": 0.0,
			},
		)
		for k in ("original", "revised", "actual", "committed"):
			row[k] += v[k]

	out = []
	for key in sorted(rows, key=lambda k: tuple(str(x or "") for x in k)):
		row = rows[key]
		revised = row["revised"]
		row["variance"] = revised - row["actual"]
		row["variance_percent"] = flt(row["variance"] / revised * 100, 1) if revised else None
		row["remaining"] = revised - row["actual"] - row["committed"]
		used = row["actual"] + row["committed"]
		row["used_percent"] = flt(used / revised * 100, 1) if revised else (None if not used else 100.0)
		if filters.only_overruns and not (used > revised + 0.005):
			continue
		out.append(row)
	return out
