"""Project Expense: checked against the project budget, counted as committed until its Journal Entry is posted."""

from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from gdl_custom_app.gdl_project import budget
from gdl_custom_app.gdl_project.doctype.project_expense import project_expense as module


class TestProjectExpense(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.project = frappe.db.get_value("Project", {}, "name")
		if not self.project:
			self.skipTest("no Project")
		self.company = frappe.db.get_value("Project", self.project, "company") or frappe.db.get_value("Company", {}, "name")
		self.category = frappe.db.get_value("Project Cost Category", {}, "name")
		if not self.category:
			self.category = frappe.get_doc({"doctype": "Project Cost Category", "category_name": "TEST Cat"}).insert().name
		self.type = frappe.get_doc(
			{"doctype": "Project Expense Type", "expense_type_name": "TEST Forest Clearance", "cost_category": self.category}
		).insert()
		self.cwip = frappe.db.get_value("Account", {"company": self.company, "account_type": "Capital Work in Progress", "is_group": 0})
		if not self.cwip:
			self.skipTest("no CWIP account")

	def tearDown(self):
		frappe.db.rollback()

	def expense(self, amount):
		return frappe.get_doc(
			{
				"doctype": "Project Expense",
				"project": self.project,
				"company": self.company,
				"cwip_account": self.cwip,
				"items": [{"expense_type": self.type.name, "amount": amount, "description": "x"}],
			}
		)

	def totals(self, revised, actual=0, committed=0):
		return {self.category: {"revised": revised, "actual": actual, "committed": committed}}

	def test_category_comes_from_the_type_and_total_is_summed(self):
		doc = self.expense(1200)
		doc.insert()
		self.assertEqual((doc.items[0].cost_category, doc.total_amount), (self.category, 1200))

	def test_within_budget_submits(self):
		doc = self.expense(1000).insert()
		with mock.patch.object(budget, "get_active_budget", return_value="B"), mock.patch.object(
			module, "category_totals", return_value=self.totals(5000, actual=3000)
		):
			doc.check_budget()

	def test_over_budget_is_blocked(self):
		doc = self.expense(2500).insert()
		with mock.patch.object(budget, "get_active_budget", return_value="B"), mock.patch.object(
			module, "category_totals", return_value=self.totals(5000, actual=3000)
		):
			with self.assertRaises(frappe.ValidationError) as ctx:
				doc.check_budget()
		self.assertIn("more than the budget left", str(ctx.exception))

	def test_no_budget_is_blocked(self):
		doc = self.expense(10).insert()
		with mock.patch.object(budget, "get_active_budget", return_value=None):
			with self.assertRaises(frappe.ValidationError):
				doc.check_budget()

	def test_zero_amount_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			self.expense(0).insert()

	def test_unbooked_expenses_count_as_committed(self):
		doc = self.expense(700).insert()
		frappe.db.set_value("Project Expense", doc.name, "docstatus", 1)
		rows = budget.get_expense_commitments([self.project])
		self.assertEqual([r.amount for r in rows if r.voucher_no == doc.name], [700])
		self.assertEqual(budget.get_expense_commitments([self.project], exclude=("Project Expense", doc.name)), [])

	def test_journal_entry_books_cwip_with_project_and_category(self):
		cash = frappe.db.get_value("Account", {"company": self.company, "account_type": "Cash", "is_group": 0})
		cost_center = frappe.db.get_value("Cost Center", {"company": self.company, "is_group": 0})
		if not (cash and cost_center):
			self.skipTest("no cash account or cost center")
		doc = self.expense(900)
		doc.cost_center = cost_center
		doc.insert()
		frappe.db.set_value("Project Expense", doc.name, "docstatus", 1)
		doc.reload()
		name = doc.create_journal_entry(cash)
		je = frappe.get_doc("Journal Entry", name)
		debit = [r for r in je.accounts if r.debit_in_account_currency]
		self.assertEqual([(r.account, r.debit_in_account_currency, r.project, r.custom_cost_category) for r in debit],
			[(self.cwip, 900, self.project, self.category)])
		self.assertEqual(sum(r.credit_in_account_currency for r in je.accounts), 900)
		self.assertEqual(frappe.db.get_value("Project Expense", doc.name, "journal_entry"), name)
		with self.assertRaises(frappe.ValidationError):
			doc.reload().create_journal_entry(cash)
