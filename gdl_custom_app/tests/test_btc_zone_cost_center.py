"""A BTC transfer between zones moves the stock value between the zones' cost centers (same stock account)."""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt

from gdl_custom_app.tests import btc_test_utils as u


class TestBtcZoneCostCenter(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		u.setup_masters()
		u.make_receipt(qty=1, usd_rate=50000, zone=u.ZONE_A, wallet=u.WALLET_A)

	def tearDown(self):
		frappe.db.rollback()
		frappe.clear_document_cache("GDL Setting", "GDL Setting")

	def stock_by_cost_center(self, voucher):
		rows = frappe.get_all(
			"GL Entry",
			filters={"voucher_no": voucher, "account": u.STOCK_ACCOUNT, "is_cancelled": 0},
			fields=["cost_center", "debit", "credit"],
		)
		net = {}
		for r in rows:
			net[r.cost_center] = net.get(r.cost_center, 0) + flt(r.debit) - flt(r.credit)
		return {k: round(v, 2) for k, v in net.items() if round(v, 2)}

	def test_zone_to_zone_transfer_moves_value_between_cost_centers(self):
		se = u.make_transfer(0.2, from_zone=u.ZONE_A, to_zone=u.ZONE_B, to_wallet=u.WALLET_A, from_wallet=u.WALLET_A)
		value = 0.2 * 50000 * 90  # 0.2 BTC at USD 50,000 x 90
		self.assertEqual(self.stock_by_cost_center(se.name), {u.CC_B: value, u.CC_A: -value})

	def test_same_zone_transfer_posts_no_cost_center_move(self):
		se = u.make_transfer(0.2, from_zone=u.ZONE_A, to_zone=u.ZONE_A, from_wallet=u.WALLET_A, to_wallet=u.WALLET_B)
		self.assertEqual(self.stock_by_cost_center(se.name), {})

	def test_cancel_reverses_the_cost_center_move(self):
		se = u.make_transfer(0.2, from_zone=u.ZONE_A, to_zone=u.ZONE_B, to_wallet=u.WALLET_A, from_wallet=u.WALLET_A)
		se.cancel()
		self.assertEqual(self.stock_by_cost_center(se.name), {})


class TestPurchaseOrderWarehouseCostCenter(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		u.setup_masters()
		frappe.db.set_value("Warehouse", u.WAREHOUSE, "custom_cost_center", u.CC_B)
		frappe.clear_document_cache("Warehouse", u.WAREHOUSE)

	def tearDown(self):
		frappe.db.rollback()
		frappe.clear_document_cache("GDL Setting", "GDL Setting")

	def po(self, *rows):
		doc = frappe.new_doc("Purchase Order")  # not saved: only the rows are looked at
		for r in rows:
			doc.append("items", r)
		return doc

	def test_row_takes_the_warehouse_cost_center(self):
		from gdl_custom_app.utils.warehouse_cost_center import set_row_cost_centers

		doc = self.po({"item_code": "NOT-BTC", "warehouse": u.WAREHOUSE, "cost_center": u.CC_A})
		set_row_cost_centers(doc)
		self.assertEqual(doc.items[0].cost_center, u.CC_B)

	def test_row_without_a_warehouse_is_left_alone(self):
		from gdl_custom_app.utils.warehouse_cost_center import set_row_cost_centers

		doc = self.po({"item_code": "NOT-BTC", "warehouse": None, "cost_center": u.CC_A})
		set_row_cost_centers(doc)
		self.assertEqual(doc.items[0].cost_center, u.CC_A)

	def test_btc_row_is_left_to_the_zone_rule(self):
		from gdl_custom_app.utils.warehouse_cost_center import set_row_cost_centers

		doc = self.po({"item_code": u.ITEM, "warehouse": u.WAREHOUSE, "cost_center": u.CC_A})
		set_row_cost_centers(doc)
		self.assertEqual(doc.items[0].cost_center, u.CC_A)

	def test_material_request_rows_follow_the_warehouse_too(self):
		from gdl_custom_app.utils.warehouse_cost_center import set_row_cost_centers

		doc = frappe.new_doc("Material Request")
		doc.append("items", {"item_code": "NOT-BTC", "warehouse": u.WAREHOUSE, "cost_center": u.CC_A})
		set_row_cost_centers(doc)
		self.assertEqual(doc.items[0].cost_center, u.CC_B)
