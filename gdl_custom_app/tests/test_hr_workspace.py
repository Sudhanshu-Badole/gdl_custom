"""Separation inside Tenure, and the My Separation page."""

import frappe
from frappe.tests import IntegrationTestCase

from gdl_custom_app.gdl_hr import workspace


class TestHRWorkspace(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		workspace.apply()

	def tearDown(self):
		frappe.db.rollback()

	def labels(self, name):
		return [i.label for i in frappe.get_doc("Workspace Sidebar", name).items if i.type == "Link"]

	def test_tenure_has_the_separation_steps_and_no_grievance_or_training(self):
		labels = self.labels("Tenure")
		for wanted in ("Employee Onboarding", "Separation Request", "Employee Separation", "Exit Interview", "Full and Final Statement"):
			self.assertIn(wanted, labels)
		self.assertFalse([l for l in labels if "Grievance" in l or "Training" in l])

	def test_tenure_is_for_hr_and_my_separation_for_employees(self):
		self.assertEqual({r.role for r in frappe.get_doc("Workspace", "Tenure").roles}, set(workspace.HR_ROLES))
		self.assertEqual([r.role for r in frappe.get_doc("Workspace", "My Separation").roles], ["Employee"])
		self.assertEqual(
			self.labels("My Separation"), ["Home", "Separation Request", "Checklist", "Exit Interview", "Nomination"]
		)

	def test_the_separate_gdl_hr_page_is_gone_and_apply_can_repeat(self):
		workspace.apply()
		self.assertFalse(frappe.db.exists("Workspace", "GDL HR"))
		self.assertFalse(frappe.db.exists("Workspace Sidebar", "GDL HR"))
