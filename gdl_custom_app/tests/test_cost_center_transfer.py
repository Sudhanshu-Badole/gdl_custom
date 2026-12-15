"""Material Transfer and Asset Transfer move the cost center with the stock / asset.

All data is created inside the test and rolled back, so the site is left untouched."""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt, nowdate

from gdl_custom_app.tests.test_project_phase1 import make_item, make_item_group

COMPANY = "GreenDigital Limited"
SOURCE_WH, TARGET_WH, NO_CC_WH = "Gedu - WH - GDL", "Dagapela - WH - GDL", "Centralized Store - WH - GDL"
SOURCE_CC, TARGET_CC = "GED - Gedu - GDL", "DAG - Dagapela - GDL"
GROUP = "CCTEST Group"


def balance(account, cost_center, voucher_no):
	rows = frappe.get_all(
		"GL Entry",
		filters={"voucher_no": voucher_no, "account": account, "cost_center": cost_center, "is_cancelled": 0},
		fields=["debit", "credit"],
	)
	return sum(flt(r.debit) - flt(r.credit) for r in rows)


class CostCenterBase(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.assertTrue(frappe.get_cached_value("Company", COMPANY, "enable_perpetual_inventory"))

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()


class StockBase(CostCenterBase):
	def setUp(self):
		super().setUp()
		make_item_group(GROUP)
		self.item = make_item(
			"CCTEST-STOCK",
			"Nos",
			GROUP,
			is_stock_item=1,
			valuation_rate=100,
			item_defaults=[
				{
					"company": COMPANY,
					"default_inventory_account": frappe.get_cached_value(
						"Company", COMPANY, "default_inventory_account"
					),
				}
			],
		)
		receipt = self.stock_entry("Material Receipt", t_warehouse=SOURCE_WH, basic_rate=100, qty=10)
		self.assertEqual(receipt.docstatus, 1)

	def stock_entry(self, purpose, submit=True, **row):
		row.setdefault("qty", 4)
		doc = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": purpose,
				"purpose": purpose,
				"company": COMPANY,
				"items": [{"item_code": self.item, **({"cost_center": "HO - Head Office - GDL"} if "cost_center" not in row else {}), **row}],
			}
		).insert()
		if submit:
			doc.submit()
		return doc

	def stock_account(self, warehouse):
		return frappe.get_cached_value("Company", COMPANY, "default_inventory_account")



class TestMaterialTransferCostCenter(StockBase):
	def test_transfer_moves_value_between_cost_centers(self):
		doc = self.stock_entry("Material Transfer", s_warehouse=SOURCE_WH, t_warehouse=TARGET_WH)
		account = self.stock_account(SOURCE_WH)
		# 4 x 100 at the valuation rate
		self.assertEqual(balance(account, TARGET_CC, doc.name), 400)
		self.assertEqual(balance(account, SOURCE_CC, doc.name), -400)
		# the stock account itself does not change
		total = frappe.db.sql(
			"select sum(debit-credit) from `tabGL Entry` where voucher_no=%s and account=%s and is_cancelled=0",
			(doc.name, account),
		)[0][0]
		self.assertEqual(flt(total), 0)

	def test_cancel_reverses_the_entry(self):
		doc = self.stock_entry("Material Transfer", s_warehouse=SOURCE_WH, t_warehouse=TARGET_WH)
		doc.cancel()
		live = frappe.db.count("GL Entry", {"voucher_no": doc.name, "is_cancelled": 0})
		self.assertEqual(live, 0)

	def test_same_cost_center_adds_no_entry(self):
		frappe.db.set_value("Warehouse", TARGET_WH, "custom_cost_center", SOURCE_CC)
		frappe.clear_cache(doctype="Warehouse")
		doc = self.stock_entry("Material Transfer", s_warehouse=SOURCE_WH, t_warehouse=TARGET_WH)
		self.assertEqual(frappe.db.count("GL Entry", {"voucher_no": doc.name, "is_cancelled": 0}), 0)

	def test_warehouse_without_cost_center_blocks_transfer(self):
		with self.assertRaises(frappe.ValidationError):
			self.stock_entry("Material Transfer", s_warehouse=SOURCE_WH, t_warehouse=NO_CC_WH, submit=False)
		with self.assertRaises(frappe.ValidationError):
			self.stock_entry("Material Transfer", s_warehouse=NO_CC_WH, t_warehouse=TARGET_WH, submit=False)


