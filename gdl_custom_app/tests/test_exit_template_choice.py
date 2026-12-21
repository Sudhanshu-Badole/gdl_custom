"""Two employees in separation can get different exit questionnaires."""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from gdl_custom_app.gdl_hr import exit_interview


class TestExitTemplateChoice(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.db.rollback()

	def template(self, name, questions):
		doc = frappe.get_doc(
			{
				"doctype": "Exit Interview Template",
				"template_name": name,
				"is_active": 1,
				"questions": [{"part": "Part I", "question": q, "answer_type": "Text"} for q in questions],
			}
		)
		return doc.insert(ignore_permissions=True).name

	def interviews(self):
		rows = frappe.get_all(
			"Exit Interview",
			filters={"status": "Pending", "custom_separation_request": ["is", "set"]},
			fields=["name", "employee"],
		)
		rows = [r for r in rows if frappe.db.get_value("Employee", r.employee, "user_id")]
		if len(rows) < 2:
			self.skipTest("needs two pending exit interviews whose employees have a user")
		return [frappe.get_doc("Exit Interview", r.name) for r in rows[:2]]

	def test_each_interview_sends_its_own_questions(self):
		first, second = self.interviews()
		short = self.template("TEST Short", ["Why are you leaving?"])
		long = self.template("TEST Long", ["Why are you leaving?", "Would you return?", "Any advice?"])
		first.db_set("custom_template", short)
		second.db_set("custom_template", long)
		first.reload()
		second.reload()
		with patch.object(exit_interview, "notify_employee"):
			a = frappe.get_doc("Exit Interview Response", exit_interview.create_response(first))
			b = frappe.get_doc("Exit Interview Response", exit_interview.create_response(second))
		self.assertEqual((a.template, len(a.answers)), (short, 1))
		self.assertEqual((b.template, len(b.answers)), (long, 3))

	def test_no_choice_uses_the_default_template(self):
		first, _ = self.interviews()
		first.db_set("custom_template", None)
		first.reload()
		self.assertEqual(exit_interview.get_template(first), exit_interview.get_template())
