"""Idempotent setup for the GDL Project module.

Phase 1: Project Type codes, BOQ segregations, custom fields on Project and the purchase documents, the project
lifecycle and the BOQ approval workflows.
Phase 2: Project Cost Categories, the Cost Category field on project cost rows, Task fields, the Planning / Budget /
Issues tabs of the Project form, GDL Project Settings defaults and the Project Budget (Revision) approval workflows.
Phase 3: project fields on Asset and the Project Capitalization approval workflow.
Run from the project_setup patch; safe to re-run."""

import json

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

# (code, Project Type): the code is the XX of the Project ID GDL_XX_YY_zzzz
PROJECT_TYPES = (
	("01", "DHI Projects"),
	("02", "GMCA / GMC Projects"),
	("03", "Dochula"),
	("04", "Construction / Infrastructure Projects"),
	("05", "IT / Digital Projects"),
	("06", "Internal Projects"),
	("07", "Other Client Projects"),
)

SEGREGATIONS = (
	("Civil", "One asset for the whole BOQ", "Civil works: all items of the BOQ are capitalized as one asset."),
	("Electrical", "One asset per BOQ item", "Electrical works: every BOQ item is capitalized as its own asset."),
)

PRIORITIES = "Critical\nHigh\nMedium\nLow"
PRIORITY_BASIS = (
	"\nContractual Commitment\nStrategic Importance\nClient Importance\nRevenue Value\nRegulatory Requirement"
	"\nDelivery Deadline"
)

PREPARER = "Projects User"
VALIDATOR = "Budget Reviewer"
APPROVER = "Projects Manager"
BUDGET_APPROVER = "Budget Approver"

# BBP budget categories
COST_CATEGORIES = (
	"Manpower",
	"Materials",
	"Equipment",
	"Travel",
	"Consultancy",
	"Civil Works",
	"Electrical Works",
	"Mechanical Works",
	"Other Direct Costs",
)
SEGREGATION_CATEGORY = {"Civil": "Civil Works", "Electrical": "Electrical Works"}
TIMESHEET_CATEGORY = "Manpower"

# ---- Project lifecycle (non-submittable: every state is docstatus 0) -------------------------------------------

PROJECT_WORKFLOW = "GDL Project Lifecycle"
STAGE_FIELD = "custom_project_stage"
# Projects HRMS creates for onboarding / separation have no GDL Project Type: no transition is offered to them.
GDL_ONLY = "doc.custom_is_gdl_project"

# A project is created straight in Planning: one person creates it and the budget / BOQ approvals follow, so it has no
# draft / propose / approve steps (agreed 2026-12-09).
# (state, edit role, style)
PROJECT_STATES = (
	("Planning", PREPARER, "Info"),
	("In Progress", PREPARER, "Primary"),
	("On Hold", APPROVER, "Warning"),
	("Completed", APPROVER, "Success"),
	("Closed", APPROVER, "Inverse"),
	("Cancelled", APPROVER, "Danger"),
)
# (state, action, next state, role, extra condition)
PROJECT_TRANSITIONS = (
	("Planning", "Start Execution", "In Progress", APPROVER, None),
	("Planning", "Put On Hold", "On Hold", APPROVER, None),
	("In Progress", "Put On Hold", "On Hold", APPROVER, None),
	("On Hold", "Resume Planning", "Planning", APPROVER, 'doc.custom_stage_before_hold == "Planning"'),
	("On Hold", "Resume Execution", "In Progress", APPROVER, 'doc.custom_stage_before_hold != "Planning"'),
	("In Progress", "Mark Completed", "Completed", APPROVER, None),
	("Completed", "Reopen", "In Progress", APPROVER, None),
	("Completed", "Close", "Closed", APPROVER, None),
) + tuple(
	(state, "Cancel Project", "Cancelled", APPROVER, None)
	for state in ("Planning", "In Progress", "On Hold")
)

# ---- BOQ approval: Preparation -> Budget Validation -> Approval ------------------------------------------------

