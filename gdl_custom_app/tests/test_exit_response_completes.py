"""Submitting the exit questionnaire completes the exit interview."""

import frappe
import frappe.utils
from frappe.tests import IntegrationTestCase


class TestExitResponseCompletes(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.db.rollback()

	def test_submit_completes_the_interview(self):
		employee = frappe.db.get_value("Employee", {"status": "Active"}, ["name", "company"], as_dict=True)
		frappe.db.set_value("Employee", employee.name, "relieving_date", frappe.utils.add_days(frappe.utils.nowdate(), 30))
		interview = frappe.get_doc(
			{"doctype": "Exit Interview", "employee": employee.name, "company": employee.company, "status": "Pending"}
		).insert(ignore_permissions=True)
		template = frappe.get_doc(
			{
				"doctype": "Exit Interview Template",
				"template_name": "TEST Complete",
				"is_active": 1,
				"questions": [{"part": "Part I", "question": "Why?", "answer_type": "Text"}],
			}
		).insert(ignore_permissions=True)
		response = frappe.get_doc(
			{
				"doctype": "Exit Interview Response",
				"employee": employee.name,
				"exit_interview": interview.name,
				"template": template.name,
				"answers": [{"part": "Part I", "question": "Why?", "answer_type": "Text", "answer": "Better offer"}],
			}
		).insert(ignore_permissions=True)
		self.assertEqual(frappe.db.get_value("Exit Interview", interview.name, "status"), "Pending")
		response.submit()
		self.assertEqual(frappe.db.get_value("Exit Interview", interview.name, "status"), "Completed")
