"""Notifications and escalations of GDL projects, in-app (Notification Log) and by email.

Event alerts: project stage changes, new critical issues (Project Issue), task assignment (ERPNext's own ToDo
notification). The daily job sends reminders and escalations:

* tasks and milestones past their planned date (escalated after GDL Project Settings' "Escalate After" days),
* milestones and project end dates coming up within "Remind Before" days, projects past their end date,
* critical issues past their due date or open longer than the escalation days,
* approvals of project documents waiting longer than "Pending Approval Reminder After" days,
* budget lines whose use (actual + committed) reaches the alert percentage or exceeds the budget.

Each alert is sent once a day per user and document (budget alerts once per threshold), and the job also keeps the
weekly progress history of each live project."""

import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, flt, get_datetime, getdate, nowdate, strip_html

from gdl_custom_app.gdl_project import budget, tasks
from gdl_custom_app.gdl_project.budget import get_setting

LIVE_STAGES = ("Approved", "Planning", "In Progress", "On Hold")
PROGRESS_STAGES = ("Planning", "In Progress", "On Hold")
APPROVAL_DOCTYPES = ("Project", "Project BOQ", "Project Budget", "Project Budget Revision", "Project Capitalization")
NOTIFY_ON_STAGES = ("Approved", "In Progress", "On Hold", "Completed", "Closed", "Cancelled")


def project_manager(project):
	return frappe.db.get_value("Project", project, "custom_project_manager")


def escalation_users():
	return frappe.get_all(
		"Project Escalation User", filters={"parent": budget.SETTINGS, "parenttype": budget.SETTINGS}, pluck="user"
	)


def users_with_roles(roles):
	if not roles:
		return []
	return frappe.db.sql_list(
		"""select distinct u.name from `tabUser` u join `tabHas Role` r on r.parent = u.name and r.parenttype = 'User'
		where r.role in %s and u.enabled = 1 and u.user_type = 'System User'
			and u.name not in ('Administrator', 'Guest')""",
		(tuple(roles),),
	)


def notify(users, subject, doc, message=None, once=False):
	"""In-app notification and email to each user, at most once a day per user, document and subject (`once`: ever).
	`doc` is a document or a (doctype, name) pair. Returns the users notified."""
	doctype, name = (doc.doctype, doc.name) if hasattr(doc, "doctype") else doc
	wanted = {u for u in users if u and u != "Guest"}
	if not wanted:
		return []
	enabled = set(frappe.get_all("User", filters={"name": ["in", list(wanted)], "enabled": 1}, pluck="name"))
	sent = []
	for user in sorted(enabled):
		filters = {"for_user": user, "document_type": doctype, "document_name": name, "subject": subject}
		if not once:
			filters["creation"] = [">=", nowdate()]
		if frappe.db.exists("Notification Log", filters):
			continue
		frappe.get_doc(
			{
				"doctype": "Notification Log",
				"for_user": user,
				"from_user": frappe.session.user if frappe.session.user != "Guest" else "Administrator",
				"type": "Alert",  # in-app only: the email below is sent here, as "Alert" logs never email
				"subject": subject,
				"email_content": message or subject,
				"document_type": doctype,
				"document_name": name,
			}
		).insert(ignore_permissions=True)
		sent.append(user)
	_email(sent, subject, message, doctype, name)
	return sent


def _email(users, subject, message, doctype, name):
	recipients = [e for e in frappe.get_all("User", filters={"name": ["in", users]}, pluck="email") if e]
	if not recipients:
		return
	link = frappe.utils.get_url_to_form(doctype, name)
	try:
		frappe.sendmail(
			recipients=recipients,
			subject=strip_html(subject),
			message=f"<p>{message or subject}</p><p><a href='{link}'>{frappe.utils.escape_html(name)}</a></p>",
			reference_doctype=doctype,
			reference_name=name,
		)
	except frappe.OutgoingEmailError:
		frappe.log_error(title="GDL Project alert email not sent")


# ---- Events ----------------------------------------------------------------------------------------------------


def on_project_update(doc, method=None):
	"""Tell the Project Manager and the project users when a GDL project changes stage."""
	if not doc.get("custom_is_gdl_project") or not doc.has_value_changed("custom_project_stage"):
		return
	stage = doc.custom_project_stage
	if stage not in NOTIFY_ON_STAGES:
		return
	users = [doc.get("custom_project_manager"), *[u.user for u in doc.get("users") or []]]
	reason = {
		"On Hold": doc.get("custom_hold_reason"),
		"Cancelled": doc.get("custom_cancellation_reason"),
		"Closed": doc.get("custom_closure_remarks"),
	}.get(stage)
	notify(
		users,
		_("Project {0} ({1}) is now {2}").format(doc.name, doc.project_name, _(stage)),
		doc,
		message=reason,
	)


