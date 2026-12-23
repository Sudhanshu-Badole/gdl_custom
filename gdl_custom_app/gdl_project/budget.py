"""Project Budget vs Actual: the approved budget by Cost Category and Financial Year, the actual cost and the open
commitments booked to a project, and the budget checks on BOQs (blocking) and purchase documents (warning only).

Where the cost comes from:

* Purchase Invoice: rows of non-stock items (services, civil works, assets). Stock items become project cost when
  they are issued to the project, so counting the bill as well would count them twice.
* Stock Entry: Material Issue rows tagged to the project.
* Expense Claim: approved, sanctioned amount.
* Journal Entry: rows on profit-and-loss or CWIP accounts, debit minus credit.
* Timesheet: costing amount, booked to the Timesheet Cost Category of GDL Project Settings.

Committed = what a submitted, not closed Purchase Order still has to bring: the unbilled part of non-stock rows and
the unreceived part of stock rows. Costs without a Cost Category are reported as "Unclassified"."""

import bisect

import frappe
from frappe import _
from frappe.utils import flt, fmt_money, getdate

UNCLASSIFIED = "Unclassified"
SETTINGS = "GDL Project Settings"
SETTING_DEFAULTS = {
	"boq_budget_check": 1,
	"budget_alert_percent": 90,
	"enable_alerts": 1,
	"reminder_days": 7,
	"approval_reminder_days": 2,
	"escalation_days": 3,
}


def get_setting(fieldname):
	"""Single values are only stored once the settings were saved: fall back to the field defaults until then."""
	value = frappe.db.get_single_value(SETTINGS, fieldname)
	if value is None and fieldname in SETTING_DEFAULTS:
		return SETTING_DEFAULTS[fieldname]
	return value


# ---- Fiscal years ----------------------------------------------------------------------------------------------


class FiscalYears:
	"""Maps dates to the Fiscal Year of the company (fiscal years without companies apply to every company)."""

	def __init__(self, company=None):
		years = frappe.db.sql(
			"""select fy.name, fy.year_start_date, fy.year_end_date
			from `tabFiscal Year` fy
			where fy.disabled = 0
				and (not exists (select 1 from `tabFiscal Year Company` c where c.parent = fy.name)
					or exists (select 1 from `tabFiscal Year Company` c where c.parent = fy.name and c.company = %s))
			order by fy.year_start_date""",
			company or "",
			as_dict=True,
		)
		self.years = years
		self.starts = [getdate(y.year_start_date) for y in years]

	def of(self, date):
		if not date:
			return None
		date = getdate(date)
		i = bisect.bisect_right(self.starts, date) - 1
		if i >= 0 and date <= getdate(self.years[i].year_end_date):
			return self.years[i].name
		return None


# ---- Budget ----------------------------------------------------------------------------------------------------


def get_active_budget(project):
	"""Name of the approved (submitted) Project Budget of the project, if any."""
	return frappe.db.get_value("Project Budget", {"project": project, "docstatus": 1}, "name")


def get_budget_lines(projects):
	"""{(project, category, fiscal_year): {"original": x, "revised": y}} of the approved budgets."""
	if not projects:
		return {}
	rows = frappe.db.sql(
		"""select b.project, i.cost_category, i.fiscal_year,
			sum(i.original_amount) as original, sum(i.revised_amount) as revised
		from `tabProject Budget Item` i join `tabProject Budget` b on b.name = i.parent
		where b.docstatus = 1 and b.project in %(projects)s
		group by b.project, i.cost_category, i.fiscal_year""",
		{"projects": tuple(projects)},
		as_dict=True,
	)
	return {
		(r.project, r.cost_category, r.fiscal_year): {"original": flt(r.original), "revised": flt(r.revised)}
		for r in rows
	}


# ---- Actual cost and commitments -------------------------------------------------------------------------------


def _project_expr(row_alias, doc_alias):
	return f"coalesce(nullif({row_alias}.project, ''), {doc_alias}.project)"


