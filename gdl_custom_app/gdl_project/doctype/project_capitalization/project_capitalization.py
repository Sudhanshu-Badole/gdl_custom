"""Project Capitalization: Project Completion -> Technical Verification -> Asset Identification -> Asset
Categorization -> Asset Capitalization -> Fixed Asset Creation -> Depreciation Commencement.

The cost capitalized is what the approved BOQ was billed to its CWIP account (Purchase Invoice rows of non-stock, non
fixed-asset items charged to a Capital Work in Progress account) and has not been capitalized yet. The BOQ's
segregation decides the assets: "One asset for the whole BOQ" (Civil) gives one asset carrying every line's cost,
"One asset per BOQ item" (Electrical) one asset per BOQ line.

ERPNext's standard composite asset flow does the accounting: for each asset row a draft Composite Asset is created, an
Asset Capitalization consumes the CWIP cost as service items (credit CWIP, debit the asset category's fixed asset or
CWIP account) and the asset is submitted, which books it and starts depreciation."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.naming import getseries
from frappe.utils import flt, nowtime

from gdl_custom_app.gdl_project.project import get_stage

WHOLE_BOQ = "One asset for the whole BOQ"
WHOLE_KEY = "BOQ"
ALLOWED_STAGES = ("In Progress", "Completed", "Closed")
VERIFIED_STATE = "Pending Capitalization"


class ProjectCapitalization(Document):
	# the assets and capitalizations this creates are cancelled with it
	ignore_linked_doctypes = ("Asset", "Asset Capitalization", "GL Entry", "Asset Movement")

	def autoname(self):
		prefix = f"CAP-{self.project}-"
		self.name = prefix + getseries(prefix, 2)

	def validate(self):
		self.validate_project_and_boq()
		self.validate_assets()
		self.validate_costs()
		self.record_verification()

	def validate_project_and_boq(self):
		stage = get_stage(self.project)
		if not stage or not stage.custom_is_gdl_project:
			frappe.throw(_("Project {0} is not a GDL project.").format(frappe.bold(self.project)))
		if stage.custom_project_stage not in ALLOWED_STAGES:
			frappe.throw(
				_("Assets are capitalized once the work is executed: project {0} is {1}.").format(
					frappe.bold(self.project), _(stage.custom_project_stage or "Planning")
				)
			)
		boq = frappe.db.get_value("Project BOQ", self.project_boq, ["project", "docstatus"], as_dict=True)
		if not boq or boq.project != self.project or boq.docstatus != 1:
			frappe.throw(_("Project BOQ {0} is not an approved BOQ of project {1}.").format(self.project_boq, self.project))

	def validate_assets(self):
		whole = self.capitalization_rule == WHOLE_BOQ
		if whole and len(self.assets) != 1:
			frappe.throw(
				_("BOQ {0} ({1}) is capitalized as one asset: keep exactly one asset row.").format(
					self.project_boq, self.segregation
				)
			)
		keys = set()
		for row in self.assets:
			row.asset_key = WHOLE_KEY if whole else row.asset_key
			if not row.asset_key:
				frappe.throw(_("Asset row {0} is not linked to a BOQ line. Use Get CWIP Costs.").format(row.idx))
			if row.asset_key in keys:
				frappe.throw(_("Asset row {0}: the BOQ line already has an asset row.").format(row.idx))
			keys.add(row.asset_key)
			item = frappe.get_cached_value("Item", row.item_code, ["is_fixed_asset", "asset_category"], as_dict=True)
			if not item or not item.is_fixed_asset or not item.asset_category:
				frappe.throw(
					_("Asset row {0}: {1} is not a fixed asset item with an Asset Category.").format(
						row.idx, frappe.bold(row.item_code)
					),
					title=_("Asset Item Required"),
				)
			row.asset_category = item.asset_category

	def validate_costs(self):
		available = get_available_costs(self.project_boq, exclude=self.name)
		keys = {row.asset_key for row in self.assets}
		per_asset = {}
		seen = set()
		for row in self.costs:
			if self.capitalization_rule == WHOLE_BOQ:
				row.asset_key = WHOLE_KEY
			if row.asset_key not in keys:
				frappe.throw(_("Cost row {0} belongs to no asset row.").format(row.idx))
			key = (row.boq_detail, row.expense_account, row.cost_center)
			if key in seen:
				frappe.throw(_("Cost row {0} appears twice.").format(row.idx))
			seen.add(key)
			row.available_amount = flt(available.get(key, {}).get("amount"))
			if flt(row.amount) <= 0:
				frappe.throw(_("Cost row {0}: the amount must be greater than zero.").format(row.idx))
			if flt(row.amount) > row.available_amount + 0.005:
				frappe.throw(
					_("Cost row {0} ({1}): {2} is more than the uncapitalized CWIP cost {3}.").format(
						row.idx,
						row.item_name or row.item_code,
						frappe.format(row.amount, "Currency"),
						frappe.format(row.available_amount, "Currency"),
					),
					title=_("More Than the CWIP Cost"),
				)
			per_asset[row.asset_key] = per_asset.get(row.asset_key, 0.0) + flt(row.amount)
		for row in self.assets:
			row.cost = per_asset.get(row.asset_key, 0.0)
			if not row.cost:
				frappe.throw(_("Asset row {0} ({1}) has no cost to capitalize.").format(row.idx, row.asset_name))
		self.total_cost = sum(flt(r.amount) for r in self.costs)

	def record_verification(self):
		"""Technical Verification: the Verify action records who verified and when; the remarks are required."""
		before = self.get_doc_before_save()
		if self.workflow_state != VERIFIED_STATE or (before and before.workflow_state == VERIFIED_STATE):
			return
		if not (self.verification_remarks or "").strip():
			frappe.throw(_("Enter the Verification Remarks: the outcome of the technical verification."))
		self.verified_by = frappe.session.user
		self.verified_on = frappe.utils.nowdate()

	@frappe.whitelist()
	def get_costs(self):
		"""Fill the asset rows and the cost rows with the BOQ's uncapitalized CWIP cost."""
		boq = frappe.get_doc("Project BOQ", self.project_boq)
		project = frappe.db.get_value(
			"Project", self.project, ["custom_site_location", "department"], as_dict=True
		) or frappe._dict()
		asset_item = frappe.db.get_value("BOQ Segregation", boq.segregation, "default_asset_item")
		available = get_available_costs(self.project_boq, exclude=self.name)
		whole = boq.capitalization_rule == WHOLE_BOQ
		lines = {d.name: d for d in boq.items}

		self.set("assets", [])
		self.set("costs", [])
		for (boq_detail, account, cost_center), v in sorted(
			available.items(), key=lambda kv: lines[kv[0][0]].idx if kv[0][0] in lines else 0
		):
			if flt(v["amount"]) <= 0:
				continue
			key = WHOLE_KEY if whole else boq_detail
			if not any(a.asset_key == key for a in self.assets):
				line = lines.get(boq_detail)
				self.append(
					"assets",
					{
						"asset_key": key,
						"asset_name": (boq.boq_title or boq.name) if whole else (line.item_name or line.item_code),
						"boq_item": None if whole else line.item_code,
						"item_code": asset_item,
						"location": project.custom_site_location,
						"department": project.department,
					},
				)
			self.append(
				"costs",
				{
					"asset_key": key,
					"boq_detail": boq_detail,
					"item_code": v["item_code"],
					"item_name": v["item_name"],
					"expense_account": account,
					"cost_center": cost_center,
					"available_amount": v["amount"],
					"amount": v["amount"],
				},
			)
		if not self.costs:
			frappe.msgprint(_("BOQ {0} has no uncapitalized CWIP cost.").format(self.project_boq))
		for row in self.assets:
			row.cost = sum(flt(c.amount) for c in self.costs if c.asset_key == row.asset_key)
		self.total_cost = sum(flt(c.amount) for c in self.costs)

	def before_submit(self):
		self.validate_costs()  # other capitalizations may have used the cost meanwhile
		if not self.verified_by:
			frappe.throw(_("The capitalization needs the technical verification first."))

	def on_submit(self):
		for row in self.assets:
			asset = self.make_asset(row)
			capitalization = self.make_asset_capitalization(row, asset)
			row.db_set({"asset": asset.name, "asset_capitalization": capitalization.name})
			if self.submit_assets:
				self.submit_asset(asset.name)
		update_boq_capitalized(self.project_boq)

	def submit_asset(self, name):
		"""Depreciation Commencement: once the capitalization has given the asset its value, take the useful life and
		depreciation method of the Asset Category and submit the asset, which books it and starts its schedule."""
		from erpnext.assets.doctype.asset.asset import get_item_details

		asset = frappe.get_doc("Asset", name)
		books = get_item_details(asset.item_code, asset.asset_category, asset.net_purchase_amount)
		if books:
			asset.calculate_depreciation = 1
			asset.set("finance_books", books)
			for book in asset.finance_books:
				book.depreciation_start_date = frappe.utils.get_last_day(self.posting_date)
		asset.flags.ignore_permissions = True
		asset.submit()

	def make_asset(self, row):
		"""Draft Composite Asset without depreciation: it has no value until the Asset Capitalization."""
		category = row.asset_category or frappe.get_cached_value("Item", row.item_code, "asset_category")
		asset = frappe.get_doc(
			{
				"doctype": "Asset",
				"asset_name": row.asset_name,
				"item_code": row.item_code,
				"asset_category": category,
				"asset_type": "Composite Asset",
				"net_purchase_amount": 0,  # the Asset Capitalization adds the CWIP cost
				"company": self.company,
				"location": row.location,
				"department": row.department,
				"custodian": row.custodian,
				"cost_center": self.cost_center or frappe.get_cached_value("Company", self.company, "cost_center"),
				"purchase_date": self.posting_date,
				"available_for_use_date": self.posting_date,
				"calculate_depreciation": 0,
				"custom_project": self.project,
				"custom_project_boq": self.project_boq,
				"custom_project_capitalization": self.name,
				"custom_maintenance_department": row.maintenance_department,
			}
		)
		asset.flags.ignore_permissions = True
		asset.insert()
		return asset

	def make_asset_capitalization(self, row, asset):
		capitalization = frappe.get_doc(
			{
				"doctype": "Asset Capitalization",
				"company": self.company,
				"target_item_code": row.item_code,
				"target_asset": asset.name,
				"posting_date": self.posting_date,
				"posting_time": nowtime(),
				"set_posting_time": 1,
				"project": self.project,
				"cost_center": asset.cost_center,
				"service_items": [
					{
						"item_code": c.item_code,
						"expense_account": c.expense_account,
						"cost_center": c.cost_center or asset.cost_center,
						"qty": 1,
						"rate": c.amount,
						"amount": c.amount,
					}
					for c in self.costs
					if c.asset_key == row.asset_key
				],
			}
		)
		capitalization.flags.ignore_permissions = True
		capitalization.insert()
		capitalization.submit()
		return capitalization

	def on_cancel(self):
		"""Undo in reverse: the Asset Capitalization (puts the cost back on CWIP), then the asset. ERPNext refuses to
		cancel an asset that has posted depreciation: such assets have to be disposed of the standard way instead."""
		for row in self.assets:
			if row.asset_capitalization:
				capitalization = frappe.get_doc("Asset Capitalization", row.asset_capitalization)
				if capitalization.docstatus == 1:
					capitalization.flags.ignore_permissions = True
					capitalization.cancel()
			if row.asset and frappe.db.get_value("Asset", row.asset, "docstatus") == 1:
				asset = frappe.get_doc("Asset", row.asset)
				asset.flags.ignore_permissions = True
				asset.cancel()
		update_boq_capitalized(self.project_boq)