BOQ_WORKFLOW = "Project BOQ Approval"
# (state, docstatus, edit role, style)
BOQ_STATES = (
	("Draft", 0, PREPARER, "Warning"),
	("Pending Budget Validation", 0, VALIDATOR, "Primary"),
	("Pending Approval", 0, APPROVER, "Primary"),
	("Approved", 1, APPROVER, "Success"),
	("Rejected", 0, PREPARER, "Danger"),
	("Cancelled", 2, APPROVER, "Inverse"),
)
BOQ_TRANSITIONS = (
	("Draft", "Submit for Budget Validation", "Pending Budget Validation", PREPARER),
	("Pending Budget Validation", "Validate Budget", "Pending Approval", VALIDATOR),
	("Pending Budget Validation", "Return to Preparer", "Draft", VALIDATOR),
	("Pending Budget Validation", "Reject", "Rejected", VALIDATOR),
	("Pending Approval", "Approve", "Approved", APPROVER),
	("Pending Approval", "Return to Preparer", "Draft", APPROVER),
	("Pending Approval", "Reject", "Rejected", APPROVER),
	("Rejected", "Revise", "Draft", PREPARER),
	("Approved", "Cancel", "Cancelled", APPROVER),
)

# ---- Project Budget and Project Budget Revision: Preparation -> Approval ------------------------------------------

BUDGET_WORKFLOW = "Project Budget Approval"
REVISION_WORKFLOW = "Project Budget Revision Approval"
BUDGET_STATES = (
	("Draft", 0, PREPARER, "Warning"),
	("Pending Approval", 0, BUDGET_APPROVER, "Primary"),
	("Approved", 1, BUDGET_APPROVER, "Success"),
	("Rejected", 0, PREPARER, "Danger"),
	("Cancelled", 2, BUDGET_APPROVER, "Inverse"),
)
BUDGET_TRANSITIONS = (
	("Draft", "Submit for Approval", "Pending Approval", PREPARER),
	("Pending Approval", "Approve", "Approved", BUDGET_APPROVER),
	("Pending Approval", "Return to Preparer", "Draft", BUDGET_APPROVER),
	("Pending Approval", "Reject", "Rejected", BUDGET_APPROVER),
	("Rejected", "Revise", "Draft", PREPARER),
	("Approved", "Cancel", "Cancelled", BUDGET_APPROVER),
)

# ---- Project Capitalization: Preparation -> Technical Verification -> Capitalization -----------------------------

CAPITALIZATION_WORKFLOW = "Project Capitalization Approval"
CAPITALIZER = "Accounts Manager"
CAPITALIZATION_STATES = (
	("Draft", 0, PREPARER, "Warning"),
	("Pending Verification", 0, APPROVER, "Primary"),
	("Pending Capitalization", 0, CAPITALIZER, "Primary"),
	("Capitalized", 1, CAPITALIZER, "Success"),
	("Rejected", 0, PREPARER, "Danger"),
	("Cancelled", 2, CAPITALIZER, "Inverse"),
)
CAPITALIZATION_TRANSITIONS = (
	("Draft", "Submit for Verification", "Pending Verification", PREPARER),
	("Pending Verification", "Verify", "Pending Capitalization", APPROVER),
	("Pending Verification", "Return to Preparer", "Draft", APPROVER),
	("Pending Verification", "Reject", "Rejected", APPROVER),
	("Pending Capitalization", "Capitalize", "Capitalized", CAPITALIZER),
	("Pending Capitalization", "Return to Preparer", "Draft", CAPITALIZER),
	("Rejected", "Revise", "Draft", PREPARER),
	("Capitalized", "Cancel", "Cancelled", CAPITALIZER),
)

STAGE_IS = "eval:doc.custom_project_stage=='{}'"


