import frappe
from frappe import _
from frappe.model.document import Document


class BudgetGLMapping(Document):
	def validate(self):
		self.validate_account()
		self.validate_item_groups()

	def validate_account(self):
		acc = frappe.db.get_value(
			"Account",
			self.gl_account,
			["company", "is_group", "disabled", "freeze_account", "account_type", "root_type"],
			as_dict=True,
		)
		if not acc:
			frappe.throw(_("Account {0} does not exist.").format(self.gl_account))
		if acc.company != self.company:
			frappe.throw(_("Account {0} does not belong to company {1}.").format(self.gl_account, self.company))
		if acc.is_group:
			frappe.throw(_("Account {0} is a group account. Select a ledger account.").format(self.gl_account))
		if acc.disabled:
			frappe.throw(_("Account {0} is disabled.").format(self.gl_account))
		if acc.freeze_account == "Yes":
			frappe.throw(_("Account {0} is frozen and cannot be used for transactions.").format(self.gl_account))

		category_type = frappe.db.get_value("Budget Category", self.budget_category, "category_type")
		if category_type == "CAPEX" and acc.account_type not in ("Fixed Asset", "Capital Work in Progress"):
			frappe.throw(
				_("CAPEX account {0} must have Account Type Fixed Asset (found {1}).").format(
					self.gl_account, acc.account_type or _("not set")
				)
			)
		if category_type == "Inventory":
			if acc.root_type != "Asset":
				frappe.throw(_("Inventory account {0} must be a Balance Sheet (Asset) account.").format(self.gl_account))
			if acc.account_type != "Stock":
				frappe.throw(
					_("Inventory account {0} must be configured as a Stock account (found {1}).").format(
						self.gl_account, acc.account_type or _("not set")
					)
				)

		duplicate = frappe.db.exists(
			"Budget GL Mapping",
			{"company": self.company, "gl_account": self.gl_account, "name": ["!=", self.name]},
		)
		if duplicate:
			frappe.throw(_("Account {0} is already mapped in {1}.").format(self.gl_account, duplicate))

	def validate_item_groups(self):
		seen = set()
		for row in self.item_groups:
			if row.item_group in seen:
				frappe.throw(_("Row {0}: Item Group {1} is listed twice.").format(row.idx, row.item_group))
			seen.add(row.item_group)
			other = frappe.db.sql(
				"""select m.name from `tabBudget Item Group Map` c join `tabBudget GL Mapping` m on m.name = c.parent
				where c.item_group = %s and m.company = %s and m.name != %s limit 1""",
				(row.item_group, self.company, self.name or ""),
			)
			if other:
				frappe.throw(
					_("Row {0}: Item Group {1} is already mapped in {2}.").format(row.idx, row.item_group, other[0][0])
				)