# workflow state -> it waits for an approver's decision
APPROVAL_STATES = {
	"Project": ("Proposed",),
	"Project BOQ": ("Pending Budget Validation", "Pending Approval"),
	"Project Budget": ("Pending Approval",),
	"Project Budget Revision": ("Pending Approval",),
	"Project Capitalization": ("Pending Verification", "Pending Capitalization"),
}


def notify_approvers(doc, method=None):
	"""When a project document reaches an approval state, tell the users who can act on it (in-app and email)."""
	from frappe.model.workflow import get_workflow_name

	workflow = get_workflow_name(doc.doctype)
	if not workflow:
		return
	state_field = frappe.get_cached_value("Workflow", workflow, "workflow_state_field")
	state = doc.get(state_field)
	if state not in APPROVAL_STATES.get(doc.doctype, ()) or not doc.has_value_changed(state_field):
		return
	roles = frappe.get_all(
		"Workflow Transition", filters={"parent": workflow, "state": state}, pluck="allowed", distinct=True
	)
	label = doc.get("project_name") or doc.get("boq_title") or doc.get("project") or ""
	notify(
		users_with_roles(roles),
		_("{0} {1} ({2}) waits for your action: {3}").format(_(doc.doctype), doc.name, label, _(state)),
		doc,
	)


# ---- Daily job -------------------------------------------------------------------------------------------------


def daily():
	record_progress()
	if cint(get_setting("enable_alerts")):
		send_alerts()


def send_alerts(on=None):
	on = getdate(on or nowdate())
	projects = {
		p.name: p
		for p in frappe.get_all(
			"Project",
			filters={"custom_is_gdl_project": 1, "custom_project_stage": ["in", LIVE_STAGES]},
			fields=["name", "project_name", "custom_project_stage", "custom_project_manager", "expected_end_date"],
		)
	}
	if not projects:
		return
	escalate_to = escalation_users()
	escalate_after = cint(get_setting("escalation_days"))
	remind = cint(get_setting("reminder_days"))

	_task_alerts(projects, on, escalate_to, escalate_after, remind)
	_project_end_alerts(projects, on, escalate_to, escalate_after, remind)
	_issue_alerts(projects, on, escalate_to, escalate_after)
	_approval_alerts(on, escalate_to, escalate_after)
	_budget_alerts(projects)


def _task_alerts(projects, on, escalate_to, escalate_after, remind):
	open_tasks = frappe.get_all(
		"Task",
		filters={
			"project": ["in", list(projects)],
			"status": ["not in", tasks.DONE],
			"is_group": 0,
			"is_template": 0,
			"exp_end_date": ["is", "set"],
		},
		fields=["name", "subject", "project", "status", "is_milestone", "exp_end_date", "custom_responsible"],
	)
	for t in open_tasks:
		p = projects[t.project]
		if p.custom_project_stage == "On Hold":
			continue
		due = getdate(t.exp_end_date)
		late = date_diff(on, due)
		users = [t.custom_responsible, p.custom_project_manager]
		kind = _("Milestone") if t.is_milestone else _("Task")
		if late > 0:
			escalated = late >= escalate_after
			subject = _("{0}{1} overdue by {2} day(s) on project {3}: {4}").format(
				_("Escalation: ") if escalated else "", kind, late, t.project, t.subject
			)
			notify(users + (escalate_to if escalated else []), subject, ("Task", t.name))
		elif t.is_milestone and 0 <= -late <= remind:
			notify(
				users,
				_("Milestone due on {0} on project {1}: {2}").format(frappe.format(due, "Date"), t.project, t.subject),
				("Task", t.name),
			)


def _project_end_alerts(projects, on, escalate_to, escalate_after, remind):
	for p in projects.values():
		if p.custom_project_stage != "In Progress" or not p.expected_end_date:
			continue
		late = date_diff(on, p.expected_end_date)
		if late > 0:
			escalated = late >= escalate_after
			notify(
				[p.custom_project_manager] + (escalate_to if escalated else []),
				_("{0}Project {1} ({2}) is {3} day(s) past its end date").format(
					_("Escalation: ") if escalated else "", p.name, p.project_name, late
				),
				("Project", p.name),
			)
		elif -late <= remind:
			notify(
				[p.custom_project_manager],
				_("Project {0} ({1}) is due to end on {2}").format(
					p.name, p.project_name, frappe.format(p.expected_end_date, "Date")
				),
				("Project", p.name),
			)