def project_fields():
	on_hold = STAGE_IS.format("On Hold")
	return [
		# dashboard cards (Overall Progress, Budget Used, Next Milestone, Pending Approvals, Critical Issues) on top
		{
			"fieldname": "custom_dashboard_html",
			"label": "Project Dashboard",
			"fieldtype": "HTML",
			"insert_after": "naming_series",
			"depends_on": "eval:doc.custom_is_gdl_project && !doc.__islocal",
		},
		{
			"fieldname": "custom_dashboard_section",
			"fieldtype": "Section Break",
			"insert_after": "custom_dashboard_html",
		},
		{
			"fieldname": STAGE_FIELD,
			"label": "Project Stage",
			"fieldtype": "Link",
			"options": "Workflow State",
			"insert_after": "status",
			"read_only": 1,
			"no_copy": 1,
			"in_list_view": 1,
			"in_standard_filter": 1,
			"depends_on": "eval:doc.custom_is_gdl_project",
		},
		{
			"fieldname": "custom_is_gdl_project",
			"label": "Is GDL Project",
			"fieldtype": "Check",
			"insert_after": "project_type",
			"read_only": 1,
			"hidden": 1,
			"description": "Set when the Project Type has a Type Code.",
		},
		{
			"fieldname": "custom_stage_before_hold",
			"label": "Stage Before Hold",
			"fieldtype": "Data",
			"insert_after": "custom_is_gdl_project",
			"read_only": 1,
			"hidden": 1,
			"no_copy": 1,
		},
		{
			"fieldname": "custom_priority_basis",
			"label": "Priority Basis",
			"fieldtype": "Select",
			"options": PRIORITY_BASIS,
			"insert_after": "priority",
			"depends_on": "eval:doc.custom_is_gdl_project",
		},
		{
			"fieldname": "custom_project_manager",
			"label": "Project Manager / Owner",
			"fieldtype": "Link",
			"options": "User",
			"insert_after": "custom_priority_basis",
			"in_standard_filter": 1,
		},
		{
			"fieldname": "custom_site_location",
			"label": "Project Location / Site",
			"fieldtype": "Link",
			"options": "Location",
			"insert_after": "department",
		},
		{
			"fieldname": "custom_cwip_account",
			"label": "CWIP Account",
			"fieldtype": "Link",
			"options": "Account",
			"insert_after": "custom_site_location",
			"description": "Capital Work in Progress account the project's BOQ bills are charged to.",
		},
		{
			"fieldname": "custom_hold_section",
			"label": "On Hold",
			"fieldtype": "Section Break",
			"insert_after": "actual_end_date",
			"depends_on": on_hold,
		},
		{
			"fieldname": "custom_hold_reason",
			"label": "Reason for Hold",
			"fieldtype": "Small Text",
			"insert_after": "custom_hold_section",
			"mandatory_depends_on": on_hold,
		},
		{
			"fieldname": "custom_hold_column",
			"fieldtype": "Column Break",
			"insert_after": "custom_hold_reason",
		},
		{
			"fieldname": "custom_expected_resumption_date",
			"label": "Expected Resumption Date",
			"fieldtype": "Date",
			"insert_after": "custom_hold_column",
			"mandatory_depends_on": on_hold,
		},
		{
			"fieldname": "custom_closure_section",
			"label": "Closure",
			"fieldtype": "Section Break",
			"insert_after": "custom_expected_resumption_date",
			"depends_on": "eval:in_list(['Completed', 'Closed', 'Cancelled'], doc.custom_project_stage)",
		},
		{
			"fieldname": "custom_closure_remarks",
			"label": "Closure Review Remarks",
			"fieldtype": "Small Text",
			"insert_after": "custom_closure_section",
			"depends_on": "eval:in_list(['Completed', 'Closed'], doc.custom_project_stage)",
			"mandatory_depends_on": STAGE_IS.format("Closed"),
		},
		{
			"fieldname": "custom_cancellation_reason",
			"label": "Cancellation Reason",
			"fieldtype": "Small Text",
			"insert_after": "custom_closure_remarks",
			"depends_on": STAGE_IS.format("Cancelled"),
			"mandatory_depends_on": STAGE_IS.format("Cancelled"),
		},
		{
			"fieldname": "custom_schedule_section",
			"label": "Baseline Schedule",
			"fieldtype": "Section Break",
			"insert_after": "custom_cancellation_reason",
			"depends_on": "eval:doc.custom_is_gdl_project",
		},
		{
			"fieldname": "custom_baseline_start_date",
			"label": "Baseline Start Date",
			"fieldtype": "Date",
			"insert_after": "custom_schedule_section",
			"read_only": 1,
			"no_copy": 1,
		},
		{
			"fieldname": "custom_execution_start_date",
			"label": "Execution Started On",
			"fieldtype": "Date",
			"insert_after": "custom_baseline_start_date",
			"read_only": 1,
			"no_copy": 1,
		},
		{
			"fieldname": "custom_schedule_column",
			"fieldtype": "Column Break",
			"insert_after": "custom_execution_start_date",
		},
		{
			"fieldname": "custom_baseline_end_date",
			"label": "Baseline End Date",
			"fieldtype": "Date",
			"insert_after": "custom_schedule_column",
			"read_only": 1,
			"no_copy": 1,
		},
		{
			"fieldname": "custom_completion_date",
			"label": "Completed On",
			"fieldtype": "Date",
			"insert_after": "custom_baseline_end_date",
			"read_only": 1,
			"no_copy": 1,
		},
		{
			"fieldname": "custom_schedule_change_reason",
			"label": "Reason for Date Change",
			"fieldtype": "Small Text",
			"insert_after": "custom_completion_date",
			"no_copy": 1,
			"depends_on": "eval:doc.custom_baseline_start_date || doc.custom_baseline_end_date",
			"description": "Required when the expected start or end date changes after execution has started. Logged below.",
		},
		{
			"fieldname": "custom_revisions_section",
			"label": "Schedule Revisions",
			"fieldtype": "Section Break",
			"insert_after": "custom_schedule_change_reason",
			"collapsible": 1,
			"depends_on": "eval:(doc.custom_schedule_revisions || []).length",
		},
		{
			"fieldname": "custom_schedule_revisions",
			"label": "Schedule Revisions",
			"fieldtype": "Table",
			"options": "Project Schedule Revision",
			"insert_after": "custom_revisions_section",
			"read_only": 1,
			"no_copy": 1,
		},
		{
			"fieldname": "custom_scope_section",
			"label": "Description, Objectives & Scope",
			"fieldtype": "Section Break",
			"insert_after": "custom_schedule_revisions",
			"collapsible": 1,
		},
		{
			"fieldname": "custom_project_description",
			"label": "Project Description",
			"fieldtype": "Text Editor",
			"insert_after": "custom_scope_section",
		},
		{
			"fieldname": "custom_objectives",
			"label": "Objectives",
			"fieldtype": "Small Text",
			"insert_after": "custom_project_description",
		},
		{
			"fieldname": "custom_scope",
			"label": "Scope",
			"fieldtype": "Text Editor",
			"insert_after": "custom_objectives",
		},
		{
			"fieldname": "custom_stakeholders_section",
			"label": "Stakeholders & Responsible Departments",
			"fieldtype": "Section Break",
			"insert_after": "custom_scope",
			"collapsible": 1,
		},
		{
			"fieldname": "custom_stakeholders",
			"label": "Stakeholders",
			"fieldtype": "Table",
			"options": "Project Stakeholder",
			"insert_after": "custom_stakeholders_section",
		},
		{
			"fieldname": "custom_planning_tab",
			"label": "Planning & Progress",
			"fieldtype": "Tab Break",
			"insert_after": "custom_boq_html",
			"depends_on": "eval:doc.custom_is_gdl_project",
		},
		{
			"fieldname": "custom_planning_html",
			"label": "Planning Summary",
			"fieldtype": "HTML",
			"insert_after": "custom_planning_tab",
		},
		{
			"fieldname": "custom_progress_section",
			"label": "Progress History",
			"fieldtype": "Section Break",
			"insert_after": "custom_planning_html",
			"collapsible": 1,
			"description": "Planned vs actual progress, recorded weekly.",
		},
		{
			"fieldname": "custom_progress_history",
			"label": "Progress History",
			"fieldtype": "Table",
			"options": "Project Progress Log",
			"insert_after": "custom_progress_section",
			"read_only": 1,
			"no_copy": 1,
		},
		{
			"fieldname": "custom_boq_tab",
			"label": "BOQ",
			"fieldtype": "Tab Break",
			"insert_after": "custom_budget_html",
			"depends_on": "eval:doc.custom_is_gdl_project",
		},
		{
			"fieldname": "custom_boq_html",
			"label": "BOQ Summary",
			"fieldtype": "HTML",
			"insert_after": "custom_boq_tab",
		},
		{
			"fieldname": "custom_budget_tab",
			"label": "Budget & Cost",
			"fieldtype": "Tab Break",
			"insert_after": "custom_stakeholders",
			"depends_on": "eval:doc.custom_is_gdl_project",
		},
		{
			"fieldname": "custom_budget_html",
			"label": "Budget Summary",
			"fieldtype": "HTML",
			"insert_after": "custom_budget_tab",
		},
		{
			"fieldname": "custom_issues_tab",
			"label": "Issues & Risks",
			"fieldtype": "Tab Break",
			"insert_after": "custom_progress_history",
			"depends_on": "eval:doc.custom_is_gdl_project",
		},
		{
			"fieldname": "custom_issues_html",
			"label": "Issues Summary",
			"fieldtype": "HTML",
			"insert_after": "custom_issues_tab",
		},
	]


