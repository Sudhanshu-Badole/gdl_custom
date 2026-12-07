"""Active Projects: live GDL projects with stage, owner, schedule, progress (actual vs planned) and budget consumed."""

import frappe
from frappe import _
from frappe.utils import date_diff, flt, getdate, nowdate

from gdl_custom_app.gdl_project import budget, tasks
from gdl_custom_app.gdl_project.alerts import LIVE_STAGES


def execute(filters=None):
	filters = frappe._dict(filters or {})
	return columns(), data(filters)


def columns():
	return [
		{"fieldname": "project", "label": _("Project"), "fieldtype": "Link", "options": "Project", "width": 140},
		{"fieldname": "project_name", "label": _("Project Name"), "fieldtype": "Data", "width": 200},
		{"fieldname": "project_type", "label": _("Type"), "fieldtype": "Link", "options": "Project Type", "width": 140},
		{"fieldname": "stage", "label": _("Stage"), "fieldtype": "Data", "width": 100},
		{"fieldname": "priority", "label": _("Priority"), "fieldtype": "Data", "width": 80},
		{"fieldname": "project_manager", "label": _("Project Manager"), "fieldtype": "Link", "options": "User", "width": 150},
		{"fieldname": "department", "label": _("Department"), "fieldtype": "Link", "options": "Department", "width": 130},
		{"fieldname": "start_date", "label": _("Start"), "fieldtype": "Date", "width": 95},
		{"fieldname": "end_date", "label": _("End"), "fieldtype": "Date", "width": 95},
		{"fieldname": "days_to_end", "label": _("Days to End"), "fieldtype": "Int", "width": 90},
		{"fieldname": "progress", "label": _("Progress %"), "fieldtype": "Percent", "width": 90},
		{"fieldname": "planned_progress", "label": _("Planned %"), "fieldtype": "Percent", "width": 90},
		{"fieldname": "progress_variance", "label": _("Progress Variance"), "fieldtype": "Float", "precision": 1, "width": 90},
		{"fieldname": "overdue_tasks", "label": _("Overdue Tasks"), "fieldtype": "Int", "width": 90},
		{"fieldname": "revised_budget", "label": _("Revised Budget"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "used", "label": _("Budget Consumed"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "used_percent", "label": _("Consumed %"), "fieldtype": "Percent", "width": 90},
		{"fieldname": "critical_issues", "label": _("Critical / High Issues"), "fieldtype": "Int", "width": 90},
	]


def data(filters):
	conditions = {"custom_is_gdl_project": 1, "custom_project_stage": filters.stage or ["in", LIVE_STAGES]}
	for field, filter_name in (
		("company", "company"),
		("project_type", "project_type"),
		("custom_project_manager", "project_manager"),
		("priority", "priority"),
		("department", "department"),
	):
		if filters.get(filter_name):
			conditions[field] = filters.get(filter_name)
	projects = frappe.get_all(
		"Project",
		filters=conditions,
		fields=[
			"name",
			"project_name",
			"project_type",
			"custom_project_stage",
			"priority",
			"custom_project_manager",
			"department",
			"expected_start_date",
			"expected_end_date",
			"percent_complete",
			"percent_complete_method",
			"company",
		],
		order_by="expected_end_date",
	)
	priorities = ["Critical", "High", "Medium", "Low"]
	projects.sort(key=lambda p: priorities.index(p.priority) if p.priority in priorities else len(priorities))
	if not projects:
		return []
	names = [p.name for p in projects]
	today = getdate(nowdate())

	totals = {}
	for (project, _category, _fy), v in budget.summarize(names, filters.company).items():
		t = totals.setdefault(project, {"revised": 0.0, "used": 0.0})
		t["revised"] += v["revised"]
		t["used"] += v["actual"] + v["committed"]

	task_rows = {}
	for t in frappe.get_all(
		"Task",
		filters={"project": ["in", names], "is_group": 0, "is_template": 0, "status": ["!=", "Cancelled"]},
		fields=["project", "status", "task_weight", "exp_start_date", "exp_end_date"],
	):
		task_rows.setdefault(t.project, []).append(t)

	issues = dict(
		frappe.db.sql(
			"""select project, count(*) from `tabProject Issue`
			where project in %s and status in ('Open', 'In Progress') and severity in ('Critical', 'High')
			group by project""",
			(tuple(names),),
		)
	)

	out = []
	for p in projects:
		project_tasks = task_rows.get(p.name, [])
		planned = tasks.planned_progress(p, project_tasks, today)
		t = totals.get(p.name, {"revised": 0.0, "used": 0.0})
		out.append(
			{
				"project": p.name,
				"project_name": p.project_name,
				"project_type": p.project_type,
				"stage": _(p.custom_project_stage),
				"priority": _(p.priority) if p.priority else "",
				"project_manager": p.custom_project_manager,
				"department": p.department,
				"start_date": p.expected_start_date,
				"end_date": p.expected_end_date,
				"days_to_end": date_diff(p.expected_end_date, today) if p.expected_end_date else None,
				"progress": flt(p.percent_complete, 1),
				"planned_progress": planned,
				"progress_variance": flt(flt(p.percent_complete) - planned, 1),
				"overdue_tasks": sum(1 for task in project_tasks if tasks.is_overdue(task, today)),
				"revised_budget": t["revised"],
				"used": t["used"],
				"used_percent": flt(t["used"] / t["revised"] * 100, 1) if t["revised"] else None,
				"critical_issues": issues.get(p.name, 0),
			}
		)
	return out