def _issue_alerts(projects, on, escalate_to, escalate_after):
	issues = frappe.get_all(
		"Project Issue",
		filters={"project": ["in", list(projects)], "severity": "Critical", "status": ["in", ["Open", "In Progress"]]},
		fields=["name", "subject", "project", "issue_type", "responsible", "raised_on", "due_date", "creation"],
	)
	for i in issues:
		overdue = i.due_date and getdate(i.due_date) < on
		age = date_diff(on, i.raised_on or i.creation)
		if not (overdue or age >= escalate_after):
			continue
		notify(
			[projects[i.project].custom_project_manager, i.responsible, *escalate_to],
			_("Escalation: critical {0} on project {1} open for {2} day(s): {3}").format(
				_(i.issue_type).lower(), i.project, age, i.subject
			),
			("Project Issue", i.name),
		)


def _approval_alerts(on, escalate_to, escalate_after):
	remind_after = cint(get_setting("approval_reminder_days"))
	pending = frappe.db.sql(
		"""select wa.name, wa.reference_doctype, wa.reference_name, wa.workflow_state, wa.creation,
			group_concat(r.role) as roles
		from `tabWorkflow Action` wa
			left join `tabWorkflow Action Permitted Role` r on r.parent = wa.name
		where wa.status = 'Open' and wa.reference_doctype in %(doctypes)s and wa.creation < %(cutoff)s
		group by wa.name""",
		{"doctypes": APPROVAL_DOCTYPES, "cutoff": get_datetime(add_days(on, -remind_after + 1))},
		as_dict=True,
	)
	for wa in pending:
		age = date_diff(on, wa.creation)
		escalated = age >= escalate_after
		approvers = users_with_roles([r for r in (wa.roles or "").split(",") if r])
		notify(
			approvers + (escalate_to if escalated else []),
			_("{0}{1} {2} has waited {3} day(s) for your action ({4})").format(
				_("Escalation: ") if escalated else "",
				_(wa.reference_doctype),
				wa.reference_name,
				age,
				_(wa.workflow_state),
			),
			(wa.reference_doctype, wa.reference_name),
		)


def _budget_alerts(projects):
	threshold = flt(get_setting("budget_alert_percent")) or 90
	with_budget = {
		b.project: b
		for b in frappe.get_all(
			"Project Budget",
			filters={"docstatus": 1, "project": ["in", list(projects)]},
			fields=["name", "project", "budget_owner", "company"],
		)
	}
	if not with_budget:
		return
	data = budget.summarize(with_budget)
	for (project, category, fy), v in data.items():
		if project not in with_budget or not v["revised"]:
			continue
		used = v["actual"] + v["committed"]
		percent = used / v["revised"] * 100
		if percent < threshold:
			continue
		b = with_budget[project]
		level = _("exceeded") if percent > 100 else _("reached {0}%").format(cint(threshold))
		notify(
			[projects[project].custom_project_manager, b.budget_owner],
			_("Budget alert: {0} / {1} of project {2} has {3}").format(category, fy, project, level),
			("Project Budget", b.name),
			message=_("Revised budget {0}, actual {1}, committed {2} ({3}% used).").format(
				frappe.format(v["revised"], "Currency"),
				frappe.format(v["actual"], "Currency"),
				frappe.format(v["committed"], "Currency"),
				flt(percent, 1),
			),
			once=True,
		)


# ---- Progress history ------------------------------------------------------------------------------------------


def record_progress(on=None):
	"""Weekly planned vs actual progress of every live GDL project, kept in its Progress History."""
	on = getdate(on or nowdate())
	for name in frappe.get_all(
		"Project", filters={"custom_is_gdl_project": 1, "custom_project_stage": ["in", PROGRESS_STAGES]}, pluck="name"
	):
		last = frappe.db.sql(
			"select max(log_date) from `tabProject Progress Log` where parent = %s and parenttype = 'Project'", name
		)[0][0]
		if last and date_diff(on, last) < 7:
			continue
		add_progress_entry(frappe.get_doc("Project", name), on)


def add_progress_entry(project, on=None):
	on = getdate(on or nowdate())
	planned = tasks.planned_progress(project, on=on)
	actual = flt(project.percent_complete, 1)
	idx = cint(
		frappe.db.sql(
			"select max(idx) from `tabProject Progress Log` where parent = %s and parenttype = 'Project'",
			project.name,
		)[0][0]
	)
	frappe.get_doc(
		{
			"doctype": "Project Progress Log",
			"parent": project.name,
			"parenttype": "Project",
			"parentfield": "custom_progress_history",
			"idx": idx + 1,
			"log_date": on,
			"planned_progress": planned,
			"actual_progress": actual,
			"variance": flt(actual - planned, 1),
		}
	).db_insert()