def boq_row_fields():
	return [
		{
			"fieldname": "custom_project_boq",
			"label": "Project BOQ",
			"fieldtype": "Link",
			"options": "Project BOQ",
			"insert_after": "project",
			"read_only": 1,
			"search_index": 1,
			"print_hide": 1,
		},
		{
			"fieldname": "custom_boq_detail",
			"label": "BOQ Line",
			"fieldtype": "Data",
			"insert_after": "custom_project_boq",
			"read_only": 1,
			"hidden": 1,
			"search_index": 1,
			"print_hide": 1,
		},
	]


BOQ_ROW_DOCTYPES = ("Material Request Item", "Purchase Order Item", "Purchase Receipt Item", "Purchase Invoice Item")
# row doctype -> field the Cost Category goes after
COST_ROW_DOCTYPES = {
	**{doctype: "custom_boq_detail" for doctype in BOQ_ROW_DOCTYPES},
	"Stock Entry Detail": "project",
	"Expense Claim Detail": "project",
	"Journal Entry Account": "project",
}


def cost_category_field(insert_after, **extra):
	return {
		"fieldname": "custom_cost_category",
		"label": "Project Cost Category",
		"fieldtype": "Link",
		"options": "Project Cost Category",
		"insert_after": insert_after,
		"print_hide": 1,
		"description": "Budget category of the project cost. Required on rows of GDL projects.",
		**extra,
	}


