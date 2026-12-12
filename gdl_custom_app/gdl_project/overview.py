"""Data of the GDL Project page: the dashboard cards (Overall Progress, Budget Used, Next Milestone, Pending
Approvals, Critical Issues) and the short summaries of the Planning & Progress, Budget & Cost and Issues & Risks
tabs. Each summary links to the full list of its transactions."""

import frappe
from frappe.utils import flt, getdate, nowdate

from gdl_custom_app.gdl_project import budget, tasks

PROGRESS_ROWS = 12
SEVERITY_ORDER = ["Critical", "High", "Medium", "Low"]


@frappe.whitelist()
def get_overview(project):
	frappe.has_permission("Project", "read", project, throw=True)
	doc = frappe.get_doc("Project", project)
	today = getdate(nowdate())
	task_list = tasks.get_tasks(project)

	planned = tasks.planned_progress(doc, task_list, today)
	actual = flt(doc.percent_complete, 1)
	milestones = [
		{
			"name": t.name,
			"subject": t.subject,
			"planned": t.exp_end_date,
			"completed_on": t.completed_on,
			"responsible": t.custom_responsible,
			"status": tasks.milestone_status(t, today),
		}
		for t in task_list
		if t.is_milestone
	]
	open_milestones = [m for m in milestones if m["status"] not in ("Achieved", "Achieved Late")]
	overdue = [t for t in task_list if tasks.is_overdue(t, today)]

	return {
		"currency": frappe.get_cached_value("Company", doc.company, "default_currency") if doc.company else None,
		"progress": {"actual": actual, "planned": planned, "variance": flt(actual - planned, 1)},
		"tasks": {
			"total": len(task_list),
			"completed": sum(1 for t in task_list if t.status == "Completed"),
			"ongoing": sum(1 for t in task_list if t.status in ("Working", "Pending Review") and t not in overdue),
			"overdue": len(overdue),
			"not_started": sum(1 for t in task_list if t.status == "Open" and t not in overdue),
		},
		"overdue_tasks": [
			{
				"name": t.name,
				"subject": t.subject,
				"due": t.exp_end_date,
				"status": t.status,
				"priority": t.priority,
				"responsible": t.custom_responsible,
			}
			for t in overdue[:10]
		],
		"milestones": milestones,
		"next_milestone": open_milestones[0] if open_milestones else None,
		"budget": budget.project_summary(project) if frappe.has_permission("Project Budget", "read") else None,
		"issues": _issues(project),
		"pending_approvals": pending_approvals(project),
		"progress_history": [
			{
				"date": r.log_date,
				"planned": flt(r.planned_progress, 1),
				"actual": flt(r.actual_progress, 1),
				"variance": flt(r.variance, 1),
			}
			for r in sorted(doc.get("custom_progress_history") or [], key=lambda r: getdate(r.log_date))[
				-PROGRESS_ROWS:
			]
		],
	}


def _issues(project):
	if not frappe.has_permission("Project Issue", "read"):
		return {"open": [], "critical": 0, "risks": 0}
	rows = frappe.get_all(
		"Project Issue",
		filters={"project": project, "status": ["in", ["Open", "In Progress"]]},
		fields=["name", "subject", "issue_type", "severity", "status", "responsible", "due_date"],
		order_by="due_date",
	)
	rows.sort(key=lambda r: SEVERITY_ORDER.index(r.severity) if r.severity in SEVERITY_ORDER else len(SEVERITY_ORDER))
	return {
		"open": rows,
		# the dashboard shows only the matters needing immediate attention
		"critical": sum(1 for r in rows if r.severity in ("Critical", "High")),
		"risks": sum(1 for r in rows if r.issue_type == "Risk"),
	}


def pending_approvals(project, user=None):
	"""Open workflow actions on this project's BOQs, budgets and capitalizations that the user can act on. The
	project's own stage changes (Start Execution, Put On Hold ...) are not approvals."""
	user = user or frappe.session.user
	refs = []
	for doctype in ("Project BOQ", "Project Budget", "Project Budget Revision", "Project Capitalization"):
		refs += [(doctype, n) for n in frappe.get_all(doctype, filters={"project": project, "docstatus": 0}, pluck="name")]
	if not refs:
		return []
	roles = frappe.get_roles(user)
	condition = " or ".join(["(wa.reference_doctype = %s and wa.reference_name = %s)"] * len(refs))
	return frappe.db.sql(
		f"""select wa.reference_doctype as doctype, wa.reference_name as name, wa.workflow_state as state,
			wa.creation
		from `tabWorkflow Action` wa join `tabWorkflow Action Permitted Role` r on r.parent = wa.name
		where wa.status = 'Open' and r.role in %s and ({condition})
		group by wa.name
		order by wa.creation""",
		(tuple(roles), *[v for ref in refs for v in ref]),
		as_dict=True,
	)
