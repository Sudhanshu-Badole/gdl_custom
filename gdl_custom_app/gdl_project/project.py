"""Project master: Project ID GDL_XX_YY_zzzz, the lifecycle stage rules and the schedule revision log.

A project is a *GDL project* when its Project Type has a Type Code. Projects without one (e.g. the ones HRMS creates
for employee onboarding and separation) keep ERPNext's naming series and status handling untouched."""

import re

import frappe
from frappe import _
from frappe.model.naming import make_autoname
from frappe.utils import add_days, flt, getdate, now_datetime, nowdate

# Project Stage -> ERPNext Project status. The stage is the source of truth for GDL projects: ERPNext would otherwise
# flip the status to Completed / Open from task progress on every save.
STAGE_STATUS = {
	"Planning": "Open",
	"In Progress": "Open",
	"On Hold": "On hold",
	"Completed": "Completed",
	"Closed": "Completed",
	"Cancelled": "Cancelled",
}
# Stages before execution starts: dates may still move freely and no baseline exists yet.
PRE_APPROVAL = ("Planning",)
# Stages in which nothing new may be ordered for the project.
NO_NEW_COMMITMENT = ("On Hold", "Closed", "Cancelled")
# Stages in which the project no longer accepts new BOQs.
CLOSED_STAGES = ("Closed", "Cancelled")

REQUIRED_DETAILS = (
	("project_type", "Project Type"),
	("custom_project_manager", "Project Manager / Owner"),
	("priority", "Priority"),
	("expected_start_date", "Expected Start Date"),
	("expected_end_date", "Expected End Date"),
)


def get_type_code(project_type):
	if not project_type:
		return None
	return (frappe.db.get_value("Project Type", project_type, "custom_type_code") or "").strip() or None


# ---- Project Type ----------------------------------------------------------------------------------------------


def validate_project_type(doc, method=None):
	code = (doc.get("custom_type_code") or "").strip()
	doc.custom_type_code = code
	if not code:
		return
	if not re.fullmatch(r"\d{2}", code):
		frappe.throw(_("Type Code must be exactly two digits, e.g. 01."))
	other = frappe.db.get_value("Project Type", {"custom_type_code": code, "name": ["!=", doc.name]})
	if other:
		frappe.throw(_("Type Code {0} is already used by Project Type {1}.").format(code, frappe.bold(other)))


# ---- Project ---------------------------------------------------------------------------------------------------


def autoname(doc, method=None):
	"""GDL_XX_YY_zzzz: company abbreviation, Type Code, two-digit year of creation, serial per type and year."""
	code = get_type_code(doc.get("project_type"))
	if not code:
		return  # standard naming series
	abbr = frappe.get_cached_value("Company", doc.company, "abbr") if doc.get("company") else None
	year = getdate(nowdate()).strftime("%y")
	doc.name = make_autoname(f"{abbr or 'GDL'}_{code}_{year}_.####", "Project", doc)


@frappe.whitelist()
def get_template_defaults(template):
	"""The GDL defaults of a Project Template, for the Project form to fill in when the template is picked."""
	frappe.has_permission("Project Template", "read", template, throw=True)
	return frappe.db.get_value(
		"Project Template",
		template,
		["project_type", "custom_priority", "custom_cost_center", "custom_cwip_account", "custom_default_duration"],
		as_dict=True,
	)


def apply_template_defaults(doc):
	"""A new project picked from a Project Template starts with the template's priority, cost center, CWIP account
	and planned duration (only where the user left the field empty). Tasks are copied by ERPNext itself."""
	if not doc.is_new() or not doc.get("project_template"):
		return
	tpl = frappe.db.get_value(
		"Project Template",
		doc.project_template,
		["project_type", "custom_priority", "custom_cost_center", "custom_cwip_account", "custom_default_duration"],
		as_dict=True,
	)
	if not tpl:
		return
	for field, value in (
		("project_type", tpl.project_type),
		("priority", tpl.custom_priority),
		("cost_center", tpl.custom_cost_center),
		("custom_cwip_account", tpl.custom_cwip_account),
	):
		if value and not doc.get(field):
			doc.set(field, value)
	if tpl.custom_default_duration and doc.get("expected_start_date") and not doc.get("expected_end_date"):
		doc.expected_end_date = add_days(doc.expected_start_date, tpl.custom_default_duration - 1)