class TestAssetTransferCostCenter(CostCenterBase):
	def setUp(self):
		super().setUp()
		make_item_group(GROUP)
		self.item = make_item(
			"CCTEST-ASSET", "Nos", GROUP, is_fixed_asset=1, asset_category="Data Processing Equipment"
		)
		self.location, self.new_location = (self.make_location(f"CCTEST Location {n}") for n in (1, 2))
		self.asset = self.make_asset()

	def make_location(self, name):
		if not frappe.db.exists("Location", name):
			frappe.get_doc({"doctype": "Location", "location_name": name}).insert()
		return name

	def make_asset(self):
		category = frappe.get_doc("Asset Category", "Data Processing Equipment")
		asset = frappe.get_doc(
			{
				"doctype": "Asset",
				"item_code": self.item,
				"asset_name": "CCTEST Asset",
				"asset_category": category.name,
				"company": COMPANY,
				"location": self.location,
				"asset_type": "Existing Asset",
				"net_purchase_amount": 1200,
				"purchase_date": nowdate(),
				"available_for_use_date": nowdate(),
				"cost_center": SOURCE_CC,
				"calculate_depreciation": 0,
			}
		).insert()
		asset.submit()
		return asset

	def movement(self, target=TARGET_CC, submit=True, back=False):
		doc = frappe.get_doc(
			{
				"doctype": "Asset Movement",
				"company": COMPANY,
				"purpose": "Transfer",
				"transaction_date": frappe.utils.now_datetime(),
				"assets": [{"asset": self.asset.name, "source_location": self.new_location if back else self.location, "target_location": self.location if back else self.new_location}],
			}
		)
		if target:
			doc.assets[0].custom_target_cost_center = target
		doc.insert()
		if submit:
			doc.submit()
		return doc

	def asset_cc(self):
		return frappe.db.get_value("Asset", self.asset.name, "cost_center")

	def test_target_cost_center_is_mandatory(self):
		with self.assertRaises(frappe.ValidationError):
			self.movement(target=None, submit=False)

	def test_target_cost_center_comes_from_the_target_location(self):
		frappe.db.set_value("Location", self.new_location, "custom_cost_center", TARGET_CC)
		movement = self.movement(target=None)
		self.assertEqual(movement.assets[0].custom_target_cost_center, TARGET_CC)
		self.assertEqual(self.asset_cc(), TARGET_CC)

	def test_submit_moves_cost_center_and_cancel_restores_it(self):
		movement = self.movement()
		self.assertEqual(movement.assets[0].custom_source_cost_center, SOURCE_CC)
		self.assertEqual(self.asset_cc(), TARGET_CC)
		movement.cancel()
		self.assertEqual(self.asset_cc(), SOURCE_CC)

	def test_balance_entry_when_enabled(self):
		frappe.db.set_single_value("GDL Setting", "move_asset_balances_on_transfer", 1)
		movement = self.movement()
		je = frappe.db.get_value("Asset Movement Item", {"parent": movement.name}, "custom_cost_center_journal_entry")
		self.assertTrue(je)
		account = frappe.db.get_value("Asset Category Account", {"parent": "Data Processing Equipment", "company_name": COMPANY}, "fixed_asset_account")
		self.assertEqual(balance(account, TARGET_CC, je), 1200)
		self.assertEqual(balance(account, SOURCE_CC, je), -1200)
		movement.cancel()
		self.assertEqual(frappe.db.get_value("Journal Entry", je, "docstatus"), 2)
		self.assertEqual(self.asset_cc(), SOURCE_CC)

	def test_no_balance_entry_when_disabled(self):
		frappe.db.set_single_value("GDL Setting", "move_asset_balances_on_transfer", 0)
		movement = self.movement()
		self.assertFalse(
			frappe.db.get_value("Asset Movement Item", {"parent": movement.name}, "custom_cost_center_journal_entry")
		)

	def test_unposted_depreciation_is_posted_in_the_old_cost_center(self):
		from frappe.utils import add_months, getdate

		start = add_months(getdate(nowdate()).replace(day=1), -3)
		asset = frappe.get_doc(
			{
				"doctype": "Asset",
				"item_code": self.item,
				"asset_name": "CCTEST Depreciating Asset",
				"asset_type": "Existing Asset",
				"asset_category": "Data Processing Equipment",
				"company": COMPANY,
				"location": self.location,
				"net_purchase_amount": 1200,
				"purchase_date": start,
				"available_for_use_date": start,
				"cost_center": SOURCE_CC,
				"calculate_depreciation": 1,
				"finance_books": [
					{
						"depreciation_method": "Straight Line",
						"frequency_of_depreciation": 1,
						"total_number_of_depreciations": 12,
						"depreciation_start_date": add_months(start, 1),
					}
				],
			}
		).insert()
		asset.submit()
		self.asset = asset

		def posted():
			return frappe.db.count(
				"Depreciation Schedule", {"parent": ["in", frappe.get_all("Asset Depreciation Schedule", {"asset": asset.name}, pluck="name")], "journal_entry": ["is", "set"]}
			)

		self.assertEqual(posted(), 0)
		self.movement()
		self.assertGreaterEqual(posted(), 2)
		entry = frappe.db.get_value(
			"Depreciation Schedule",
			{"parent": ["in", frappe.get_all("Asset Depreciation Schedule", {"asset": asset.name}, pluck="name")], "journal_entry": ["is", "set"]},
			"journal_entry",
		)
		self.assertEqual(frappe.db.get_value("Journal Entry Account", {"parent": entry, "debit": [">", 0]}, "cost_center"), SOURCE_CC)
		self.assertEqual(self.asset_cc(), TARGET_CC)

	def test_cannot_cancel_while_a_later_transfer_exists(self):
		first = self.movement()
		self.movement(target=SOURCE_CC, back=True)
		with self.assertRaises(frappe.ValidationError):
			first.cancel()


