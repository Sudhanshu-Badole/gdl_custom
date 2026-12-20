"""GDL Project phase 2: Project Budget and revisions, budget checks (BOQ blocks, PO warns), actual cost and
commitments, Cost Category on cost rows, tasks and milestones, alerts and escalations, the Project page data and the
project reports.

All data is created inside the test and rolled back, so the site is left untouched."""

import frappe
from erpnext.accounts.utils import get_fiscal_year
from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_invoice as invoice_from_order
from frappe.utils import add_days, getdate, nowdate
from frappe.utils.messages import get_message_log

from gdl_custom_app.gdl_project import alerts, budget, overview, procurement, tasks
from gdl_custom_app.tests.test_project_phase1 import COMPANY, GROUP, ProjectBase, act

TODAY = getdate(nowdate())


class Phase2Base(ProjectBase):
	def setUp(self):
		super().setUp()
		frappe.db.set_single_value("GDL Project Settings", "boq_budget_check", 1)
		self.fy = get_fiscal_year(nowdate(), company=COMPANY)[0]

	def make_budget(self, project, lines=None, approve=True):
		lines = lines or [("Civil Works", 1000), ("Materials", 500)]
		doc = frappe.get_doc(
			{
				"doctype": "Project Budget",
				"project": project,
				"budget_date": nowdate(),
				"budget_owner": "Administrator",
				"items": [{"cost_category": c, "fiscal_year": self.fy, "original_amount": a} for c, a in lines],
			}
		).insert()
		return act(doc, "Submit for Approval", "Approve") if approve else doc

	def revise(self, budget_name, lines, approve=True):
		doc = frappe.get_doc(
			{
				"doctype": "Project Budget Revision",
				"project_budget": budget_name,
				"reason": "Scope change",
				"items": [{"cost_category": c, "fiscal_year": self.fy, "revised_amount": a} for c, a in lines],
			}
		).insert()
		return act(doc, "Submit for Approval", "Approve") if approve else doc

	def budget_line(self, budget_name, category):
		return frappe.db.get_value(
			"Project Budget Item",
			{"parent": budget_name, "cost_category": category},
			["original_amount", "revised_amount"],
		)

	def order(self, boq_name):
		po = procurement.make_purchase_order(boq_name)
		po.supplier = self.supplier
		return po

	def live_project(self, **extra):
		extra.setdefault("expected_start_date", add_days(TODAY, -60))
		extra.setdefault("expected_end_date", add_days(TODAY, 120))
		return self.approved_project(**extra)

	def make_task(self, project, **extra):
		return frappe.get_doc(
			{
				"doctype": "Task",
				"subject": f"PRJTEST task {frappe.generate_hash(length=5)}",
				"project": project,
				"exp_start_date": add_days(TODAY, -10),
				"exp_end_date": add_days(TODAY, 10),
				**extra,
			}
		).insert()

	def alerts_for(self, doctype, name):
		return sorted(
			frappe.get_all(
				"Notification Log",
				filters={"document_type": doctype, "document_name": name, "type": "Alert"},
				pluck="for_user",
			)
		)


class TestProjectBudget(Phase2Base):
	def test_budget_lines_and_monthly_split(self):
		project = self.approved_project().name
		doc = self.make_budget(project, approve=False)
		self.assertEqual(doc.name, f"PB-{project}-01")
		self.assertEqual((doc.total_original, doc.total_revised), (1500, 1500))

		doc.append("items", {"cost_category": "Civil Works", "fiscal_year": self.fy, "original_amount": 5})
		with self.assertRaises(frappe.ValidationError):  # same category and year twice
			doc.save()
		doc.reload()

		doc.split_evenly()
		self.assertTrue(doc.monthly)
		for row in doc.items:
			months = [m for m in doc.monthly if m.cost_category == row.cost_category]
			self.assertAlmostEqual(sum(m.amount for m in months), row.original_amount, places=2)
		doc.save()

		doc.monthly[0].amount += 10
		with self.assertRaises(frappe.ValidationError):  # months no longer add up to the line
			doc.save()

	def test_one_budget_per_project(self):
		project = self.approved_project().name
		self.make_budget(project)
		with self.assertRaises(frappe.ValidationError):
			self.make_budget(project, approve=False)

	def test_revision_moves_revised_amounts_only(self):
		project = self.approved_project().name
		b = self.make_budget(project)
		r1 = self.revise(b.name, [("Civil Works", 1500), ("Materials", 500), ("Travel", 200)], approve=False)
		self.assertEqual(sorted(r.cost_category for r in r1.items), ["Civil Works", "Travel"])  # unchanged dropped
		self.assertEqual(r1.total_change, 700)
		r1 = act(r1, "Submit for Approval", "Approve")

		self.assertEqual(self.budget_line(b.name, "Civil Works"), (1000, 1500))
		self.assertEqual(self.budget_line(b.name, "Travel"), (0, 200))
		self.assertEqual(
			frappe.db.get_value("Project Budget", b.name, ["total_original", "total_revised"]), (1500, 2200)
		)

		r2 = self.revise(b.name, [("Civil Works", 1200)])
		with self.assertRaises(frappe.ValidationError):  # undone newest first
			frappe.get_doc("Project Budget Revision", r1.name).cancel()
		frappe.get_doc("Project Budget Revision", r2.name).cancel()
		self.assertEqual(self.budget_line(b.name, "Civil Works"), (1000, 1500))
		frappe.get_doc("Project Budget Revision", r1.name).cancel()
		self.assertEqual(self.budget_line(b.name, "Civil Works"), (1000, 1000))
		self.assertIsNone(self.budget_line(b.name, "Travel"))
		self.assertEqual(
			frappe.db.get_value("Project Budget", b.name, ["total_original", "total_revised"]), (1500, 1500)
		)

		with self.assertRaises(frappe.ValidationError):  # nothing changes
			self.revise(b.name, [("Civil Works", 1000)], approve=False)


