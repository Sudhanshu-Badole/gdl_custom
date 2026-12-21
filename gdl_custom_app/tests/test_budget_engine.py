"""GDL Budget Management: allocation rules, PO commitment control, partial receipts, invoice reconciliation,
revisions and transfers (spec UAT-01 .. UAT-15). Engine level: purchase documents are stood in for by light
documents so the tests do not depend on a site's item / supplier / warehouse data. Everything is rolled back."""

from unittest import mock

import frappe
from frappe.model.document import Document
from frappe.model.workflow import apply_workflow
from frappe.tests import IntegrationTestCase
from frappe.utils import nowdate

from gdl_custom_app.gdl_budget import engine, integration
from gdl_custom_app.gdl_budget.setup import execute as budget_setup

COMPANY = "GreenDigital Limited"
GROUP = "BUDTEST Item Group"


CREATED_COST_CENTERS = []


class FakeDoc:
	"""Stand-in for a purchase document (frappe._dict cannot hold an `items` attribute)."""

	def __init__(self, **kwargs):
		self.__dict__.update(kwargs)

	def get(self, key, default=None):
		return getattr(self, key, default)


def make_cost_center(name, is_group=0, parent=None):
	# Cost Center creation rebuilds the nested set and commits, so these are removed explicitly in tearDown
	name = f"{name} {frappe.generate_hash(length=5)}"
	root = frappe.get_all("Cost Center", filters={"company": COMPANY, "is_group": 1}, order_by="lft", limit=1, pluck="name")[0]
	doc = frappe.get_doc(
		{
			"doctype": "Cost Center",
			"cost_center_name": name,
			"company": COMPANY,
			"is_group": is_group,
			"parent_cost_center": parent or root,
		}
	).insert(ignore_permissions=True)
	CREATED_COST_CENTERS.append(doc.name)
	return doc.name