class TestStockAccess(StockBase):
	"""A transfer is restricted at its source only; the receiving warehouse's users can see it, not change it."""

	def make_user(self, email, warehouse, cost_center):
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": email.split("@")[0],
					"send_welcome_email": 0,
					"roles": [{"role": "Stock User"}, {"role": "Stock Manager"}],
				}
			).insert(ignore_permissions=True)
		for allow, value in (("Warehouse", warehouse), ("Cost Center", cost_center)):
			frappe.get_doc(
				{"doctype": "User Permission", "user": email, "allow": allow, "for_value": value}
			).insert(ignore_permissions=True)
		frappe.cache.hdel("user_permissions", email)
		return email

	def setUp(self):
		super().setUp()
		self.gedu = self.make_user("cctest.gedu@example.com", SOURCE_WH, SOURCE_CC)
		self.dagapela = self.make_user("cctest.dagapela@example.com", TARGET_WH, TARGET_CC)

	def transfer_as(self, user, source, target, submit=False):
		frappe.set_user(user)
		try:
			return self.stock_entry(
				"Material Transfer", s_warehouse=source, t_warehouse=target, submit=submit, cost_center=None
			)
		finally:
			frappe.set_user("Administrator")

	def test_source_user_can_send_to_any_warehouse(self):
		doc = self.transfer_as(self.gedu, SOURCE_WH, TARGET_WH, submit=True)
		self.assertEqual(doc.docstatus, 1)

	def test_source_outside_the_users_permission_is_refused(self):
		with self.assertRaises(frappe.PermissionError):
			self.transfer_as(self.gedu, TARGET_WH, SOURCE_WH)

	def test_row_cost_center_stays_on_the_source(self):
		doc = self.transfer_as(self.gedu, SOURCE_WH, TARGET_WH)
		self.assertEqual(doc.items[0].cost_center, SOURCE_CC)

	def test_receiving_user_can_read_but_not_change(self):
		doc = self.transfer_as(self.gedu, SOURCE_WH, TARGET_WH)
		doc.reload()
		self.assertTrue(frappe.has_permission("Stock Entry", "read", doc, user=self.dagapela))
		self.assertFalse(frappe.has_permission("Stock Entry", "write", doc, user=self.dagapela))
		frappe.set_user(self.dagapela)
		try:
			self.assertIn(doc.name, frappe.get_list("Stock Entry", pluck="name"))
		finally:
			frappe.set_user("Administrator")

	def test_an_unrelated_warehouse_user_cannot_see_it(self):
		other = self.make_user("cctest.other@example.com", "Dochula - WH - GDL", "DOC - Dochula - GDL")
		doc = self.transfer_as(self.gedu, SOURCE_WH, TARGET_WH)
		self.assertFalse(frappe.has_permission("Stock Entry", "read", doc, user=other))
		frappe.set_user(other)
		try:
			self.assertNotIn(doc.name, frappe.get_list("Stock Entry", pluck="name"))
		finally:
			frappe.set_user("Administrator")

	def test_context_prefills_the_single_permission(self):
		frappe.set_user(self.gedu)
		try:
			from gdl_custom_app.utils.stock_access import get_user_stock_context

			ctx = get_user_stock_context()
		finally:
			frappe.set_user("Administrator")
		self.assertEqual((ctx["warehouse"], ctx["cost_center"]), (SOURCE_WH, SOURCE_CC))

	def test_row_cost_center_outside_the_users_permission_is_refused(self):
		frappe.set_user(self.gedu)
		try:
			with self.assertRaises(frappe.PermissionError):
				self.stock_entry(
					"Material Transfer",
					s_warehouse=SOURCE_WH,
					t_warehouse=TARGET_WH,
					submit=False,
					cost_center=TARGET_CC,
				)
		finally:
			frappe.set_user("Administrator")