def get_cost_entries(projects, exclude=None):
	"""Every actual cost line of the projects: dicts of project, cost_category, date, amount, voucher_type, voucher_no.

	`exclude` = (doctype, name) leaves one document out (the one being checked)."""
	if not projects:
		return []
	values = {
		"projects": tuple(projects),
		"manpower": get_setting("manpower_cost_category") or None,
		"ex_type": exclude[0] if exclude else "",
		"ex_name": exclude[1] if exclude else "",
	}
	pi_project = _project_expr("d", "p")
	se_project = _project_expr("d", "p")
	ec_project = _project_expr("d", "p")
	return frappe.db.sql(
		f"""
		select {pi_project} as project, d.custom_cost_category as cost_category, p.posting_date as date,
			d.base_net_amount as amount, 'Purchase Invoice' as voucher_type, p.name as voucher_no
		from `tabPurchase Invoice Item` d
			join `tabPurchase Invoice` p on p.name = d.parent
			left join `tabItem` it on it.name = d.item_code
		where p.docstatus = 1 and ifnull(it.is_stock_item, 0) = 0 and {pi_project} in %(projects)s
			and not (%(ex_type)s = 'Purchase Invoice' and p.name = %(ex_name)s)

		union all
		select {se_project}, d.custom_cost_category, p.posting_date, d.amount, 'Stock Entry', p.name
		from `tabStock Entry Detail` d join `tabStock Entry` p on p.name = d.parent
		where p.docstatus = 1 and p.purpose = 'Material Issue' and {se_project} in %(projects)s
			and not (%(ex_type)s = 'Stock Entry' and p.name = %(ex_name)s)

		union all
		select {ec_project}, d.custom_cost_category, p.posting_date, d.base_sanctioned_amount, 'Expense Claim', p.name
		from `tabExpense Claim Detail` d join `tabExpense Claim` p on p.name = d.parent
		where p.docstatus = 1 and p.approval_status = 'Approved' and {ec_project} in %(projects)s
			and not (%(ex_type)s = 'Expense Claim' and p.name = %(ex_name)s)

		union all
		select d.project, d.custom_cost_category, p.posting_date, d.debit - d.credit, 'Journal Entry', p.name
		from `tabJournal Entry Account` d
			join `tabJournal Entry` p on p.name = d.parent
			join `tabAccount` acc on acc.name = d.account
		where p.docstatus = 1 and d.project in %(projects)s
			and (acc.report_type = 'Profit and Loss' or acc.account_type = 'Capital Work in Progress')
			and not (%(ex_type)s = 'Journal Entry' and p.name = %(ex_name)s)

		union all
		select d.project, %(manpower)s, date(d.from_time), d.base_costing_amount, 'Timesheet', p.name
		from `tabTimesheet Detail` d join `tabTimesheet` p on p.name = d.parent
		where p.docstatus = 1 and d.project in %(projects)s and d.base_costing_amount != 0
		""",
		values,
		as_dict=True,
	)


def get_expense_commitments(projects, exclude=None):
	"""Submitted Project Expenses whose Journal Entry is not posted yet: they will become actual cost."""
	if not projects:
		return []
	return frappe.db.sql(
		"""select p.project, d.cost_category, p.posting_date as date, d.amount,
			'Project Expense' as voucher_type, p.name as voucher_no
		from `tabProject Expense Item` d
			join `tabProject Expense` p on p.name = d.parent
			left join `tabJournal Entry` j on j.name = p.journal_entry
		where p.docstatus = 1 and p.project in %(projects)s and ifnull(j.docstatus, 0) != 1
			and p.name != %(ex_name)s""",
		{"projects": tuple(projects), "ex_name": exclude[1] if exclude and exclude[0] == "Project Expense" else ""},
		as_dict=True,
	)


def get_commitments(projects, exclude=None):
	"""Open amounts of submitted, not closed Purchase Orders of the projects, and of Project Expenses not booked yet."""
	if not projects:
		return []
	return _purchase_commitments(projects, exclude) + get_expense_commitments(projects, exclude)