def before_insert(doc, method=None):
	"""Runs before autoname: the template may supply the Project Type that the Project ID is built from."""
	apply_template_defaults(doc)


def validate(doc, method=None):
	before = doc.get_doc_before_save()
	doc.custom_is_gdl_project = 1 if get_type_code(doc.get("project_type")) else 0

	if before and before.get("custom_is_gdl_project") and before.project_type != doc.project_type:
		frappe.throw(
			_("The Project Type of a GDL project cannot be changed: it is part of the Project ID {0}.").format(
				frappe.bold(doc.name)
			)
		)
	if not doc.custom_is_gdl_project:
		return

	stage = doc.get("custom_project_stage") or "Planning"
	previous = before.get("custom_project_stage") if before else None

	_set_defaults(doc)
	_validate_cwip_account(doc)
	_validate_stage_requirements(doc, stage)
	if stage != previous:
		_on_stage_change(doc, stage, previous)
	_log_schedule_revision(doc, before, previous or stage)

	doc.status = STAGE_STATUS.get(stage, doc.status)
	doc.is_active = "No" if stage in CLOSED_STAGES else "Yes"


def _set_defaults(doc):
	if not doc.get("cost_center"):
		doc.cost_center = frappe.db.get_value("Project Type", doc.project_type, "custom_cost_center")


def _validate_cwip_account(doc):
	account = doc.get("custom_cwip_account")
	if account:
		validate_cwip_account(account, doc.company)


def validate_cwip_account(account, company):
	acc = frappe.db.get_value("Account", account, ["account_type", "company", "is_group"], as_dict=True)
	if not acc:
		return
	if acc.is_group:
		frappe.throw(_("CWIP Account {0} is a group account. Select a ledger.").format(frappe.bold(account)))
	if acc.account_type != "Capital Work in Progress":
		frappe.throw(
			_("Account {0} is not a Capital Work in Progress account.").format(frappe.bold(account)),
			title=_("Invalid CWIP Account"),
		)
	if company and acc.company != company:
		frappe.throw(_("CWIP Account {0} does not belong to company {1}.").format(account, company))


def _validate_stage_requirements(doc, stage):
	missing = [_(label) for field, label in REQUIRED_DETAILS if not doc.get(field)]
	if missing:
		frappe.throw(
			_("Fill in {0} before the project moves to {1}.").format(", ".join(missing), frappe.bold(_(stage))),
			title=_("Missing Project Details"),
		)
	if getdate(doc.expected_end_date) < getdate(doc.expected_start_date):
		frappe.throw(_("Expected End Date cannot be before Expected Start Date."))
	if stage == "On Hold" and not (doc.get("custom_hold_reason") and doc.get("custom_expected_resumption_date")):
		frappe.throw(_("A project put On Hold needs the Reason for Hold and the Expected Resumption Date."))
	if stage == "Closed" and not (doc.get("custom_closure_remarks") or "").strip():
		frappe.throw(_("Record the Closure Review Remarks before closing the project."))
	if stage == "Cancelled" and not (doc.get("custom_cancellation_reason") or "").strip():
		frappe.throw(_("Record the Cancellation Reason before cancelling the project."))


def _on_stage_change(doc, stage, previous):
	if stage == "In Progress" and not doc.get("custom_baseline_start_date"):
		# the schedule at the start of execution is the baseline every later date change is measured against
		doc.custom_baseline_start_date = doc.expected_start_date
		doc.custom_baseline_end_date = doc.expected_end_date
	if stage == "On Hold":
		doc.custom_stage_before_hold = previous
	# ERPNext's actual_start/end_date are recomputed from timesheets on every save, so the stage dates live apart
	if stage == "In Progress" and not doc.get("custom_execution_start_date"):
		doc.custom_execution_start_date = nowdate()
	if stage == "Closed":
		_warn_uncapitalized(doc)
	if stage == "Completed":
		doc.custom_completion_date = nowdate()
	elif previous == "Completed":
		doc.custom_completion_date = None  # reopened