def make_account(name, account_type="Fixed Asset"):
	# any group that already holds fixed-asset ledgers on this site
	parent = frappe.db.get_value("Account", {"company": COMPANY, "account_type": "Fixed Asset", "is_group": 0}, "parent_account")
	return (
		frappe.get_doc(
			{
				"doctype": "Account",
				"account_name": name,
				"company": COMPANY,
				"parent_account": parent,
				"account_type": account_type,
				"is_group": 0,
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


def approve(doc):
	for action in ("Submit for Review", "Recommend", "Approve"):
		doc = apply_workflow(doc, action)
	return doc


class BudgetBase(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		budget_setup()
		self.settings = frappe.get_doc("Budget Control Settings")
		self.settings.update(
			{
				"budget_control": 1,
				"material_request_validation": "Warning",
				"purchase_order_validation": "Stop",
				"purchase_receipt_validation": "Warning",
				"budget_exceeded": "Stop",
				"negative_budget": "Not Allowed",
				"annual_budget_control": 1,
				"monthly_budget_control": 0,
				"group_cost_center_budget": 0,
				"enable_one_time_limit": 0,
			}
		)
		self.settings.save()

		self.fy = engine.fiscal_year_for(nowdate(), COMPANY)
		self.cc = make_cost_center("BUDTEST Gedu")
		self.cc2 = make_cost_center("BUDTEST Head Office")
		self.gl = make_account("BUDTEST Machinery")
		frappe.get_doc({"doctype": "Item Group", "item_group_name": GROUP, "parent_item_group": "All Item Groups"}).insert(
			ignore_permissions=True
		)
		frappe.get_doc(
			{
				"doctype": "Budget GL Mapping",
				"company": COMPANY,
				"budget_category": "CAPEX",
				"gl_account": self.gl,
				"item_groups": [{"item_group": GROUP}],
			}
		).insert(ignore_permissions=True)

	def tearDown(self):
		frappe.db.rollback()
		while CREATED_COST_CENTERS:
			frappe.delete_doc("Cost Center", CREATED_COST_CENTERS.pop(), force=1, ignore_permissions=True)
		frappe.db.commit()

	def allocation(self, amount=1_000_000, cost_center=None, submit=True):
		doc = frappe.get_doc(
			{
				"doctype": "Budget Allocation",
				"company": COMPANY,
				"fiscal_year": self.fy,
				"budget_category": "CAPEX",
				"items": [
					{"cost_center": cost_center or self.cc, "gl_account": self.gl, "budget_amount": amount}
				],
			}
		).insert()
		return approve(doc) if submit else doc

	def po(self, name, amount, qty=10, cost_center=None, received=0, billed=0, status="To Receive", docstatus=1):
		return FakeDoc(
			doctype="Purchase Order",
			name=name,
			company=COMPANY,
			docstatus=docstatus,
			status=status,
			transaction_date=nowdate(),
			items=[
				frappe._dict(
					name=f"{name}-1",
					item_code=None,
					item_group=GROUP,
					expense_account=None,
					cost_center=cost_center or self.cc,
					qty=qty,
					amount=amount,
					base_net_amount=amount,
					received_qty=received,
					billed_amt=billed,
				)
			],
		)

	def sync(self, po):
		with mock.patch.object(Document, "_validate_links"):
			engine.sync_purchase_order(po)

	def position(self, cost_center=None):
		return engine.get_position(COMPANY, self.fy, cost_center or self.cc, self.gl, nowdate())


class TestBudgetAllocation(BudgetBase):
	def test_uat01_create_and_equal_monthly_distribution(self):  # UAT-01 / 03 / 04
		doc = self.allocation(1_200_000)
		self.assertEqual(doc.docstatus, 1)
		self.assertEqual(len(doc.monthly_distribution), 12)
		self.assertAlmostEqual(sum(r.amount for r in doc.monthly_distribution), 1_200_000)

	def test_monthly_percentages_must_total_100(self):
		doc = self.allocation(1_000_000, submit=False)
		doc.items[0].distribution_method = "Percentage"
		doc.save()
		for row in doc.monthly_distribution:
			row.percentage = 10  # 120 %
		with self.assertRaises(frappe.ValidationError):
			doc.save()

	def test_group_cost_center_rejected(self):
		group = make_cost_center("BUDTEST Group", is_group=1)
		with self.assertRaises(frappe.ValidationError):
			self.allocation(cost_center=group, submit=False)

	def test_gl_must_be_mapped_to_category(self):
		other = make_account("BUDTEST Unmapped")
		doc = frappe.get_doc(
			{
				"doctype": "Budget Allocation",
				"company": COMPANY,
				"fiscal_year": self.fy,
				"budget_category": "CAPEX",
				"items": [{"cost_center": self.cc, "gl_account": other, "budget_amount": 1}],
			}
		)
		with self.assertRaises(frappe.ValidationError):
			doc.insert()

	def test_duplicate_budget_rejected(self):
		self.allocation()
		with self.assertRaises(frappe.ValidationError):
			self.allocation(submit=False)

	def test_gl_mapping_requires_asset_account_type(self):
		bad = make_account("BUDTEST Not Fixed", account_type="")
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{"doctype": "Budget GL Mapping", "company": COMPANY, "budget_category": "CAPEX", "gl_account": bad}
			).insert()


class TestPurchaseOrderControl(BudgetBase):
	def test_uat07_within_budget_permitted_and_committed(self):
		self.allocation()
		po = self.po("BUDTEST-PO-1", 400_000)
		integration.check_purchase_order(po)
		self.sync(po)
		pos = self.position()
		self.assertEqual((pos.commitment, pos.actual, pos.available), (400_000, 0, 600_000))

	def test_uat08_beyond_budget_blocked_with_spec_message(self):  # spec 7.2 example
		self.allocation(1_000_000)
		self.sync(self.po("BUDTEST-PO-1", 300_000))
		# 200,000 actual
		pr = FakeDoc(
			doctype="Purchase Receipt",
			name="BUDTEST-PR-0",
			company=COMPANY,
			docstatus=1,
			posting_date=nowdate(),
			items=[
				frappe._dict(
					name="r1", item_code=None, item_group=GROUP, expense_account=None, cost_center=self.cc,
					valuation_rate=20_000, stock_qty=10, base_net_amount=200_000, purchase_order=None,
				)
			],
		)
		with mock.patch.object(Document, "_validate_links"):
			engine.sync_purchase_receipt(pr)
		self.assertEqual(self.position().available, 500_000)

		with self.assertRaises(frappe.ValidationError) as ctx:
			integration.check_purchase_order(self.po("BUDTEST-PO-2", 600_000))
		message = str(ctx.exception)
		self.assertIn("Budget Exceeded", message)
		self.assertIn("500,000.00", message)
		self.assertIn("600,000.00", message)

	def test_warning_mode_does_not_block(self):
		self.allocation(100)
		self.settings.purchase_order_validation = "Warning"
		self.settings.save()
		integration.check_purchase_order(self.po("BUDTEST-PO-1", 5_000))  # no exception

	def test_no_budget_is_treated_as_zero(self):
		with self.assertRaises(frappe.ValidationError):
			integration.check_purchase_order(self.po("BUDTEST-PO-1", 1))

	def test_uat12_cancel_reverses_commitment(self):
		self.allocation()
		po = self.po("BUDTEST-PO-1", 400_000)
		self.sync(po)
		po.docstatus = 2
		self.sync(po)
		self.assertEqual(self.position().commitment, 0)

	def test_one_time_purchase_limit(self):
		self.allocation()
		self.settings.enable_one_time_limit = 1
		self.settings.one_time_purchase_limit = 50_000
		self.settings.save()
		with mock.patch.object(engine, "is_po_farm_user", return_value=True):
			with self.assertRaises(frappe.ValidationError):
				integration.check_purchase_order(self.po("BUDTEST-PO-1", 60_000))
			engine.check_one_time_limit(self.po("BUDTEST-PO-2", 50_000))  # the limit itself is allowed
		# a purchaser without the PO FARM role is not limited, whatever the amount
		with mock.patch.object(engine, "is_po_farm_user", return_value=False):
			engine.check_one_time_limit(self.po("BUDTEST-PO-3", 60_000))

	def test_limit_is_checked_when_the_order_is_saved(self):
		hooks = frappe.get_hooks("doc_events")["Purchase Order"]["validate"]
		self.assertIn("gdl_custom_app.gdl_budget.integration.validate_purchase_order_limit", hooks)
		self.settings.enable_one_time_limit = 1
		self.settings.one_time_purchase_limit = 50_000
		self.settings.save()
		with mock.patch.object(engine, "is_po_farm_user", return_value=True):
			with self.assertRaises(frappe.ValidationError):
				integration.validate_purchase_order_limit(self.po("BUDTEST-PO-4", 100_000))

	def test_po_farm_role_decides_who_is_limited(self):
		po = frappe.new_doc("Purchase Order")
		with mock.patch.object(frappe, "get_roles", return_value=["PO FARM"]):
			frappe.set_user("Guest")
			try:
				self.assertTrue(engine.is_po_farm_user(po))
			finally:
				frappe.set_user("Administrator")
		with mock.patch.object(frappe, "get_roles", return_value=["Purchase User"]):
			self.assertFalse(engine.is_po_farm_user(po))
		self.assertFalse(engine.is_po_farm_user(po))  # Administrator holds every role but is never limited

	def test_monthly_control_uses_cumulative_budget(self):
		self.allocation(1_200_000)  # 100,000 a month; the current month's cumulative budget is at most 1.2m
		self.settings.monthly_budget_control = 1
		self.settings.annual_budget_control = 0
		self.settings.save()
		pos = self.position()
		self.assertIsNotNone(pos.month_available)
		self.assertLessEqual(pos.month_available, 1_200_000)


class TestReceiptsAndInvoices(BudgetBase):
	def pr(self, name, amount, qty, po_name=None):
		return FakeDoc(
			doctype="Purchase Receipt",
			name=name,
			company=COMPANY,
			docstatus=1,
			posting_date=nowdate(),
			items=[
				frappe._dict(
					name=f"{name}-1", item_code=None, item_group=GROUP, expense_account=None, cost_center=self.cc,
					valuation_rate=amount / qty, stock_qty=qty, base_net_amount=amount, purchase_order=po_name,
				)
			],
		)

	def test_uat09_partial_then_full_receipt_no_double_count(self):  # spec section 6.2
		self.allocation(1_000_000)
		self.sync(self.po("BUDTEST-PO-1", 400_000, qty=40))

		po_partial = self.po("BUDTEST-PO-1", 400_000, qty=40, received=25)
		original = frappe.get_doc

		def fake_get_doc(*args, **kwargs):
			# the receipt re-reads the (not really saved) Purchase Order; hand back the partially received one
			if args and args[0] == "Purchase Order":
				return po_partial
			return original(*args, **kwargs)

		with mock.patch.object(Document, "_validate_links"), mock.patch.object(frappe, "get_doc", side_effect=fake_get_doc):
			engine.sync_purchase_receipt(self.pr("BUDTEST-PR-1", 250_000, 25, "BUDTEST-PO-1"))
		pos = self.position()
		self.assertEqual((pos.actual, pos.commitment, pos.available), (250_000, 150_000, 600_000))

		po_full = self.po("BUDTEST-PO-1", 400_000, qty=40, received=40, status="Completed")
		with mock.patch.object(Document, "_validate_links"):
			self.sync(po_full)
			engine.sync_purchase_receipt(self.pr("BUDTEST-PR-2", 150_000, 15), cancel=False)
		pos = self.position()
		self.assertEqual((pos.actual, pos.commitment), (400_000, 0))
		self.assertEqual(pos.available, 600_000)

	def test_uat13_cancel_receipt_recalculates(self):
		self.allocation(1_000_000)
		pr = self.pr("BUDTEST-PR-1", 250_000, 25)
		with mock.patch.object(Document, "_validate_links"):
			engine.sync_purchase_receipt(pr)
		self.assertEqual(self.position().actual, 250_000)
		pr.docstatus = 2
		engine.sync_purchase_receipt(pr, cancel=True)
		self.assertEqual(self.position().actual, 0)

	def invoice(self, name, amount, pr_detail=None, update_stock=0):
		return FakeDoc(
			doctype="Purchase Invoice",
			name=name,
			company=COMPANY,
			docstatus=1,
			posting_date=nowdate(),
			update_stock=update_stock,
			is_return=0,
			items=[
				frappe._dict(
					name=f"{name}-1", item_code=None, item_group=GROUP, expense_account=None, cost_center=self.cc,
					base_net_amount=amount, valuation_rate=0, stock_qty=0, pr_detail=pr_detail, po_detail=None,
					purchase_order=None,
				)
			],
		)

	def test_uat10_invoice_after_receipt_adds_no_actual(self):
		self.allocation(1_000_000)
		with mock.patch.object(Document, "_validate_links"):
			engine.sync_purchase_receipt(self.pr("BUDTEST-PR-1", 250_000, 25))
			engine.sync_purchase_invoice(self.invoice("BUDTEST-PI-1", 250_000, pr_detail="BUDTEST-PR-1-1"))
		self.assertEqual(self.position().actual, 250_000)

	def test_uat11_invoice_without_receipt_recognises_actual(self):
		self.allocation(1_000_000)
		with mock.patch.object(Document, "_validate_links"):
			engine.sync_purchase_invoice(self.invoice("BUDTEST-PI-1", 100_000))
		self.assertEqual(self.position().actual, 100_000)

	def test_cwip_asset_charged_to_final_asset_gl(self):
		"""A fixed-asset row resolves to the Asset Category's final asset account, not the CWIP account."""
		self.allocation()
		with mock.patch(
			"erpnext.assets.doctype.asset_category.asset_category.get_asset_category_account", return_value=self.gl
		), mock.patch.object(
			frappe, "get_cached_value", return_value=frappe._dict(is_fixed_asset=1, asset_category="X", item_group=None)
		):
			resolved = engine.resolve_gl(frappe._dict(item_code="ANY", expense_account="CWIP Account"), COMPANY)
		self.assertEqual(resolved, (self.gl, "CAPEX"))


class TestRevisionAndTransfer(BudgetBase):
	def test_uat14_approved_revision_lifts_available(self):
		alloc = self.allocation(1_000_000)
		rev = frappe.get_doc(
			{
				"doctype": "Budget Revision",
				"original_budget": alloc.name,
				"cost_center": self.cc,
				"gl_account": self.gl,
				"additional_budget": 300_000,
				"justification": "Scope increase",
			}
		).insert()
		self.assertEqual(self.position().available, 1_000_000)  # not approved yet
		for action in ("Submit for Approval", "Approve"):
			rev = apply_workflow(rev, action)
		self.assertEqual(rev.revised_budget, 1_300_000)
		self.assertEqual(self.position().available, 1_300_000)
		rev.cancel()
		self.assertEqual(self.position().available, 1_000_000)

	def test_uat15_transfer_between_cost_centers(self):
		self.allocation(1_000_000, cost_center=self.cc)
		alloc2 = frappe.get_doc(
			{
				"doctype": "Budget Allocation",
				"company": COMPANY,
				"fiscal_year": self.fy,
				"budget_category": "CAPEX",
				"items": [{"cost_center": self.cc2, "gl_account": self.gl, "budget_amount": 500_000}],
			}
		).insert()
		approve(alloc2)
		transfer = frappe.get_doc(
			{
				"doctype": "Budget Transfer",
				"company": COMPANY,
				"fiscal_year": self.fy,
				"budget_category": "CAPEX",
				"gl_account": self.gl,
				"source_cost_center": self.cc2,
				"destination_cost_center": self.cc,
				"amount": 200_000,
				"reason": "Reallocation",
			}
		).insert()
		for action in ("Submit for Approval", "Approve"):
			transfer = apply_workflow(transfer, action)
		self.assertEqual(self.position(self.cc2).available, 300_000)
		self.assertEqual(self.position(self.cc).available, 1_200_000)

	def test_transfer_cannot_exceed_source_available(self):
		self.allocation(100, cost_center=self.cc)
		alloc2 = frappe.get_doc(
			{
				"doctype": "Budget Allocation",
				"company": COMPANY,
				"fiscal_year": self.fy,
				"budget_category": "CAPEX",
				"items": [{"cost_center": self.cc2, "gl_account": self.gl, "budget_amount": 100}],
			}
		).insert()
		approve(alloc2)
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{
					"doctype": "Budget Transfer",
					"company": COMPANY,
					"fiscal_year": self.fy,
					"budget_category": "CAPEX",
					"gl_account": self.gl,
					"source_cost_center": self.cc2,
					"destination_cost_center": self.cc,
					"amount": 500,
					"reason": "Too much",
				}
			).insert()


class TestMaterialRequestWarning(BudgetBase):
	def test_uat06_material_request_beyond_budget_warns_not_blocks(self):
		self.allocation(100)
		mr = FakeDoc(
			doctype="Material Request",
			name=None,
			company=COMPANY,
			material_request_type="Purchase",
			transaction_date=nowdate(),
			items=[
				frappe._dict(item_code=None, item_group=GROUP, expense_account=None, cost_center=self.cc, amount=250, qty=1, rate=250)
			],
		)
		with mock.patch("frappe.msgprint") as msgprint:
			integration.validate_material_request(mr)  # Warning mode: no exception
		self.assertTrue(msgprint.called)