class TestPartnerBucketAndBtcRoles(StockBase):
	def make_supplier(self, name, alias):
		return frappe.get_doc(
			{"doctype": "Supplier", "supplier_name": name, "supplier_group": "All Supplier Groups", "alias": alias}
		).insert(ignore_permissions=True).name

	def test_partner_must_be_a_btc_alias_supplier(self):
		ok = self.make_supplier("CCTEST Partner", "BTC")
		other = self.make_supplier("CCTEST Plain", "XYZ")
		doc = self.stock_entry("Material Receipt", submit=False, t_warehouse=SOURCE_WH, basic_rate=1, to_partner=ok)
		self.assertEqual(doc.items[0].to_partner, ok)
		with self.assertRaises(frappe.ValidationError):
			self.stock_entry("Material Receipt", submit=False, t_warehouse=SOURCE_WH, basic_rate=1, to_partner=other)

	def test_partner_query_lists_only_btc_alias_suppliers(self):
		ok = self.make_supplier("CCTEST Partner", "BTC")
		self.make_supplier("CCTEST Plain", "XYZ")
		from gdl_custom_app.btc.partners import partner_query

		names = [r[0] for r in partner_query("Supplier", "CCTEST", "name", 0, 20, {})]
		self.assertEqual(names, [ok])

	def test_reporting_bucket_is_an_accounting_dimension(self):
		for doctype in ("Purchase Order", "Sales Order", "Stock Entry Detail", "GL Entry"):
			self.assertTrue(frappe.get_meta(doctype).has_field("reporting_bucket"), doctype)
		for bucket in ("Cash Management", "Tactical Trade", "Yield Generation", "Internal Transfer", "Liquidation"):
			self.assertTrue(frappe.db.exists("Reporting Bucket", bucket), bucket)

	def test_btc_documents_are_hidden_from_users_without_a_btc_role(self):
		from unittest import mock

		plain = "cctest.plain@example.com"
		btc = "cctest.btc@example.com"
		for email, roles in ((plain, ["Stock User", "Stock Manager"]), (btc, ["Stock User", "Stock Manager", "BTC User"])):
			if not frappe.db.exists("User", email):
				frappe.get_doc(
					{
						"doctype": "User",
						"email": email,
						"first_name": email.split("@")[0],
						"send_welcome_email": 0,
						"roles": [{"role": r} for r in roles],
					}
				).insert(ignore_permissions=True)
		doc = self.stock_entry("Material Receipt", submit=False, t_warehouse=SOURCE_WH, basic_rate=1)

		with mock.patch("gdl_custom_app.utils.btc_access.btc_item", return_value=self.item):
			self.assertFalse(frappe.has_permission("Stock Entry", "read", doc, user=plain))
			self.assertTrue(frappe.has_permission("Stock Entry", "read", doc, user=btc))
			frappe.set_user(plain)
			try:
				self.assertNotIn(doc.name, frappe.get_list("Stock Entry", pluck="name"))
			finally:
				frappe.set_user("Administrator")
			frappe.set_user(btc)
			try:
				self.assertIn(doc.name, frappe.get_list("Stock Entry", pluck="name"))
			finally:
				frappe.set_user("Administrator")

	def test_btc_rows_are_dropped_from_reports_for_plain_users(self):
		from unittest import mock

		from gdl_custom_app.utils.btc_access import hide_btc_rows

		result = {"result": [{"item_code": "BTC"}, {"item_code": "OTHER"}]}
		with mock.patch("gdl_custom_app.utils.btc_access.btc_item", return_value="BTC"), mock.patch(
			"gdl_custom_app.utils.btc_access.is_btc_user", return_value=False
		):
			hide_btc_rows(result)
		self.assertEqual(result["result"], [{"item_code": "OTHER"}])