def task_fields():
	return [
		{
			"fieldname": "custom_responsible",
			"label": "Responsible",
			"fieldtype": "Link",
			"options": "User",
			"insert_after": "priority",
			"in_standard_filter": 1,
			"description": "Assigned the task; reminders and escalations go to this person.",
		},
		{
			"fieldname": "custom_boq",
			"label": "BOQ",
			"fieldtype": "Link",
			"options": "Project BOQ",
			"insert_after": "custom_responsible",
			"description": "The BOQ of the project this task delivers.",
		},
		{
			"fieldname": "custom_milestone",
			"label": "Milestone",
			"fieldtype": "Link",
			"options": "Task",
			"insert_after": "custom_boq",
			"description": "The milestone (a task of this project marked as Milestone) this task belongs to.",
		},
		{
			"fieldname": "custom_remarks",
			"label": "Remarks / Issues",
			"fieldtype": "Small Text",
			"insert_after": "description",
		},
	]


def custom_fields():
	fields = {
		# the standard Project Template (type + tasks) also carries the GDL defaults a new project starts with
		"Project Template": [
			{
				"fieldname": "custom_defaults_section",
				"label": "GDL Project Defaults",
				"fieldtype": "Section Break",
				"insert_after": "disabled",
			},
			{
				"fieldname": "custom_priority",
				"label": "Priority",
				"fieldtype": "Select",
				"options": "\n" + PRIORITIES,
				"insert_after": "custom_defaults_section",
			},
			{
				"fieldname": "custom_cost_center",
				"label": "Cost Center",
				"fieldtype": "Link",
				"options": "Cost Center",
				"insert_after": "custom_priority",
			},
			{
				"fieldname": "custom_defaults_column",
				"fieldtype": "Column Break",
				"insert_after": "custom_cost_center",
			},
			{
				"fieldname": "custom_cwip_account",
				"label": "CWIP Account",
				"fieldtype": "Link",
				"options": "Account",
				"insert_after": "custom_defaults_column",
			},
			{
				"fieldname": "custom_default_duration",
				"label": "Planned Duration (Days)",
				"fieldtype": "Int",
				"insert_after": "custom_cwip_account",
				"description": "Fills the Expected End Date from the Expected Start Date when it is left empty.",
			},
		],
		"Project Type": [
			{
				"fieldname": "custom_type_code",
				"label": "Type Code",
				"fieldtype": "Data",
				"insert_after": "project_type",
				"in_list_view": 1,
				"length": 2,
				"description": "Two digits, the XX of the Project ID GDL_XX_YY_zzzz. Leave empty for projects outside "
				"the GDL numbering (e.g. HR onboarding).",
			},
			{
				"fieldname": "custom_cost_center",
				"label": "Default Cost Center",
				"fieldtype": "Link",
				"options": "Cost Center",
				"insert_after": "custom_type_code",
			},
		],
		"Project": project_fields(),
	}
	for doctype in BOQ_ROW_DOCTYPES:
		fields[doctype] = boq_row_fields()
	for doctype, after in COST_ROW_DOCTYPES.items():
		fields.setdefault(doctype, []).append(cost_category_field(after))
	fields["Item Group"] = [
		cost_category_field(
			"parent_item_group",
			description="Default Project Cost Category of project purchases and issues of items in this group "
			"(and its sub-groups).",
		)
	]
	fields["Expense Claim Type"] = [
		cost_category_field(
			"expense_type", description="Default Project Cost Category of project expense claims of this type."
		)
	]
	fields["Task"] = task_fields()
	fields["Asset"] = asset_fields()
	return fields


