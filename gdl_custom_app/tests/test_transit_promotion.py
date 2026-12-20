"""Final Target Warehouse of a transit transfer (point 27) and the next promotion date (point 23)."""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_months, getdate, nowdate

from gdl_custom_app.gdl_hr import promotion
from gdl_custom_app.utils import transit


class TestTransit(IntegrationTestCase):
	def tearDown(self):
		frappe.db.rollback()

	def entry(self, **extra):
		doc = frappe.new_doc("Stock Entry")
		doc.update({"purpose": "Material Transfer", "add_to_transit": 1, **extra})
		doc.append("items", {"item_code": "X", "s_warehouse": "A", "t_warehouse": "Goods In Transit - GDL"})
		return doc

	def test_final_target_is_mandatory_through_transit(self):
		with self.assertRaises(frappe.ValidationError):
			transit.validate(self.entry())
		with self.assertRaises(frappe.ValidationError):  # the transit warehouse is not a destination
			transit.validate(self.entry(custom_final_target_warehouse="Goods In Transit - GDL"))
		transit.validate(self.entry(custom_final_target_warehouse="Stores - GDL"))

	def test_receiving_entry_takes_the_final_warehouse(self):
		out = frappe.db.get_value("Stock Entry", {"docstatus": 1}, "name")
		if not out:
			self.skipTest("no stock entry to point at")
		frappe.db.set_value("Stock Entry", out, "custom_final_target_warehouse", "Stores - GDL")
		doc = frappe.new_doc("Stock Entry")
		doc.update({"purpose": "Material Transfer", "outgoing_stock_entry": out})
		doc.append("items", {"item_code": "X", "s_warehouse": "Goods In Transit - GDL"})
		transit.validate(doc)
		self.assertEqual((doc.custom_final_target_warehouse, doc.items[0].t_warehouse), ("Stores - GDL",) * 2)

	def test_final_warehouse_users_are_told_on_arrival(self):
		doc = self.entry(custom_final_target_warehouse="Stores - GDL")
		doc.name = "MAT-STE-TEST"
		before = frappe.db.count("Notification Log")
		with patch.object(transit, "transit_users", return_value=["Administrator"]), patch(
			"frappe.sendmail"
		) as mail:
			frappe.set_user("test@example.com")
			try:
				transit.notify_arrival(doc)
			finally:
				frappe.set_user("Administrator")
		self.assertEqual(frappe.db.count("Notification Log"), before + 1)
		self.assertTrue(mail.called)

	def test_no_notice_when_not_in_transit(self):
		doc = self.entry(custom_final_target_warehouse="Stores - GDL", add_to_transit=0)
		with patch("frappe.sendmail") as mail:
			transit.notify_arrival(doc)
		self.assertFalse(mail.called)


class TestPromotionDate(IntegrationTestCase):
	def tearDown(self):
		frappe.db.rollback()

	def grade(self, years):
		name = frappe.db.get_value("Employee Grade", {}, "name")
		if not name:
			self.skipTest("no employee grade")
		frappe.db.set_value("Employee Grade", name, "custom_years_for_promotion", years)
		frappe.clear_document_cache("Employee Grade", name)
		return name

	def test_next_date_is_years_after_joining_or_last_promotion(self):
		grade = self.grade(3)
		emp = frappe._dict(grade=grade, date_of_joining="2022-02-15", custom_last_promotion_date=None)
		self.assertEqual(promotion.calculate_next_promotion_date(emp), getdate("2025-02-15"))
		emp.custom_last_promotion_date = "2024-06-01"
		self.assertEqual(promotion.calculate_next_promotion_date(emp), getdate("2027-06-01"))

	def test_no_date_without_years(self):
		grade = self.grade(0)
		emp = frappe._dict(grade=grade, date_of_joining="2022-02-15")
		self.assertIsNone(promotion.calculate_next_promotion_date(emp))

	def test_new_employee_gets_the_date_filled(self):
		doc = frappe.new_doc("Employee")
		doc.update({"grade": self.grade(2.5), "date_of_joining": "2023-01-10"})
		promotion.validate(doc)
		self.assertEqual(getdate(doc.custom_next_promotion_date), add_months(getdate("2023-01-10"), 30))

	def test_reminder_goes_out_once_for_a_due_date(self):
		emp = frappe.db.get_value("Employee", {"status": "Active"}, "name")
		due = add_days(nowdate(), 60)
		frappe.db.set_value("Employee", emp, {"custom_next_promotion_date": due, "custom_promotion_reminder_for": None})
		with patch("frappe.sendmail") as mail:
			promotion.send_reminders()
			promotion.send_reminders()
		self.assertEqual(getdate(frappe.db.get_value("Employee", emp, "custom_promotion_reminder_for")), getdate(due))
		self.assertLessEqual(mail.call_count, 1)