def get_cwip_costs(project_boq):
	"""{(boq_detail, cwip_account, cost_center): {"amount", "item_code", "item_name"}} billed to CWIP for the BOQ."""
	rows = frappe.db.sql(
		"""select d.custom_boq_detail as boq_detail, d.expense_account, d.cost_center,
			max(d.item_code) as item_code, max(d.item_name) as item_name, sum(d.base_net_amount) as amount
		from `tabPurchase Invoice Item` d
			join `tabPurchase Invoice` p on p.name = d.parent
			join `tabAccount` acc on acc.name = d.expense_account
			left join `tabItem` it on it.name = d.item_code
		where p.docstatus = 1 and d.custom_project_boq = %s
			and acc.account_type = 'Capital Work in Progress'
			and ifnull(it.is_stock_item, 0) = 0 and ifnull(d.is_fixed_asset, 0) = 0
		group by d.custom_boq_detail, d.expense_account, d.cost_center""",
		project_boq,
		as_dict=True,
	)
	return {(r.boq_detail, r.expense_account, r.cost_center): r for r in rows}


def get_capitalized(project_boq, exclude=None):
	rows = frappe.db.sql(
		"""select c.boq_detail, c.expense_account, c.cost_center, sum(c.amount) as amount
		from `tabProject Capitalization Cost` c join `tabProject Capitalization` p on p.name = c.parent
		where p.docstatus = 1 and p.project_boq = %s and p.name != %s
		group by c.boq_detail, c.expense_account, c.cost_center""",
		(project_boq, exclude or ""),
		as_dict=True,
	)
	return {(r.boq_detail, r.expense_account, r.cost_center): flt(r.amount) for r in rows}