def asset_fields():
	"""Project -> BOQ -> Capitalization -> Asset traceability, and maintenance responsibility after handover."""
	return [
		{
			"fieldname": "custom_maintenance_department",
			"label": "Maintenance Department",
			"fieldtype": "Link",
			"options": "Department",
			"insert_after": "department",
		},
		{
			"fieldname": "custom_project_section",
			"label": "Project Reference",
			"fieldtype": "Section Break",
			"insert_after": "custom_maintenance_department",
			"collapsible": 1,
			"depends_on": "eval:doc.custom_project",
		},
		{
			"fieldname": "custom_project",
			"label": "Project",
			"fieldtype": "Link",
			"options": "Project",
			"insert_after": "custom_project_section",
			"read_only": 1,
			"search_index": 1,
			"in_standard_filter": 1,
		},
		{
			"fieldname": "custom_project_boq",
			"label": "Project BOQ",
			"fieldtype": "Link",
			"options": "Project BOQ",
			"insert_after": "custom_project",
			"read_only": 1,
			"search_index": 1,
		},
		{
			"fieldname": "custom_project_capitalization",
			"label": "Project Capitalization",
			"fieldtype": "Link",
			"options": "Project Capitalization",
			"insert_after": "custom_project_boq",
			"read_only": 1,
		},
	]


def execute():
	create_roles()
	fields = custom_fields()
	create_custom_fields(fields, update=True)
	for doctype, dfs in fields.items():
		place_in_field_order(doctype, dfs)
	make_property_setter("Project", "priority", "options", PRIORITIES, "Text", validate_fields_for_doctype=False)
	create_project_types()
	create_cost_categories()
	create_segregations()
	set_default_settings()
	create_workflow("Project", PROJECT_WORKFLOW, STAGE_FIELD, project_states(), project_transitions(), override_status=1)
	create_workflow("Project BOQ", BOQ_WORKFLOW, "workflow_state", boq_states(), boq_transitions())
	budget_transitions = [(*t, None) for t in BUDGET_TRANSITIONS]
	create_workflow("Project Budget", BUDGET_WORKFLOW, "workflow_state", BUDGET_STATES, budget_transitions)
	create_workflow("Project Budget Revision", REVISION_WORKFLOW, "workflow_state", BUDGET_STATES, budget_transitions)
	create_workflow(
		"Project Capitalization",
		CAPITALIZATION_WORKFLOW,
		"workflow_state",
		CAPITALIZATION_STATES,
		[(*t, None) for t in CAPITALIZATION_TRANSITIONS],
	)
	frappe.db.commit()


def create_roles():
	for role in (PREPARER, VALIDATOR, APPROVER, BUDGET_APPROVER):
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(ignore_permissions=True)