def _warn_uncapitalized(doc):
	"""Closing with CWIP cost still on the project's BOQs is allowed (capitalization may follow), but flagged."""
	from gdl_custom_app.gdl_project.doctype.project_capitalization.project_capitalization import get_available_costs

	left = sum(
		flt(v["amount"])
		for boq in frappe.get_all("Project BOQ", filters={"project": doc.name, "docstatus": 1}, pluck="name")
		for v in get_available_costs(boq).values()
	)
	if left > 0.005:
		frappe.msgprint(
			_("{0} of CWIP cost on this project's BOQs is not capitalized yet. Capitalize it with Project Capitalization.").format(
				frappe.format(left, "Currency")
			),
			title=_("Uncapitalized CWIP"),
			indicator="orange",
		)


def _log_schedule_revision(doc, before, stage_before_save):
	"""After approval every change of the expected dates needs a reason and is kept in Schedule Revisions."""
	if not before or stage_before_save in PRE_APPROVAL:
		return
	old_start, old_end = before.get("expected_start_date"), before.get("expected_end_date")
	if _same_date(old_start, doc.expected_start_date) and _same_date(old_end, doc.expected_end_date):
		return
	reason = (doc.get("custom_schedule_change_reason") or "").strip()
	if not reason:
		frappe.throw(
			_("The project dates were baselined when execution started. Enter the Reason for Date Change to revise them."),
			title=_("Reason Required"),
		)
	doc.append(
		"custom_schedule_revisions",
		{
			"revised_on": now_datetime(),
			"revised_by": frappe.session.user,
			"previous_start_date": old_start,
			"previous_end_date": old_end,
			"revised_start_date": doc.expected_start_date,
			"revised_end_date": doc.expected_end_date,
			"reason": reason,
		},
	)
	doc.custom_schedule_change_reason = None


def _same_date(a, b):
	return (getdate(a) if a else None) == (getdate(b) if b else None)


def get_stage(project):
	return frappe.db.get_value("Project", project, ["custom_is_gdl_project", "custom_project_stage"], as_dict=True)


def restore_stage_status(project):
	"""When a task changes, ERPNext's Project.update_project() recomputes the status from task progress and writes it
	straight to the database (no validate). Put the status of the project's stage back for GDL projects."""
	v = frappe.db.get_value(
		"Project", project, ["custom_is_gdl_project", "custom_project_stage", "status"], as_dict=True
	)
	if not v or not v.custom_is_gdl_project:
		return
	status = STAGE_STATUS.get(v.custom_project_stage or "Planning")
	if status and status != v.status:
		frappe.db.set_value("Project", project, "status", status, update_modified=False)
	frappe.clear_document_cache("Project", project)


# ---- Project form ----------------------------------------------------------------------------------------------


def get_dashboard_data(data):
	data["transactions"].append({"label": _("BOQ"), "items": ["Project BOQ"]})
	data["transactions"].append({"label": _("Budget & Issues"), "items": ["Project Budget", "Project Issue"]})
	data["transactions"].append({"label": _("Assets"), "items": ["Project Capitalization", "Asset"]})
	data.setdefault("non_standard_fieldnames", {})["Asset"] = "custom_project"
	return data


@frappe.whitelist()
def get_boq_summary(project):
	"""BOQs of the project and their value by Segregation and Item Group, for the BOQ tab of the Project form."""
	frappe.has_permission("Project", "read", project, throw=True)
	if not frappe.has_permission("Project BOQ", "read"):
		return {"boqs": [], "groups": []}
	boqs = frappe.get_all(
		"Project BOQ",
		filters={"project": project, "docstatus": ["<", 2]},
		fields=[
			"name",
			"boq_title",
			"segregation",
			"workflow_state",
			"docstatus",
			"total_amount",
			"ordered_amount",
			"billed_amount",
			"capitalized_amount",
		],
		order_by="segregation, creation",
	)
	groups = frappe.db.sql(
		"""select b.segregation, d.item_group, count(*) as line_count, sum(d.amount) as amount,
			sum(d.ordered_qty * d.rate) as ordered, sum(d.billed_amount) as billed
		from `tabProject BOQ Detail` d join `tabProject BOQ` b on b.name = d.parent
		where b.project = %s and b.docstatus = 1
		group by b.segregation, d.item_group
		order by b.segregation, d.item_group""",
		project,
		as_dict=True,
	)
	for g in groups:
		g.amount, g.ordered, g.billed = flt(g.amount), flt(g.ordered), flt(g.billed)
	currency = frappe.get_cached_value(
		"Company", frappe.db.get_value("Project", project, "company"), "default_currency"
	)
	return {"boqs": boqs, "groups": groups, "currency": currency}
