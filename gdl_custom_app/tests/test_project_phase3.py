"""GDL Project phase 3: capitalization of the BOQ's CWIP cost into fixed assets (Civil BOQ -> one asset, Electrical
BOQ -> one asset per item), technical verification, ERPNext Asset Capitalization / Asset postings, cancellation, the
closing warning and the Project Asset Register.

All data is created inside the test and rolled back, so the site is left untouched."""

import frappe
from frappe.utils import flt
from frappe.utils.messages import get_message_log

from gdl_custom_app.gdl_project import procurement
from gdl_custom_app.gdl_project.report.project_asset_register import project_asset_register
from gdl_custom_app.tests.test_project_phase1 import GROUP, ProjectBase, act, make_item

LOCATION = "Head Office"
BUILDING = "Building-Permanent"  # no CWIP accounting: capitalization debits the fixed asset account
EQUIPMENT = "Data Processing Equipment"  # CWIP accounting: the asset moves CWIP -> fixed asset on submit


class CapitalizationBase(ProjectBase):
	def setUp(self):
		super().setUp()
		self.building = make_item("PRJTEST-BUILDING", "Nos", GROUP, is_fixed_asset=1, asset_category=BUILDING)
		self.equipment = make_item("PRJTEST-EQUIPMENT", "Nos", GROUP, is_fixed_asset=1, asset_category=EQUIPMENT)

	def executed_project(self):
		return act(self.approved_project(custom_site_location=LOCATION), "Start Execution")

	def approved_boq_of(self, project, segregation="Civil"):
		return act(
			self.make_boq(project, segregation=segregation), "Submit for Budget Validation", "Validate Budget", "Approve"
		)

	def bill(self, boq_name, item_code=None, qty=None):
		pi = procurement.make_purchase_invoice(boq_name)
		pi.supplier = self.supplier
		if item_code:
			pi.items = [d for d in pi.items if d.item_code == item_code]
		if qty is not None:
			pi.items[0].qty = qty
		pi.insert()
		pi.submit()
		return pi

	def new_capitalization(self, project, boq, asset_item):
		doc = frappe.get_doc(
			{"doctype": "Project Capitalization", "project": project, "project_boq": boq, "submit_assets": 1}
		)
		doc.get_costs()
		for row in doc.assets:
			row.item_code = asset_item or row.item_code
		return doc

	def capitalize(self, doc):
		doc.insert()
		doc = act(doc, "Submit for Verification")
		doc.verification_remarks = "Commissioned and inspected on site"
		doc.save()
		return act(doc, "Verify", "Capitalize")

	def gl_balance(self, voucher_no, account):
		return flt(
			frappe.db.sql(
				"""select sum(debit - credit) from `tabGL Entry`
				where voucher_no = %s and account = %s and is_cancelled = 0""",
				(voucher_no, account),
			)[0][0]
		)


