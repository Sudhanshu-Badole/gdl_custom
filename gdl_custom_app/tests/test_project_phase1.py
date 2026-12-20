"""GDL Project phase 1: Project ID, lifecycle stages, schedule revisions, BOQ approval, BOQ -> PO / PI with quantity
limits and progress, Excel upload parsing and BOQ templates.

All data is created inside the test and rolled back, so the site is left untouched."""

import re
from unittest import mock

import frappe
from frappe.model.workflow import apply_workflow, get_transitions
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate, nowdate

from gdl_custom_app.gdl_project import boq, procurement
from gdl_custom_app.gdl_project.project import get_boq_summary
from gdl_custom_app.gdl_project.setup import execute as project_setup

COMPANY = "GreenDigital Limited"
GDL_TYPE = "DHI Projects"  # code 01
GROUP = "PRJTEST Earth Works"
STEEL = "PRJTEST Structural Steel"


def make_item(code, uom, group, **extra):
	if not frappe.db.exists("Item", code):
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_name": code,
				"item_group": group,
				"stock_uom": uom,
				"is_stock_item": 0,
				"include_item_in_manufacturing": 0,
				**extra,
			}
		).insert(ignore_permissions=True)
	return code


def make_item_group(name):
	if not frappe.db.exists("Item Group", name):
		frappe.get_doc({"doctype": "Item Group", "item_group_name": name, "parent_item_group": "All Item Groups"}).insert(
			ignore_permissions=True
		)
	return name


def make_supplier():
	name = frappe.db.get_value("Supplier", {"supplier_name": "PRJTEST Supplier"})
	if name:
		return name
	group = frappe.db.get_value("Supplier Group", {"is_group": 0}) or "All Supplier Groups"
	return (
		frappe.get_doc({"doctype": "Supplier", "supplier_name": "PRJTEST Supplier", "supplier_group": group})
		.insert(ignore_permissions=True)
		.name
	)


def act(doc, *actions):
	for action in actions:
		doc = apply_workflow(doc, action)
	return doc


