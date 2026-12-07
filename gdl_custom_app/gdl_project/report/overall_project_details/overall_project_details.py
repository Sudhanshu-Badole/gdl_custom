"""Overall Project Details: one GDL project on one page: master data, schedule, progress, budget, BOQ, procurement
and issues, as a list of particulars grouped by section."""

import frappe
from frappe import _
from frappe.utils import date_diff, flt, fmt_money, formatdate, getdate, nowdate

from gdl_custom_app.gdl_project import budget, tasks


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.project:
		return columns(), []
	frappe.has_permission("Project", "read", filters.project, throw=True)
	return columns(), data(filters.project)


def columns():
	return [
		{"fieldname": "section", "label": _("Section"), "fieldtype": "Data", "width": 160},
		{"fieldname": "particular", "label": _("Particulars"), "fieldtype": "Data", "width": 260},
		{"fieldname": "value", "label": _("Value"), "fieldtype": "Data", "width": 420},
	]


def data(project):
	p = frappe.get_doc("Project", project)
	currency = frappe.get_cached_value("Company", p.company, "default_currency") if p.company else None
	money = lambda v: fmt_money(flt(v), currency=currency)  # noqa: E731
	date = lambda v: formatdate(v) if v else ""  # noqa: E731
	rows = []

	def section(title, items):
		for i, (label, value) in enumerate(items):
			rows.append({"section": title if i == 0 else "", "particular": label, "value": "" if value is None else str(value)})
		rows.append({})

	section(
		_("Project"),
		[
			(_("Project ID"), p.name),
			(_("Project Name"), p.project_name),
			(_("Project Type"), p.project_type),
			(_("Stage"), _(p.get("custom_project_stage") or "")),
			(_("Status"), _(p.status)),
			(_("Priority"), _(p.priority or "")),
			(_("Priority Basis"), _(p.get("custom_priority_basis") or "")),
			(_("Project Manager"), p.get("custom_project_manager")),
			(_("Department"), p.department),
			(_("Location"), p.get("custom_site_location")),
			(_("Cost Center"), p.cost_center),
			(_("CWIP Account"), p.get("custom_cwip_account")),
		],
	)

	baseline_end = p.get("custom_baseline_end_date")
	section(
		_("Schedule"),
		[
			(_("Expected Start / End"), f"{date(p.expected_start_date)} - {date(p.expected_end_date)}"),
			(_("Approved (Baseline) Start / End"), f"{date(p.get('custom_baseline_start_date'))} - {date(baseline_end)}"),
			(_("Execution Started On"), date(p.get("custom_execution_start_date"))),
			(_("Completed On"), date(p.get("custom_completion_date"))),
			(
				_("Schedule Variance (days)"),
				date_diff(p.expected_end_date, baseline_end) if baseline_end and p.expected_end_date else "",
			),
			(_("Schedule Revisions"), len(p.get("custom_schedule_revisions") or [])),
		],
	)

	task_list = tasks.get_tasks(project)
	today = getdate(nowdate())
	planned = tasks.planned_progress(p, task_list, today)
	milestones = [t for t in task_list if t.is_milestone]
	statuses = [tasks.milestone_status(t, today) for t in milestones]
	section(
		_("Progress"),
		[
			(_("Actual / Planned Progress"), f"{flt(p.percent_complete, 1)}% / {planned}%"),
			(_("Progress Method"), _(p.percent_complete_method or "")),
			(
				_("Tasks: Total / Completed / Overdue"),
				f"{len(task_list)} / {sum(1 for t in task_list if t.status == 'Completed')} / "
				f"{sum(1 for t in task_list if tasks.is_overdue(t, today))}",
			),
			(
				_("Milestones: Total / Achieved / Delayed"),
				f"{len(milestones)} / {sum(1 for s in statuses if s.startswith('Achieved'))} / "
				f"{statuses.count('Delayed')}",
			),
		],
	)

	b = budget.project_summary(project)
	t = b["totals"]
	section(
		_("Budget"),
		[
			(_("Project Budget"), b["budget"] or _("Not approved yet")),
			(_("Original / Revised Budget"), f"{money(t['original'])} / {money(t['revised'])}"),
			(_("Actual Cost"), money(t["actual"])),
			(_("Committed (open orders)"), money(t["committed"])),
			(_("Budget Variance (revised - actual)"), money(t["variance"])),
			(_("Remaining Budget"), money(t["remaining"])),
			(_("Used"), f"{t['used_percent']}%"),
		]
		+ [
			(_("  {0}").format(r["category"]), f"{money(r['actual'] + r['committed'])} of {money(r['revised'])}")
			for r in b["rows"]
		],
	)

	boqs = frappe.db.sql(
		"""select segregation, count(*) as boqs, sum(total_amount) as amount, sum(billed_amount) as billed
		from `tabProject BOQ` where project = %s and docstatus = 1 group by segregation""",
		project,
		as_dict=True,
	)
	section(
		_("BOQ"),
		[
			(_("{0} BOQs").format(r.segregation), f"{r.boqs}: {money(r.amount)}, billed {money(r.billed)}")
			for r in boqs
		]
		or [(_("Approved BOQs"), 0)],
	)

	po = frappe.db.sql(
		"""select count(distinct d.name), sum(i.base_net_amount)
		from `tabPurchase Order Item` i join `tabPurchase Order` d on d.name = i.parent
		where d.docstatus = 1 and coalesce(nullif(i.project, ''), d.project) = %s""",
		project,
	)[0]
	pi = frappe.db.sql(
		"""select count(distinct d.name), sum(i.base_net_amount)
		from `tabPurchase Invoice Item` i join `tabPurchase Invoice` d on d.name = i.parent
		where d.docstatus = 1 and coalesce(nullif(i.project, ''), d.project) = %s""",
		project,
	)[0]
	outstanding = frappe.db.sql(
		"""select sum(outstanding_amount) from `tabPurchase Invoice` d
		where d.docstatus = 1 and exists (select 1 from `tabPurchase Invoice Item` i where i.parent = d.name
			and coalesce(nullif(i.project, ''), d.project) = %s)""",
		project,
	)[0][0]
	section(
		_("Procurement"),
		[
			(_("Purchase Orders"), f"{po[0]}: {money(po[1])}"),
			(_("Vendor Bills"), f"{pi[0]}: {money(pi[1])}"),
			(_("Outstanding on Bills"), money(outstanding)),
		],
	)

	issues = frappe.get_all(
		"Project Issue",
		filters={"project": project},
		fields=["issue_type", "severity", "status"],
	)
	open_issues = [i for i in issues if i.status in ("Open", "In Progress")]
	section(
		_("Issues & Risks"),
		[
			(_("Open Issues / Risks"), f"{sum(1 for i in open_issues if i.issue_type == 'Issue')} / "
			f"{sum(1 for i in open_issues if i.issue_type == 'Risk')}"),
			(_("Open Critical / High"), sum(1 for i in open_issues if i.severity in ("Critical", "High"))),
			(_("Closed or Mitigated"), len(issues) - len(open_issues)),
		],
	)
	if p.get("custom_closure_remarks") or p.get("custom_cancellation_reason"):
		section(
			_("Closure"),
			[
				(_("Closure Review Remarks"), p.get("custom_closure_remarks")),
				(_("Cancellation Reason"), p.get("custom_cancellation_reason")),
			],
		)
	return rows