def place_in_field_order(doctype, fields):
	"""A form saved in Customize Form keeps a full `field_order` property setter, and fields missing from it are pushed
	to the end of the form. Slot each new custom field in after its insert_after field instead."""
	ps = frappe.db.get_value(
		"Property Setter", {"doc_type": doctype, "property": "field_order"}, ["name", "value"], as_dict=True
	)
	if not ps:
		return
	order = json.loads(ps.value)
	changed = False
	for df in fields:
		if df["fieldname"] in order:
			continue
		anchor = df.get("insert_after")
		order.insert(order.index(anchor) + 1 if anchor in order else len(order), df["fieldname"])
		changed = True
	if changed:
		frappe.db.set_value("Property Setter", ps.name, "value", json.dumps(order))
		frappe.clear_cache(doctype=doctype)


def create_project_types():
	for code, name in PROJECT_TYPES:
		if frappe.db.exists("Project Type", name):
			if not frappe.db.get_value("Project Type", name, "custom_type_code"):
				frappe.db.set_value("Project Type", name, "custom_type_code", code)
		else:
			frappe.get_doc({"doctype": "Project Type", "project_type": name, "custom_type_code": code}).insert(
				ignore_permissions=True
			)


def create_cost_categories():
	for name in COST_CATEGORIES:
		if not frappe.db.exists("Project Cost Category", name):
			frappe.get_doc({"doctype": "Project Cost Category", "category_name": name}).insert(ignore_permissions=True)


def create_segregations():
	for name, rule, description in SEGREGATIONS:
		if not frappe.db.exists("BOQ Segregation", name):
			frappe.get_doc(
				{
					"doctype": "BOQ Segregation",
					"segregation_name": name,
					"capitalization_rule": rule,
					"description": description,
					"cost_category": SEGREGATION_CATEGORY.get(name),
				}
			).insert(ignore_permissions=True)
		elif not frappe.db.get_value("BOQ Segregation", name, "cost_category") and name in SEGREGATION_CATEGORY:
			frappe.db.set_value("BOQ Segregation", name, "cost_category", SEGREGATION_CATEGORY[name])


def set_default_settings():
	"""Store the defaults of GDL Project Settings the first time (single values do not exist until saved)."""
	if frappe.db.exists("Singles", {"doctype": "GDL Project Settings"}):
		return
	settings = frappe.get_single("GDL Project Settings")
	for df in settings.meta.fields:
		if df.default and settings.get(df.fieldname) in (None, ""):
			settings.set(df.fieldname, df.default)
	settings.manpower_cost_category = TIMESHEET_CATEGORY
	settings.save(ignore_permissions=True)


def project_states():
	return [(state, 0, role, style) for state, role, style in PROJECT_STATES]


def project_transitions():
	out = []
	for state, action, nxt, role, condition in PROJECT_TRANSITIONS:
		out.append((state, action, nxt, role, f"{GDL_ONLY} and {condition}" if condition else GDL_ONLY))
	return out


def boq_states():
	return BOQ_STATES


def boq_transitions():
	return [(*t, None) for t in BOQ_TRANSITIONS]


def create_workflow(doctype, name, state_field, states, transitions, override_status=0):
	for state, _status, _role, style in states:
		if not frappe.db.exists("Workflow State", state):
			frappe.get_doc({"doctype": "Workflow State", "workflow_state_name": state, "style": style}).insert(
				ignore_permissions=True
			)
	for action in {t[1] for t in transitions}:
		if not frappe.db.exists("Workflow Action Master", action):
			frappe.get_doc({"doctype": "Workflow Action Master", "workflow_action_name": action}).insert(
				ignore_permissions=True
			)

	if frappe.db.exists("Workflow", name):
		wf = frappe.get_doc("Workflow", name)
		wf.set("states", [])
		wf.set("transitions", [])
	else:
		wf = frappe.new_doc("Workflow")
		wf.workflow_name = name
	wf.document_type = doctype
	wf.workflow_state_field = state_field
	wf.is_active = 1
	wf.override_status = override_status
	# Frappe's workflow emails attach a PDF print per approver; gdl_project.alerts notifies the approvers instead
	wf.send_email_alert = 0
	for state, status, role, _style in states:
		wf.append("states", {"state": state, "doc_status": str(status), "allow_edit": role})
	for state, action, nxt, role, condition in transitions:
		wf.append(
			"transitions",
			{
				"state": state,
				"action": action,
				"next_state": nxt,
				"allowed": role,
				"allow_self_approval": 1,
				"condition": condition,
			},
		)
	wf.save(ignore_permissions=True)