class TestCapitalization(CapitalizationBase):
	def test_civil_boq_becomes_one_asset(self):
		project = self.executed_project().name
		boq = self.approved_boq_of(project)  # 100 x 1 + 200 x 3
		self.bill(boq.name)

		doc = self.new_capitalization(project, boq.name, self.building)
		self.assertEqual((len(doc.assets), len(doc.costs), doc.total_cost), (1, 2, 700))
		self.assertEqual((doc.assets[0].location, doc.assets[0].cost), (LOCATION, 700))
		doc.insert()
		doc = act(doc, "Submit for Verification")
		with self.assertRaises(frappe.ValidationError):  # verification needs its remarks
			act(doc, "Verify")
		doc.reload()
		doc.verification_remarks = "Building handed over, snag list closed"
		doc.save()
		doc = act(doc, "Verify")
		self.assertEqual(doc.verified_by, "Administrator")
		doc = act(doc, "Capitalize")
		self.assertEqual(doc.docstatus, 1)

		row = doc.assets[0]
		asset = frappe.get_doc("Asset", row.asset)
		self.assertEqual(
			(asset.docstatus, asset.asset_type, asset.total_asset_cost, asset.custom_project, asset.custom_project_boq),
			(1, "Composite Asset", 700, project, boq.name),
		)
		self.assertTrue(asset.finance_books)  # depreciation from the asset category
		fixed_asset_account = frappe.db.get_value(
			"Asset Category Account", {"parent": BUILDING, "company_name": asset.company}, "fixed_asset_account"
		)
		self.assertEqual(self.gl_balance(row.asset_capitalization, self.cwip), -700)  # CWIP credited
		self.assertEqual(self.gl_balance(row.asset_capitalization, fixed_asset_account), 700)
		self.assertEqual(frappe.db.get_value("Project BOQ", boq.name, "capitalized_amount"), 700)

		# nothing is left to capitalize
		again = frappe.get_doc({"doctype": "Project Capitalization", "project": project, "project_boq": boq.name})
		again.get_costs()
		self.assertFalse(again.costs)

		rows = project_asset_register.execute({"project": project})[1]
		self.assertEqual([(r["asset"], r["asset_value"], r["location"]) for r in rows], [(asset.name, 700, LOCATION)])
		self.assertEqual(rows[0]["value_after_depreciation"], 700)  # nothing depreciated yet

		doc.reload()
		doc.cancel()
		self.assertEqual(frappe.db.get_value("Asset", row.asset, "docstatus"), 2)
		self.assertEqual(frappe.db.get_value("Asset Capitalization", row.asset_capitalization, "docstatus"), 2)
		self.assertEqual(self.gl_balance(row.asset_capitalization, self.cwip), 0)
		self.assertEqual(frappe.db.get_value("Project BOQ", boq.name, "capitalized_amount"), 0)

	def test_electrical_boq_one_asset_per_item(self):
		frappe.db.set_value("BOQ Segregation", "Electrical", "default_asset_item", self.equipment)
		project = self.executed_project().name
		boq = self.approved_boq_of(project, "Electrical")
		self.bill(boq.name, self.bush, qty=40)  # 40 x 1

		doc = self.new_capitalization(project, boq.name, None)
		self.assertEqual([(a.boq_item, a.item_code, a.cost) for a in doc.assets], [(self.bush, self.equipment, 40)])
		doc.costs[0].amount = 50
		with self.assertRaises(frappe.ValidationError):  # more than the CWIP cost billed
			doc.insert()
		doc.costs[0].amount = 40
		doc = self.capitalize(doc)
		asset = frappe.get_doc("Asset", doc.assets[0].asset)
		self.assertEqual((asset.docstatus, asset.total_asset_cost), (1, 40))
		# CWIP-accounted category: the asset itself moves the cost from the category's CWIP to fixed assets
		self.assertTrue(frappe.db.exists("GL Entry", {"voucher_type": "Asset", "voucher_no": asset.name, "is_cancelled": 0}))

		self.bill(boq.name, self.excav)  # 200 x 3
		second = self.new_capitalization(project, boq.name, None)
		self.assertEqual([(a.boq_item, a.cost) for a in second.assets], [(self.excav, 600)])  # bush already done
		second = self.capitalize(second)
		self.assertEqual(frappe.db.get_value("Project BOQ", boq.name, "capitalized_amount"), 640)

	def test_project_must_be_executed(self):
		project = self.approved_project(custom_site_location=LOCATION)
		boq = self.approved_boq_of(project.name)
		self.bill(boq.name)
		doc = self.new_capitalization(project.name, boq.name, self.building)
		with self.assertRaises(frappe.ValidationError):
			doc.insert()

	def test_whole_boq_keeps_one_asset_row(self):
		project = self.executed_project().name
		boq = self.approved_boq_of(project)
		self.bill(boq.name)
		doc = self.new_capitalization(project, boq.name, self.building)
		doc.append("assets", dict(doc.assets[0].as_dict(), name=None, idx=None, asset_name="Second"))
		with self.assertRaises(frappe.ValidationError):
			doc.insert()

	def test_closing_warns_about_uncapitalized_cwip(self):
		project = self.executed_project()
		boq = self.approved_boq_of(project.name)
		self.bill(boq.name)
		project = act(frappe.get_doc("Project", project.name), "Mark Completed")
		project.custom_closure_remarks = "Handed over"
		project.save()
		frappe.clear_messages()
		project = act(project, "Close")
		self.assertEqual(project.custom_project_stage, "Closed")
		self.assertIn("Uncapitalized CWIP", [m.get("title") for m in get_message_log()])