class TestBudgetControl(Phase2Base):
	def test_boq_budget_validation_blocks_overrun(self):
		project = self.approved_project().name
		boq = act(self.make_boq(project), "Submit for Budget Validation")  # Civil, 700
		with self.assertRaises(frappe.ValidationError):  # no approved budget yet
			act(boq, "Validate Budget")

		b = self.make_budget(project, [("Civil Works", 500)])
		with self.assertRaises(frappe.ValidationError):  # 700 > 500
			act(frappe.get_doc("Project BOQ", boq.name), "Validate Budget")

		self.revise(b.name, [("Civil Works", 800)])
		boq = act(frappe.get_doc("Project BOQ", boq.name), "Validate Budget", "Approve")
		self.assertEqual(boq.docstatus, 1)

		second = act(
			self.make_boq(project, lines=[(self.bush, "Square Meter", 200, 1)]), "Submit for Budget Validation"
		)
		with self.assertRaises(frappe.ValidationError):  # 700 approved + 200 > 800
			act(second, "Validate Budget")

	def test_purchase_order_over_budget_only_warns(self):
		project = self.approved_project().name
		b = self.make_budget(project, [("Civil Works", 700)])
		boq = act(self.make_boq(project), "Submit for Budget Validation", "Validate Budget", "Approve")
		self.revise(b.name, [("Civil Works", 300)])

		frappe.clear_messages()
		po = self.order(boq.name)
		po.insert()
		self.assertIn("Project Budget Exceeded", [m.get("title") for m in get_message_log()])
		po.submit()
		self.assertEqual(po.docstatus, 1)


class TestActualCost(Phase2Base):
	def test_actual_committed_and_cost_category(self):
		project = self.approved_project().name
		self.make_budget(project)
		boq = act(self.make_boq(project), "Submit for Budget Validation", "Validate Budget", "Approve")

		po = self.order(boq.name)
		po.insert()
		self.assertEqual({d.custom_cost_category for d in po.items}, {"Civil Works"})  # from the segregation
		po.submit()
		line = budget.summarize([project], COMPANY)[(project, "Civil Works", self.fy)]
		self.assertEqual((line["actual"], line["committed"]), (0, 700))

		pi = invoice_from_order(po.name)
		pi.items = [d for d in pi.items if d.item_code == self.bush]  # 100 x 1
		pi.insert()
		pi.submit()

		cash = frappe.db.get_value("Account", {"company": COMPANY, "account_type": "Cash", "is_group": 0})
		expense = frappe.db.get_value(
			"Account", {"company": COMPANY, "root_type": "Expense", "is_group": 0, "account_type": ""}
		)
		cost_center = frappe.get_cached_value("Company", COMPANY, "cost_center")
		je = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": COMPANY,
				"posting_date": nowdate(),
				"accounts": [
					{
						"account": expense,
						"debit_in_account_currency": 50,
						"project": project,
						"cost_center": cost_center,
					},
					{"account": cash, "credit_in_account_currency": 50},
				],
			}
		)
		with self.assertRaises(frappe.ValidationError):  # project cost row without a category
			je.insert()
		je.accounts[0].custom_cost_category = "Materials"
		je.insert()
		je.submit()

		data = budget.summarize([project], COMPANY)
		civil, materials = data[(project, "Civil Works", self.fy)], data[(project, "Materials", self.fy)]
		self.assertEqual((civil["actual"], civil["committed"]), (100, 600))
		self.assertEqual(materials["actual"], 50)

		totals = budget.project_summary(project)["totals"]
		self.assertEqual((totals["revised"], totals["used"], totals["remaining"]), (1500, 750, 750))

	def test_item_group_category_is_default(self):
		project = self.approved_project().name
		frappe.db.set_value("Item Group", GROUP, "custom_cost_category", "Materials")
		mr = frappe.get_doc(
			{
				"doctype": "Material Request",
				"material_request_type": "Purchase",
				"company": COMPANY,
				"transaction_date": nowdate(),
				"schedule_date": add_days(nowdate(), 7),
				"items": [
					{"item_code": self.bush, "qty": 1, "schedule_date": add_days(nowdate(), 7), "project": project}
				],
			}
		).insert()
		self.assertEqual(mr.items[0].custom_cost_category, "Materials")