class ProjectBase(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		project_setup()  # idempotent; commits only its own setup

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.set_single_value("Budget Control Settings", "budget_control", 0)
		# phase 1 covers the BOQ flow itself; the check against the Project Budget is tested in phase 2
		frappe.db.set_single_value("GDL Project Settings", "boq_budget_check", 0)
		self.cwip = frappe.db.get_value(
			"Account", {"company": COMPANY, "account_type": "Capital Work in Progress", "is_group": 0}, "name"
		)
		# the item group restriction of a segregation is tested on its own; these tests use their own item groups
		frappe.db.delete("BOQ Segregation Item Group")
		make_item_group(GROUP)
		make_item_group(STEEL)
		self.bush = make_item("PRJTEST-BUSH", "Square Meter", GROUP)
		self.excav = make_item("PRJTEST-EXCAV", "Cubic Meter", GROUP)
		self.supplier = make_supplier()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def make_project(self, project_type=GDL_TYPE, **extra):
		return frappe.get_doc(
			{
				"doctype": "Project",
				"project_name": f"PRJTEST {frappe.generate_hash(length=6)}",
				"project_type": project_type,
				"company": COMPANY,
				"priority": "High",
				"custom_project_manager": "Administrator",
				"expected_start_date": "2026-12-01",
				"expected_end_date": "2027-06-30",
				"custom_cwip_account": self.cwip,
				**extra,
			}
		).insert(ignore_permissions=True)

	def approved_project(self, **extra):
		return self.make_project(**extra)

	def make_boq(self, project, segregation="Civil", lines=None):
		lines = lines or [(self.bush, "Square Meter", 100, 1), (self.excav, "Cubic Meter", 200, 3)]
		return frappe.get_doc(
			{
				"doctype": "Project BOQ",
				"project": project,
				"segregation": segregation,
				"items": [{"item_code": i, "uom": u, "qty": q, "rate": r} for i, u, q, r in lines],
			}
		).insert(ignore_permissions=True)

	def approved_boq(self, project=None):
		project = project or self.approved_project().name
		return act(self.make_boq(project), "Submit for Budget Validation", "Validate Budget", "Approve")


class TestProjectMaster(ProjectBase):
	def test_project_id_per_type_and_year(self):
		yy = getdate(nowdate()).strftime("%y")
		first = self.make_project()
		second = self.make_project()
		self.assertRegex(first.name, rf"^GDL_01_{yy}_\d{{4}}$")
		self.assertEqual(int(second.name[-4:]), int(first.name[-4:]) + 1)
		self.assertTrue(first.custom_is_gdl_project)
		self.assertEqual(first.custom_project_stage, "Planning")

		dochula = self.make_project(project_type="Dochula")
		self.assertTrue(dochula.name.startswith(f"GDL_03_{yy}_"))

	def test_project_without_type_code_keeps_standard_naming(self):
		hr_like = frappe.get_doc(
			{"doctype": "Project", "project_name": "PRJTEST onboarding", "company": COMPANY, "status": "Completed"}
		).insert(ignore_permissions=True)
		self.assertFalse(re.match(r"^GDL_", hr_like.name))
		self.assertFalse(hr_like.custom_is_gdl_project)
		self.assertEqual(hr_like.status, "Completed")  # stage does not drive a non-GDL project
		self.assertEqual(get_transitions(hr_like), [])

	def test_type_code_rules(self):
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({"doctype": "Project Type", "project_type": "PRJTEST dup", "custom_type_code": "01"}).insert()
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({"doctype": "Project Type", "project_type": "PRJTEST bad", "custom_type_code": "1"}).insert()

	def test_type_of_gdl_project_is_locked(self):
		project = self.make_project()
		project.project_type = "Dochula"
		with self.assertRaises(frappe.ValidationError):
			project.save()

	def test_cwip_account_must_be_cwip(self):
		other = frappe.db.get_value("Account", {"company": COMPANY, "account_type": "Payable", "is_group": 0})
		with self.assertRaises(frappe.ValidationError):
			self.make_project(custom_cwip_account=other)


class TestProjectLifecycle(ProjectBase):
	def test_full_lifecycle(self):
		with self.assertRaises(frappe.ValidationError):  # manager missing: required from the moment it is created
			self.make_project(custom_project_manager=None)
		project = self.make_project()
		self.assertEqual((project.custom_project_stage, project.status), ("Planning", "Open"))
		self.assertFalse(project.custom_baseline_end_date)  # baselined when execution starts

		project = act(project, "Start Execution")
		self.assertEqual(str(project.custom_baseline_end_date), "2027-06-30")
		self.assertEqual(project.custom_project_stage, "In Progress")
		self.assertEqual(str(project.custom_execution_start_date), nowdate())

		with self.assertRaises(frappe.ValidationError):  # no reason / resumption date
			act(project, "Put On Hold")
		project.reload()
		project.custom_hold_reason = "Funding awaited"
		project.custom_expected_resumption_date = add_days(nowdate(), 30)
		project.save()
		project = act(project, "Put On Hold")
		self.assertEqual(project.status, "On hold")
		self.assertEqual(project.custom_stage_before_hold, "In Progress")
		self.assertEqual([t.action for t in get_transitions(project) if t.action.startswith("Resume")], ["Resume Execution"])

		project = act(project, "Resume Execution", "Mark Completed")
		self.assertEqual(project.status, "Completed")
		self.assertEqual(str(project.custom_completion_date), nowdate())

		with self.assertRaises(frappe.ValidationError):  # review remarks required
			act(project, "Close")
		project.reload()
		project.custom_closure_remarks = "Handed over to operations"
		project.save()
		project = act(project, "Close")
		self.assertEqual((project.status, project.is_active), ("Completed", "No"))

	def test_stage_overrides_task_driven_status(self):
		project = self.approved_project()
		project.status = "Completed"  # what ERPNext would set from task progress
		project.save()
		self.assertEqual(project.status, "Open")

	def test_resume_returns_to_planning(self):
		project = self.approved_project()
		project.custom_hold_reason = "Site access"
		project.custom_expected_resumption_date = add_days(nowdate(), 10)
		project.save()
		project = act(project, "Put On Hold", "Resume Planning")
		self.assertEqual(project.custom_project_stage, "Planning")

	def test_new_project_has_no_draft_or_approval_steps(self):
		project = self.make_project()
		self.assertEqual([t.action for t in get_transitions(project)], ["Start Execution", "Put On Hold", "Cancel Project"])

	def test_schedule_revision_after_execution_starts(self):
		draft = self.make_project()
		draft.expected_end_date = "2027-07-31"
		draft.save()  # while planning: no reason, no log
		self.assertFalse(draft.custom_schedule_revisions)

		project = act(draft, "Start Execution")
		project.expected_end_date = "2027-09-30"
		with self.assertRaises(frappe.ValidationError):
			project.save()
		project.reload()
		project.expected_end_date = "2027-09-30"
		project.custom_schedule_change_reason = "Monsoon delay"
		project.save()
		rev = project.custom_schedule_revisions[0]
		self.assertEqual((str(rev.previous_end_date), str(rev.revised_end_date)), ("2027-07-31", "2027-09-30"))
		self.assertEqual(rev.reason, "Monsoon delay")
		self.assertFalse(project.custom_schedule_change_reason)
		self.assertEqual(str(project.custom_baseline_end_date), "2027-07-31")


class TestProjectTemplate(ProjectBase):
	def test_template_fills_defaults_and_tasks(self):
		task = frappe.get_doc({"doctype": "Task", "subject": "PRJTEST Mobilise", "is_template": 1}).insert(
			ignore_permissions=True
		)
		tpl = frappe.get_doc(
			{
				"doctype": "Project Template",
				"name": f"PRJTEST tpl {frappe.generate_hash(length=5)}",
				"project_type": GDL_TYPE,
				"custom_priority": "Critical",
				"custom_cwip_account": self.cwip,
				"custom_default_duration": 30,
				"tasks": [{"task": task.name, "subject": "Mobilise"}],
			}
		).insert(ignore_permissions=True)
		holidays = frappe.get_doc(
			{
				"doctype": "Holiday List",
				"holiday_list_name": f"PRJTEST hl {frappe.generate_hash(length=5)}",
				"from_date": "2026-01-01",
				"to_date": "2027-12-31",
			}
		).insert(ignore_permissions=True)
		project = frappe.get_doc(
			{
				"doctype": "Project",
				"project_name": f"PRJTEST {frappe.generate_hash(length=6)}",
				"project_template": tpl.name,
				"holiday_list": holidays.name,
				"company": COMPANY,
				"custom_project_manager": "Administrator",
				"expected_start_date": "2026-12-01",
			}
		).insert(ignore_permissions=True)
		self.assertRegex(project.name, r"^GDL_01_\d{2}_\d{4}$")  # the type came from the template
		self.assertEqual((project.priority, project.custom_cwip_account), ("Critical", self.cwip))
		self.assertEqual(str(project.expected_end_date), "2026-12-30")
		self.assertEqual(frappe.db.count("Task", {"project": project.name}), 1)


class TestBOQ(ProjectBase):
	def test_boq_values_and_approval(self):
		project = self.approved_project()
		doc = self.make_boq(project.name)
		self.assertEqual(doc.name, f"BOQ-{project.name}-01")
		self.assertEqual(self.make_boq(project.name).name, f"BOQ-{project.name}-02")  # serial per project
		self.assertEqual(doc.total_amount, 700)
		self.assertEqual(doc.cwip_account, self.cwip)
		self.assertEqual(doc.boq_title, f"Civil BOQ - {project.project_name}")
		self.assertEqual([d.balance_qty for d in doc.items], [100, 200])
		self.assertEqual(doc.items[0].item_group, GROUP)

		doc = act(doc, "Submit for Budget Validation", "Validate Budget", "Approve")
		self.assertEqual((doc.docstatus, doc.workflow_state), (1, "Approved"))

		summary = get_boq_summary(project.name)
		self.assertEqual(summary["boqs"][0]["name"], doc.name)
		self.assertEqual(summary["groups"][0]["amount"], 700)

	def test_quantity_must_be_positive(self):
		project = self.approved_project()
		with self.assertRaises(frappe.ValidationError):
			self.make_boq(project.name, lines=[(self.bush, "Square Meter", 0, 1)])

	def test_approval_needs_cwip_account(self):
		project = self.approved_project(custom_cwip_account=None)
		doc = act(self.make_boq(project.name), "Submit for Budget Validation", "Validate Budget")
		with self.assertRaises(frappe.ValidationError):
			act(doc, "Approve")

	def test_boq_uom_comes_from_the_item_when_left_blank(self):
		project = self.approved_project().name
		boq = frappe.get_doc(
			{
				"doctype": "Project BOQ",
				"project": project,
				"segregation": "Civil",
				"items": [{"item_code": self.bush, "qty": 2, "rate": 5}],
			}
		).insert(ignore_permissions=True)
		self.assertEqual(boq.items[0].uom, frappe.db.get_value("Item", self.bush, "stock_uom"))
		self.assertEqual(boq.items[0].amount, 10)

	def test_boq_items_must_be_in_the_segregation_item_groups(self):
		project = self.approved_project().name
		bush_group = frappe.db.get_value("Item", self.bush, "item_group")
		other = frappe.db.get_value("Item Group", {"is_group": 0, "name": ["!=", bush_group]}, "name")
		segregation = frappe.get_doc("BOQ Segregation", "Civil")
		segregation.set("item_groups", [{"item_group": other}])
		segregation.save(ignore_permissions=True)
		with self.assertRaises(frappe.ValidationError):
			self.make_boq(project)
		segregation.set("item_groups", [{"item_group": bush_group}, {"item_group": other}])
		segregation.save(ignore_permissions=True)
		self.make_boq(project, lines=[(self.bush, "Square Meter", 1, 1)])

	def test_closed_project_takes_no_boq(self):
		project = self.make_project()
		project.custom_cancellation_reason = "Dropped"
		project.save()
		act(project, "Cancel Project")
		with self.assertRaises(frappe.ValidationError):
			self.make_boq(project.name)

	def test_template_copy(self):
		frappe.get_doc(
			{
				"doctype": "BOQ Template",
				"template_name": "PRJTEST Civil",
				"segregation": "Civil",
				"items": [{"item_code": self.bush, "uom": "Square Meter", "qty": 10, "rate": 2}],
			}
		).insert()
		rows = boq.get_template_items(["PRJTEST Civil"], "Civil")
		self.assertEqual((rows[0]["item_code"], rows[0]["qty"], rows[0]["item_group"]), (self.bush, 10, GROUP))
		with self.assertRaises(frappe.ValidationError):
			boq.get_template_items(["PRJTEST Civil"], "Electrical")


class TestBOQProcurement(ProjectBase):
	def po(self, boq_name, qty=None, submit=True):
		po = procurement.make_purchase_order(boq_name)
		po.supplier = self.supplier
		if qty is not None:
			po.items = [d for d in po.items if d.item_code == self.bush]
			po.items[0].qty = qty
		po.insert()
		if submit:
			po.submit()
		return po

	def line(self, boq_doc, item_code):
		return next(d for d in frappe.get_doc("Project BOQ", boq_doc.name).items if d.item_code == item_code)

	def test_purchase_order_from_boq(self):
		doc = self.approved_boq()
		po = procurement.make_purchase_order(doc.name)
		self.assertEqual([(d.item_code, d.qty) for d in po.items], [(self.bush, 100), (self.excav, 200)])
		for d in po.items:
			self.assertEqual((d.custom_project_boq, d.project, d.expense_account), (doc.name, doc.project, self.cwip))

		self.po(doc.name, qty=60)
		bush = self.line(doc, self.bush)
		self.assertEqual((bush.ordered_qty, bush.balance_qty), (60, 40))
		self.assertEqual(frappe.db.get_value("Project BOQ", doc.name, "ordered_amount"), 60)

		with self.assertRaises(frappe.ValidationError):  # 40 left, 50 asked
			self.po(doc.name, qty=50, submit=False)

	def test_direct_bill_and_closed_order(self):
		doc = self.approved_boq()
		po = self.po(doc.name, qty=60)

		pi = procurement.make_purchase_invoice(doc.name)
		self.assertEqual([(d.item_code, d.qty) for d in pi.items], [(self.bush, 40), (self.excav, 200)])
		pi.supplier = self.supplier
		pi.items = [d for d in pi.items if d.item_code == self.bush]
		pi.insert()
		self.assertEqual(pi.items[0].expense_account, self.cwip)
		pi.submit()
		bush = self.line(doc, self.bush)
		self.assertEqual((bush.billed_qty, bush.billed_amount, bush.balance_qty), (40, 40, 0))

		# closing the order with nothing received frees its quantity again
		po.reload()
		po.update_status("Closed")
		self.assertEqual(self.line(doc, self.bush).balance_qty, 60)

		with self.assertRaises(frappe.LinkExistsError):
			frappe.get_doc("Project BOQ", doc.name).cancel()

	def test_rows_must_match_the_boq(self):
		doc = self.approved_boq()
		po = procurement.make_purchase_order(doc.name)
		po.supplier = self.supplier
		po.items[0].item_code = self.excav
		with self.assertRaises(frappe.ValidationError):
			po.insert()

	def test_no_new_orders_on_hold(self):
		project = self.approved_project()
		doc = self.approved_boq(project.name)
		project.reload()
		project.custom_hold_reason = "Audit"
		project.custom_expected_resumption_date = add_days(nowdate(), 5)
		project.save()
		act(project, "Put On Hold")
		with self.assertRaises(frappe.ValidationError):
			self.po(doc.name, submit=False)


class TestBOQUpload(ProjectBase):
	def run_import(self, rows, segregation="Civil"):
		with mock.patch.object(boq, "_read_file", return_value=rows):
			return boq.import_boq_items("/private/files/boq.xlsx", segregation)

	def test_spec_layout_upload_creates_missing_items(self):
		rows = [
			["Sl", "Item", "Unit", "Quantity", "Rate", "Amount"],
			["1", f"{GROUP} (Item Group)", "", "", "", ""],
			["1.1", "PRJTEST-BUSH", "Sq.M", "100.00", "1", "100.00"],
			["1.2", "PRJTEST Earthwork in embankment", "Cu.M.", "300", "4", "1,200.00"],
			["Total", "", "", "", "", "1,300.00"],
			["2", f"{STEEL} (Item Group)", "", "", "", ""],
			["2.1", "PRJTEST Supply, fabrication", "M.T.", "100", "5", "500"],
		]
		res = self.run_import(rows)
		lines = res["items"]
		self.assertEqual([d["item_group"] for d in lines], [GROUP, GROUP, STEEL])
		self.assertEqual(lines[0]["item_code"], self.bush)  # matched by name within the group
		self.assertEqual([d["uom"] for d in lines], ["Square Meter", "Cubic Meter", "Tonne"])
		self.assertEqual((lines[1]["qty"], lines[1]["rate"]), (300, 4))
		self.assertEqual(len(res["created"]), 2)
		created = frappe.get_doc("Item", lines[2]["item_code"])
		self.assertEqual((created.is_stock_item, created.item_group, created.stock_uom), (0, STEEL, "Tonne"))

	def test_asset_per_item_boq_needs_existing_items(self):
		rows = [
			["Item Group", "Item Name", "UOM", "Quantity", "Unit Rate"],
			[GROUP, "PRJTEST brand new transformer", "Nos", "1", "100"],
		]
		before = frappe.db.count("Item")
		with self.assertRaises(frappe.ValidationError):
			self.run_import(rows, segregation="Electrical")
		self.assertEqual(frappe.db.count("Item"), before)

	def test_errors_import_nothing(self):
		rows = [
			["Item Group", "Item Name", "UOM", "Quantity", "Unit Rate"],
			[GROUP, "PRJTEST valid new line", "Nos", "1", "100"],
			[GROUP, "PRJTEST bad unit", "Furlong-ish", "1", "100"],
			["PRJTEST No Such Group", "x", "Nos", "1", "1"],
		]
		before = frappe.db.count("Item")
		with self.assertRaises(frappe.ValidationError) as ctx:
			self.run_import(rows)
		self.assertIn("Furlong-ish", str(ctx.exception))
		self.assertIn("PRJTEST No Such Group", str(ctx.exception))
		self.assertEqual(frappe.db.count("Item"), before)
