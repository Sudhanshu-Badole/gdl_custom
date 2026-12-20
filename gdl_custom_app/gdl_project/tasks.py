"""Tasks and milestones of GDL projects, and the planned vs actual progress of a project.

ERPNext's Task already holds most of the BBP: status (Open / Working / Pending Review / Overdue / Completed /
Cancelled), progress, weight, dependencies, planned and actual dates and the milestone flag. This adds the
responsible person (who is also assigned the task, so ERPNext's own assignment notification goes out) and the rules
GDL projects need."""

import frappe
from frappe import _
from frappe.utils import date_diff, flt, getdate, nowdate

from gdl_custom_app.gdl_project.project import CLOSED_STAGES, get_stage, restore_stage_status

DONE = ("Completed", "Cancelled")


def validate(doc, method=None):
	if not doc.project or doc.is_template:
		return
	stage = get_stage(doc.project)
	if not stage or not stage.custom_is_gdl_project:
		return
	if doc.is_new() and stage.custom_project_stage in CLOSED_STAGES:
		frappe.throw(
			_("Project {0} is {1}: no new tasks can be added.").format(
				frappe.bold(doc.project), _(stage.custom_project_stage)
			)
		)
	validate_boq_and_milestone(doc)
	if doc.is_milestone and not (doc.exp_end_date and doc.get("custom_responsible")):
		frappe.throw(
			_("A milestone needs its planned date (Expected End Date) and a Responsible person."),
			title=_("Milestone Details Missing"),
		)
	# actual dates when no timesheets fill them (ERPNext recomputes them from timesheets when there are some)
	if doc.status in ("Working", "Pending Review", "Completed") and not doc.act_start_date:
		doc.act_start_date = nowdate()
	if doc.status == "Completed":
		doc.progress = 100
		if not doc.completed_on:
			doc.completed_on = nowdate()
		if not doc.act_end_date:
			doc.act_end_date = doc.completed_on
	elif doc.completed_on and doc.has_value_changed("status"):
		doc.completed_on = None  # reopened


def validate_boq_and_milestone(doc):
	"""The BOQ and the milestone of a task must belong to the task's own project."""
	boq = doc.get("custom_boq")
	if boq and frappe.db.get_value("Project BOQ", boq, "project") != doc.project:
		frappe.throw(
			_("BOQ {0} does not belong to project {1}.").format(frappe.bold(boq), frappe.bold(doc.project))
		)
	milestone = doc.get("custom_milestone")
	if not milestone:
		return
	if milestone == doc.name:
		frappe.throw(_("A task cannot be its own milestone."))
	project, is_milestone = frappe.db.get_value("Task", milestone, ["project", "is_milestone"])
	if project != doc.project or not is_milestone:
		frappe.throw(
			_("{0} is not a milestone of project {1}.").format(frappe.bold(milestone), frappe.bold(doc.project))
		)


def on_update(doc, method=None):
	if doc.project:
		restore_stage_status(doc.project)
	assign_responsible(doc)


def after_delete(doc, method=None):
	if doc.project:
		restore_stage_status(doc.project)


def assign_responsible(doc):
	"""The Responsible person is assigned the task (ToDo), which sends ERPNext's assignment notification."""
	user = doc.get("custom_responsible")
	if not user or not doc.has_value_changed("custom_responsible") or doc.status in DONE:
		return
	from frappe.desk.form.assign_to import add as assign

	if user in (frappe.parse_json(doc.get("_assign")) or []):
		return
	assign(
		{
			"assign_to": [user],
			"doctype": doc.doctype,
			"name": doc.name,
			"description": doc.subject,
			"date": getdate(doc.exp_end_date) if doc.exp_end_date else None,
		}
	)


# ---- Progress ----------------------------------------------------------------------------------------------------


def get_tasks(project):
	return frappe.get_all(
		"Task",
		filters={"project": project, "is_group": 0, "is_template": 0, "status": ["!=", "Cancelled"]},
		fields=[
			"name",
			"subject",
			"status",
			"priority",
			"progress",
			"task_weight",
			"is_milestone",
			"exp_start_date",
			"exp_end_date",
			"completed_on",
			"custom_responsible",
		],
		order_by="exp_end_date, creation",
	)


def planned_progress(project_doc, tasks=None, on=None):
	"""Share of the work that should be done by `on`, assuming each task progresses evenly between its planned dates
	(weighted like ERPNext's % complete method). Without dated tasks the project's own dates are used."""
	on = getdate(on or nowdate())
	tasks = get_tasks(project_doc.name) if tasks is None else tasks
	by_weight = project_doc.get("percent_complete_method") == "Task Weight"
	total = done = 0.0
	for t in tasks:
		if not (t.exp_start_date and t.exp_end_date):
			continue
		weight = flt(t.task_weight) if by_weight else 1.0
		total += weight
		done += weight * _elapsed(t.exp_start_date, t.exp_end_date, on)
	if total:
		return flt(done / total * 100, 1)
	if project_doc.get("expected_start_date") and project_doc.get("expected_end_date"):
		return flt(_elapsed(project_doc.expected_start_date, project_doc.expected_end_date, on) * 100, 1)
	return 0.0


def _elapsed(start, end, on):
	start, end = getdate(start), getdate(end)
	if on < start:
		return 0.0
	if on >= end:
		return 1.0
	return (date_diff(on, start) + 1) / (date_diff(end, start) + 1)


def milestone_status(task, on=None):
	"""Achieved / Achieved Late / Delayed / Due / Upcoming."""
	on = getdate(on or nowdate())
	planned = getdate(task.exp_end_date) if task.exp_end_date else None
	if task.status == "Completed":
		late = planned and task.completed_on and getdate(task.completed_on) > planned
		return "Achieved Late" if late else "Achieved"
	if planned and planned < on:
		return "Delayed"
	if planned and planned == on:
		return "Due"
	return "Upcoming"


def is_overdue(task, on=None):
	return (
		task.status not in DONE
		and task.exp_end_date
		and getdate(task.exp_end_date) < getdate(on or nowdate())
	)