class TestTasks(Phase2Base):
	def test_milestone_needs_date_and_responsible(self):
		project = self.live_project().name
		with self.assertRaises(frappe.ValidationError):
			self.make_task(project, is_milestone=1)
		task = self.make_task(project, is_milestone=1, custom_responsible="Administrator")
		self.assertTrue(
			frappe.db.exists(
				"ToDo",
				{"reference_type": "Task", "reference_name": task.name, "allocated_to": "Administrator", "status": "Open"},
			)
		)

	def test_task_boq_and_milestone_belong_to_the_task_project(self):
		project = self.live_project().name
		other = self.live_project().name
		boq = self.make_boq(project)
		milestone = self.make_task(project, is_milestone=1, custom_responsible="Administrator", exp_end_date=add_days(TODAY, 5))
		task = self.make_task(project, custom_boq=boq.name, custom_milestone=milestone.name)
		self.assertEqual((task.custom_boq, task.custom_milestone), (boq.name, milestone.name))
		with self.assertRaises(frappe.ValidationError):
			self.make_task(other, custom_boq=boq.name)
		with self.assertRaises(frappe.ValidationError):
			self.make_task(other, custom_milestone=milestone.name)
		plain = self.make_task(project)
		with self.assertRaises(frappe.ValidationError):  # not flagged as a milestone
			self.make_task(project, custom_milestone=plain.name)

	def test_completion_dates_and_stage_status_kept(self):
		project = self.live_project()
		task = self.make_task(project.name)
		project.reload()
		project.custom_hold_reason = "Funding"
		project.custom_expected_resumption_date = add_days(TODAY, 10)
		project.save()
		act(project, "Put On Hold")

		task.reload()
		task.status = "Completed"
		task.save()
		self.assertEqual((task.progress, getdate(task.completed_on), getdate(task.act_start_date)), (100, TODAY, TODAY))
		# ERPNext recomputes the status from task progress; the stage keeps it On hold
		self.assertEqual(frappe.db.get_value("Project", project.name, "status"), "On hold")

	def test_no_tasks_on_cancelled_project(self):
		project = self.approved_project()
		project.custom_cancellation_reason = "Funding withdrawn"
		project.save()
		act(project, "Cancel Project")
		with self.assertRaises(frappe.ValidationError):
			self.make_task(project.name)

	def test_planned_progress(self):
		project = self.live_project()
		self.make_task(project.name, exp_start_date=add_days(TODAY, -10), exp_end_date=add_days(TODAY, -1))
		self.make_task(project.name, exp_start_date=TODAY, exp_end_date=add_days(TODAY, 9))
		project.reload()
		self.assertEqual(tasks.planned_progress(project), 55.0)  # (100% + 10%) / 2


