"""Project Cost Category on the rows of project transactions.

Every cost row of a GDL project carries the budget category it is booked to. The category is filled in when it can
be derived (BOQ line -> segregation, Item Group, Expense Claim Type) and is required on rows of a GDL project."""

import frappe
from frappe import _

FIELD = "custom_cost_category"

# doctype -> child table holding the cost rows
TABLES = {
	"Material Request": "items",
	"Purchase Order": "items",
	"Purchase Receipt": "items",
	"Purchase Invoice": "items",
	"Stock Entry": "items",
	"Expense Claim": "expenses",
	"Journal Entry": "accounts",
}


def _rows(doc):
	"""(row, project) of the rows that are project cost rows of this document."""
	table = TABLES.get(doc.doctype)
	if not table:
		return []
	if doc.doctype == "Stock Entry" and doc.get("purpose") != "Material Issue":
		return []
	cost_accounts = _cost_accounts(doc) if doc.doctype == "Journal Entry" else None
	out = []
	for row in doc.get(table) or []:
		project = row.get("project") or (doc.get("project") if doc.doctype != "Journal Entry" else None)
		if not project:
			continue
		if cost_accounts is not None and row.account not in cost_accounts:
			continue
		out.append((row, project))
	return out


def _cost_accounts(doc):
	accounts = list({row.account for row in doc.get("accounts") or [] if row.get("account")})
	if not accounts:
		return set()
	return {
		a.name
		for a in frappe.get_all("Account", filters={"name": ["in", accounts]}, fields=["name", "report_type", "account_type"])
		if a.report_type == "Profit and Loss" or a.account_type == "Capital Work in Progress"
	}


class _GdlProjects(dict):
	def __missing__(self, project):
		self[project] = bool(frappe.db.get_value("Project", project, "custom_is_gdl_project"))
		return self[project]


def before_validate(doc, method=None):
	gdl = _GdlProjects()
	for row, project in _rows(doc):
		if not row.get(FIELD) and gdl[project]:
			category = default_category(doc, row)
			if category:
				row.set(FIELD, category)


def validate(doc, method=None):
	gdl = _GdlProjects()
	missing = [str(row.idx) for row, project in _rows(doc) if gdl[project] and not row.get(FIELD)]
	if missing:
		frappe.throw(
			_("Select the Project Cost Category on row(s) {0} of {1}: the project's budget is tracked by category.").format(
				", ".join(missing), _(doc.meta.get_field(TABLES[doc.doctype]).label)
			),
			title=_("Cost Category Required"),
		)


def default_category(doc, row):
	if row.get("custom_project_boq"):
		segregation = frappe.db.get_value("Project BOQ", row.custom_project_boq, "segregation")
		category = segregation and frappe.db.get_value("BOQ Segregation", segregation, "cost_category")
		if category:
			return category
	if doc.doctype == "Expense Claim" and row.get("expense_type"):
		return frappe.db.get_value("Expense Claim Type", row.expense_type, FIELD)
	# the Item's own group: row item_group fields can carry a default ("All Item Groups" on Material Request Item)
	item_group = (
		frappe.db.get_value("Item", row.item_code, "item_group") if row.get("item_code") else row.get("item_group")
	)
	return item_group_category(item_group) if item_group else None


def item_group_category(item_group):
	"""Category of the Item Group, or of its nearest parent group that has one."""
	group = frappe.db.get_value("Item Group", item_group, ["lft", "rgt"], as_dict=True)
	if not group:
		return None
	return frappe.db.get_value(
		"Item Group",
		{"lft": ["<=", group.lft], "rgt": [">=", group.rgt], FIELD: ["is", "set"]},
		FIELD,
		order_by="lft desc",
	)