def get_available_costs(project_boq, exclude=None):
	"""CWIP cost of the BOQ not capitalized yet, per BOQ line, CWIP account and cost center."""
	capitalized = get_capitalized(project_boq, exclude)
	out = {}
	for key, r in get_cwip_costs(project_boq).items():
		out[key] = {
			"amount": flt(r.amount) - capitalized.get(key, 0.0),
			"item_code": r.item_code,
			"item_name": r.item_name,
		}
	return out


def update_boq_capitalized(project_boq):
	"""Capitalized amount of each BOQ line and of the BOQ."""
	per_line = dict(
		frappe.db.sql(
			"""select c.boq_detail, sum(c.amount)
			from `tabProject Capitalization Cost` c join `tabProject Capitalization` p on p.name = c.parent
			where p.docstatus = 1 and p.project_boq = %s group by c.boq_detail""",
			project_boq,
		)
	)
	for line in frappe.get_all("Project BOQ Detail", filters={"parent": project_boq}, pluck="name"):
		frappe.db.set_value(
			"Project BOQ Detail", line, "capitalized_amount", flt(per_line.get(line)), update_modified=False
		)
	frappe.db.set_value(
		"Project BOQ", project_boq, "capitalized_amount", sum(flt(v) for v in per_line.values()), update_modified=False
	)