class TestAlerts(Phase2Base):
	def setUp(self):
		super().setUp()
		self.escalation_user = "prjtest-escalation@example.com"
		if not frappe.db.exists("User", self.escalation_user):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": self.escalation_user,
					"first_name": "PRJTEST Escalation",
					"send_welcome_email": 0,
					"user_type": "System User",
				}
			).insert(ignore_permissions=True)
		settings = frappe.get_single("GDL Project Settings")
		settings.enable_alerts = 1
		settings.escalation_days = 3
		settings.reminder_days = 7
		settings.budget_alert_percent = 90
		settings.set("escalation_users", [{"user": self.escalation_user}])
		settings.save()

	def test_overdue_task_escalates_once_a_day(self):
		project = act(self.live_project(), "Start Execution").name
		late = self.make_task(
			project, exp_start_date=add_days(TODAY, -20), exp_end_date=add_days(TODAY, -5), custom_responsible="Administrator"
		)
		recent = self.make_task(
			project, exp_start_date=add_days(TODAY, -20), exp_end_date=add_days(TODAY, -1), custom_responsible="Administrator"
		)
		milestone = self.make_task(
			project, exp_end_date=add_days(TODAY, 3), is_milestone=1, custom_responsible="Administrator"
		)
		alerts.send_alerts()
		alerts.send_alerts()  # same day: nothing new
		self.assertEqual(self.alerts_for("Task", late.name), ["Administrator", self.escalation_user])
		self.assertEqual(self.alerts_for("Task", recent.name), ["Administrator"])  # not yet escalated
		self.assertEqual(self.alerts_for("Task", milestone.name), ["Administrator"])  # coming up

	def test_critical_issue_and_budget_alerts(self):
		project = self.approved_project().name
		issue = frappe.get_doc(
			{
				"doctype": "Project Issue",
				"subject": "Slope failure at site",
				"project": project,
				"severity": "Critical",
				"raised_on": add_days(TODAY, -5),
			}
		).insert()
		self.assertEqual(self.alerts_for("Project Issue", issue.name), ["Administrator"])

		b = self.make_budget(project, [("Civil Works", 700)])
		boq = act(self.make_boq(project), "Submit for Budget Validation", "Validate Budget", "Approve")
		self.order(boq.name).insert().submit()  # 700 committed = 100% of the budget
		alerts.send_alerts()
		alerts.send_alerts()
		self.assertEqual(self.alerts_for("Project Budget", b.name), ["Administrator"])
		# the critical issue open for 5 days is escalated
		self.assertEqual(
			self.alerts_for("Project Issue", issue.name), ["Administrator", "Administrator", self.escalation_user]
		)

	def test_stage_change_notifies_manager(self):
		project = act(self.approved_project(), "Start Execution")
		self.assertIn("Administrator", self.alerts_for("Project", project.name))

	def test_approvers_told_when_approval_needed(self):
		frappe.get_doc("User", self.escalation_user).add_roles("Budget Reviewer")
		boq = act(self.make_boq(self.approved_project().name), "Submit for Budget Validation")
		self.assertIn(self.escalation_user, self.alerts_for("Project BOQ", boq.name))

	def test_weekly_progress_history(self):
		project = self.live_project()
		alerts.record_progress()
		alerts.record_progress()
		alerts.record_progress(add_days(TODAY, 7))
		history = frappe.get_all(
			"Project Progress Log", filters={"parent": project.name}, fields=["log_date"], order_by="idx"
		)
		self.assertEqual([getdate(h.log_date) for h in history], [TODAY, add_days(TODAY, 7)])


class TestProjectPage(Phase2Base):
	def test_overview_and_reports(self):
		project = self.live_project().name
		self.make_budget(project)
		boq = act(self.make_boq(project), "Submit for Budget Validation")
		self.make_task(
			project, is_milestone=1, custom_responsible="Administrator", exp_end_date=add_days(TODAY, -2)
		)
		frappe.get_doc({"doctype": "Project Issue", "subject": "Access road", "project": project, "severity": "High"}).insert()

		data = overview.get_overview(project)
		self.assertEqual(data["next_milestone"]["status"], "Delayed")
		self.assertEqual(data["issues"]["critical"], 1)
		self.assertEqual(data["budget"]["totals"]["revised"], 1500)
		self.assertIn(("Project BOQ", boq.name), [(a.doctype, a.name) for a in data["pending_approvals"]])

		from gdl_custom_app.gdl_project.report.active_projects import active_projects
		from gdl_custom_app.gdl_project.report.boq_vs_actual import boq_vs_actual
		from gdl_custom_app.gdl_project.report.overall_project_details import overall_project_details
		from gdl_custom_app.gdl_project.report.project_budget_utilization import project_budget_utilization
		from gdl_custom_app.gdl_project.report.project_procurement_status import project_procurement_status

		_cols, rows = active_projects.execute({"company": COMPANY})
		row = next(r for r in rows if r["project"] == project)
		self.assertEqual((row["revised_budget"], row["critical_issues"]), (1500, 1))

		_cols, rows = project_budget_utilization.execute({"company": COMPANY, "project": project})
		self.assertEqual(sorted((r["cost_category"], r["revised"]) for r in rows), [("Civil Works", 1000), ("Materials", 500)])
		_cols, rows = project_budget_utilization.execute({"company": COMPANY, "project": project, "group_by": "Project"})
		self.assertEqual(rows[0]["remaining"], 1500)

		boq = act(frappe.get_doc("Project BOQ", boq.name), "Validate Budget", "Approve")
		po = self.order(boq.name)
		po.items = [d for d in po.items if d.item_code == self.bush]
		po.items[0].qty = 60
		po.insert().submit()
		_cols, rows = boq_vs_actual.execute({"project": project})
		bush = next(r for r in rows if r.item_code == self.bush)
		self.assertEqual((bush.boq_qty, bush.procured_qty, bush.balance_qty, bush.qty_variation), (100, 60, 40, -40))

		_cols, rows = project_procurement_status.execute({"project": project})
		self.assertEqual([(r.voucher_type, r.voucher_no, r.project_amount) for r in rows], [("Purchase Order", po.name, 60)])

		_cols, rows = overall_project_details.execute({"project": project})
		self.assertIn(project, [r.get("value") for r in rows])