def _purchase_commitments(projects, exclude=None):
	project = _project_expr("d", "p")
	return frappe.db.sql(
		f"""select {project} as project, d.custom_cost_category as cost_category, p.transaction_date as date,
			case when ifnull(it.is_stock_item, 0) = 1
				then d.base_net_amount * greatest(0, 1 - ifnull(d.received_qty, 0) / nullif(d.qty, 0))
				else d.base_net_amount * greatest(0, 1 - ifnull(d.billed_amt, 0) / nullif(d.amount, 0))
			end as amount,
			'Purchase Order' as voucher_type, p.name as voucher_no
		from `tabPurchase Order Item` d
			join `tabPurchase Order` p on p.name = d.parent
			left join `tabItem` it on it.name = d.item_code
		where p.docstatus = 1 and p.status not in ('Closed', 'Completed') and {project} in %(projects)s
			and p.name != %(ex_name)s""",
		{"projects": tuple(projects), "ex_name": exclude[1] if exclude and exclude[0] == "Purchase Order" else ""},
		as_dict=True,
	)


def summarize(projects, company=None, exclude=None):
	"""{(project, category, fiscal_year): {original, revised, actual, committed}} for the projects.

	Costs dated outside every Fiscal Year are kept under fiscal year None."""
	projects = list(projects)
	fys = FiscalYears(company)
	out = {}

	def bucket(key):
		return out.setdefault(key, {"original": 0.0, "revised": 0.0, "actual": 0.0, "committed": 0.0})

	for key, amounts in get_budget_lines(projects).items():
		b = bucket(key)
		b["original"] += amounts["original"]
		b["revised"] += amounts["revised"]
	for field, entries in (("actual", get_cost_entries(projects, exclude)), ("committed", get_commitments(projects, exclude))):
		for e in entries:
			b = bucket((e.project, e.cost_category or UNCLASSIFIED, fys.of(e.date)))
			b[field] += flt(e.amount)
	return out


def project_summary(project):
	"""Budget lines of one project by Cost Category (all fiscal years), with totals, for the Project form."""
	company = frappe.db.get_value("Project", project, "company")
	data = summarize([project], company)
	by_category = {}
	for (_project, category, _fy), v in data.items():
		c = by_category.setdefault(category, {"original": 0.0, "revised": 0.0, "actual": 0.0, "committed": 0.0})
		for k in c:
			c[k] += v[k]
	rows = []
	totals = {"original": 0.0, "revised": 0.0, "actual": 0.0, "committed": 0.0}
	for category in sorted(by_category, key=lambda c: (c == UNCLASSIFIED, c)):
		c = by_category[category]
		for k in totals:
			totals[k] += c[k]
		rows.append(dict(category=category, **_with_derived(c)))
	return {
		"budget": get_active_budget(project),
		"rows": rows,
		"totals": _with_derived(totals),
		"currency": frappe.get_cached_value("Company", company, "default_currency") if company else None,
	}


def _with_derived(v):
	used = flt(v["actual"]) + flt(v["committed"])
	revised = flt(v["revised"])
	return {
		**v,
		"used": used,
		"variance": revised - flt(v["actual"]),
		"remaining": revised - used,
		"used_percent": flt(used / revised * 100, 1) if revised else (100.0 if used else 0.0),
	}


# ---- BOQ budget check (blocking) -------------------------------------------------------------------------------