class TestBtcEntryTypes(StockBase):
	"""BTC moves only through BTC entry types; each receipt type posts to its own revenue account."""

	def setUp(self):
		super().setUp()
		from unittest import mock

		# treat the test item as the BTC item for the entry-type rules only
		for target, value in (
			("gdl_custom_app.btc.entry_types.get_settings", lambda: frappe._dict(enable_btc_rules=1)),
			("gdl_custom_app.btc.entry_types.is_btc_row", lambda settings, row: row.item_code == self.item),
		):
			patcher = mock.patch(target, value)
			patcher.start()
			self.addCleanup(patcher.stop)

	def entry(self, entry_type, purpose, **row):
		return frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": entry_type,
				"purpose": purpose,
				"company": COMPANY,
				"items": [{"item_code": self.item, "qty": 1, **row}],
			}
		)

	def test_btc_transfer_needs_the_btc_entry_type(self):
		from gdl_custom_app.btc.entry_types import validate_entry_type

		plain = self.entry("Material Transfer", "Material Transfer", s_warehouse=SOURCE_WH, t_warehouse=TARGET_WH)
		with self.assertRaises(frappe.ValidationError):
			validate_entry_type(plain)
		ok = self.entry("BTC Transfer", "Material Transfer", s_warehouse=SOURCE_WH, t_warehouse=TARGET_WH)
		validate_entry_type(ok)

	def test_btc_entry_type_holds_btc_rows_only(self):
		from gdl_custom_app.btc.entry_types import validate_entry_type

		doc = self.entry("BTC Mining", "Material Receipt", t_warehouse=SOURCE_WH)
		doc.append("items", {"item_code": "CCTEST-OTHER", "qty": 1, "t_warehouse": SOURCE_WH})
		with self.assertRaises(frappe.ValidationError):
			validate_entry_type(doc)

	def test_revenue_account_comes_from_the_entry_type_first(self):
		from gdl_custom_app.btc.receipts import get_revenue_account

		accounts = frappe.get_all("Account", filters={"root_type": "Income", "is_group": 0, "company": COMPANY}, pluck="name")
		frappe.db.set_value("Stock Entry Type", "BTC Premium Received", "custom_revenue_account", accounts[0])
		frappe.clear_cache(doctype="Stock Entry Type")
		self.assertEqual(get_revenue_account("BTC Premium Received"), accounts[0])

	def test_the_stock_entry_shows_the_revenue_account_of_its_type(self):
		self.assertTrue(frappe.get_meta("Stock Entry").has_field("custom_revenue_account"))
		self.assertTrue(frappe.get_meta("Stock Entry Type").has_field("custom_revenue_account"))

	def test_sales_invoice_rate_has_four_decimals_and_quantity_eight(self):
		meta = frappe.get_meta("Sales Invoice Item")
		self.assertEqual(str(meta.get_field("rate").precision), "4")
		self.assertEqual(str(meta.get_field("qty").precision), "8")