def check_boq_budget(boq):
	"""The approved BOQs of a Cost Category, with this one, must stay within the revised Project Budget of that
	category (all fiscal years together: a BOQ is a quantity plan, not a dated spend)."""
	if not frappe.utils.cint(get_setting("boq_budget_check")):
		return
	budget = get_active_budget(boq.project)
	if not budget:
		frappe.throw(
			_("Project {0} has no approved Project Budget. Approve the budget before validating the BOQ.").format(
				frappe.bold(boq.project)
			),
			title=_("Project Budget Required"),
		)
	category = frappe.db.get_value("BOQ Segregation", boq.segregation, "cost_category")
	if not category:
		frappe.throw(
			_("Set the Project Cost Category of BOQ Segregation {0} to check the BOQ against the budget.").format(
				frappe.bold(boq.segregation)
			)
		)
	revised = flt(
		frappe.db.sql(
			"""select sum(revised_amount) from `tabProject Budget Item` where parent = %s and cost_category = %s""",
			(budget, category),
		)[0][0]
	)
	approved = flt(
		frappe.db.sql(
			"""select sum(b.total_amount)
			from `tabProject BOQ` b join `tabBOQ Segregation` s on s.name = b.segregation
			where b.project = %s and b.docstatus = 1 and s.cost_category = %s and b.name != %s""",
			(boq.project, category, boq.name),
		)[0][0]
	)
	if approved + flt(boq.total_amount) > revised + 0.005:
		currency = frappe.get_cached_value("Company", boq.company, "default_currency") if boq.company else None
		frappe.throw(
			_(
				"BOQ amount {0} exceeds the remaining {1} budget of the project: revised budget {2}, already in "
				"approved BOQs {3}, available {4}. Revise the Project Budget or reduce the BOQ."
			).format(
				fmt_money(boq.total_amount, currency=currency),
				frappe.bold(category),
				fmt_money(revised, currency=currency),
				fmt_money(approved, currency=currency),
				fmt_money(revised - approved, currency=currency),
			),
			title=_("Over Budget"),
		)


# ---- Purchase Order / Purchase Invoice (warning only) ----------------------------------------------------------


def warn_purchase(doc, method=None):
	"""Warn, without blocking, when a Purchase Order or a direct Purchase Invoice takes a budget line over."""
	if doc.docstatus != 0 or frappe.flags.in_import:
		return
	new = {}
	date = doc.get("transaction_date") or doc.get("posting_date")
	stock_items = _stock_items(doc)
	for row in doc.get("items"):
		project = row.get("project") or doc.get("project")
		if not project or not row.get("custom_cost_category") or not _is_gdl(project):
			continue
		if doc.doctype == "Purchase Invoice" and (row.get("po_detail") or row.item_code in stock_items):
			continue  # billing an order already counted as committed / stock counted when issued
		key = (project, row.custom_cost_category)
		new[key] = new.get(key, 0.0) + flt(row.base_net_amount or row.net_amount or row.amount)
	if not new:
		return

	fys = FiscalYears(doc.company)
	fy = fys.of(date)
	data = summarize({p for p, _c in new}, doc.company, exclude=(doc.doctype, doc.name))
	currency = frappe.get_cached_value("Company", doc.company, "default_currency")
	messages = []
	for (project, category), amount in new.items():
		line = data.get((project, category, fy))
		if not line or not (line["original"] or line["revised"]):
			messages.append(
				_("Project {0} has no approved budget for {1} in fiscal year {2}.").format(
					frappe.bold(project), frappe.bold(category), fy or _("(none)")
				)
			)
			continue
		available = line["revised"] - line["actual"] - line["committed"]
		if amount > available + 0.005:
			messages.append(
				_("{0} / {1} ({2}): this document {3}, available budget {4}.").format(
					frappe.bold(project),
					frappe.bold(category),
					fy,
					fmt_money(amount, currency=currency),
					fmt_money(available, currency=currency),
				)
			)
	if messages:
		frappe.msgprint(
			"<br>".join(messages) + "<br><br>" + _("You can still save and submit; the overrun is reported."),
			title=_("Project Budget Exceeded"),
			indicator="orange",
		)


def _stock_items(doc):
	codes = list({row.item_code for row in doc.get("items") if row.get("item_code")})
	if not codes:
		return set()
	return set(frappe.get_all("Item", filters={"name": ["in", codes], "is_stock_item": 1}, pluck="name"))


def _is_gdl(project):
	return bool(frappe.db.get_value("Project", project, "custom_is_gdl_project"))
