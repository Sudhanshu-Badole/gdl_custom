import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_months, cint, flt, get_first_day, getdate

from gdl_custom_app.gdl_budget import engine


class BudgetAllocation(Document):
	def validate(self):
		self.validate_masters()
		self.validate_duplicates()
		self.build_monthly_distribution()
		self.total_budget = sum(flt(r.budget_amount) for r in self.items)
		if not self.budget_version:
			self.budget_version = "Original"

	def before_submit(self):
		if not self.approved_by:
			self.approved_by = frappe.session.user

	def before_cancel(self):
		used = frappe.db.exists(
			"Budget Utilization",
			{
				"company": self.company,
				"fiscal_year": self.fiscal_year,
				"is_cancelled": 0,
				"cost_center": ["in", [r.cost_center for r in self.items]],
				"gl_account": ["in", [r.gl_account for r in self.items]],
			},
		)
		if used:
			frappe.throw(_("This budget has recorded utilization and cannot be cancelled."))
		if frappe.db.exists("Budget Revision", {"original_budget": self.name, "docstatus": 1}):
			frappe.throw(_("Cancel the submitted Budget Revisions of this budget first."))

	# ---- validation -----------------------------------------------------------------------------------------

	def validate_masters(self):
		settings = engine.get_settings()
		for row in self.items:
			cc = frappe.db.get_value("Cost Center", row.cost_center, ["company", "is_group"], as_dict=True)
			if cc.company != self.company:
				frappe.throw(_("Row {0}: Cost Center {1} does not belong to {2}.").format(row.idx, row.cost_center, self.company))
			if cc.is_group and not cint(settings.group_cost_center_budget):
				frappe.throw(
					_(
						"Row {0}: Cost Center {1} is a group. Budgets are allocated at individual cost centers (enable Group Cost Center Budget in Budget Control Settings to allow groups)."
					).format(row.idx, row.cost_center)
				)
			mapped = frappe.db.get_value(
				"Budget GL Mapping",
				{"company": self.company, "gl_account": row.gl_account, "enabled": 1},
				"budget_category",
			)
			if mapped != self.budget_category:
				frappe.throw(
					_("Row {0}: Account {1} is not mapped to the {2} budget category in Budget GL Mapping.").format(
						row.idx, row.gl_account, self.budget_category
					)
				)
			if flt(row.budget_amount) < 0:
				frappe.throw(_("Row {0}: Budget Amount cannot be negative.").format(row.idx))

	def validate_duplicates(self):
		seen = set()
		for row in self.items:
			key = (row.cost_center, row.gl_account)
			if key in seen:
				frappe.throw(_("Row {0}: {1} / {2} appears more than once.").format(row.idx, row.cost_center, row.gl_account))
			seen.add(key)
			other = frappe.db.sql(
				"""select a.name from `tabBudget Allocation Item` i join `tabBudget Allocation` a on a.name = i.parent
				where a.docstatus < 2 and a.company = %s and a.fiscal_year = %s and i.cost_center = %s
					and i.gl_account = %s and a.name != %s limit 1""",
				(self.company, self.fiscal_year, row.cost_center, row.gl_account, self.name or ""),
			)
			if other:
				frappe.throw(
					_("Row {0}: a budget for {1} / {2} already exists in {3} for {4}. Use a Budget Revision instead.").format(
						row.idx, row.cost_center, row.gl_account, other[0][0], self.fiscal_year
					)
				)

	# ---- monthly distribution ---------------------------------------------------------------------------------

	def fiscal_months(self):
		start = frappe.db.get_value("Fiscal Year", self.fiscal_year, "year_start_date")
		start = get_first_day(getdate(start))
		return [add_months(start, i) for i in range(12)]

	def build_monthly_distribution(self):
		"""Equal split is generated; Percentage / Amount rows are recalculated and must add up to the annual budget."""
		months = self.fiscal_months()
		existing = {}
		for row in self.get("monthly_distribution") or []:
			existing.setdefault((row.cost_center, row.gl_account), []).append(row)

		keep = []
		wanted = {(r.cost_center, r.gl_account) for r in self.items}
		for item in self.items:
			key = (item.cost_center, item.gl_account)
			annual = flt(item.budget_amount)
			rows = existing.get(key, [])
			method = item.distribution_method or "Equal"
			if method == "Equal" or not rows:
				rows = self._equal_rows(item, months)
			elif method == "Percentage":
				pct = sum(flt(r.percentage) for r in rows)
				if abs(pct - 100) > 0.01:
					frappe.throw(
						_("{0} / {1}: monthly percentages add up to {2}%, they must add up to 100%.").format(
							item.cost_center, item.gl_account, flt(pct, 2)
						)
					)
				self._apply(rows, annual, by="percentage")
			else:  # Amount
				total = sum(flt(r.amount) for r in rows)
				if abs(total - annual) > 0.01:
					frappe.throw(
						_("{0} / {1}: monthly amounts add up to {2}, they must equal the annual budget {3}.").format(
							item.cost_center, item.gl_account, flt(total, 2), flt(annual, 2)
						)
					)
				self._apply(rows, annual, by="amount")
			keep.extend(rows)

		self.set("monthly_distribution", [])
		for row in keep:
			if (row.cost_center, row.gl_account) in wanted:
				self.append(
					"monthly_distribution",
					{
						"cost_center": row.cost_center,
						"gl_account": row.gl_account,
						"month_start": row.month_start,
						"percentage": row.percentage,
						"amount": row.amount,
					},
				)

	def _equal_rows(self, item, months):
		annual = flt(item.budget_amount)
		precision = frappe.get_precision("Budget Monthly Distribution", "amount") or 2
		share = flt(annual / 12, precision)
		rows, allocated = [], 0.0
		for i, month in enumerate(months):
			amount = share if i < 11 else flt(annual - allocated, precision)
			allocated += amount
			rows.append(
				frappe._dict(
					cost_center=item.cost_center,
					gl_account=item.gl_account,
					month_start=month,
					amount=amount,
					percentage=flt(amount / annual * 100, 4) if annual else 0,
				)
			)
		return rows

	@staticmethod
	def _apply(rows, annual, by):
		for r in rows:
			if by == "percentage":
				r.amount = flt(annual * flt(r.percentage) / 100)
			else:
				r.percentage = flt(flt(r.amount) / annual * 100, 4) if annual else 0


@frappe.whitelist()
def get_fiscal_months(fiscal_year):
	start = get_first_day(getdate(frappe.db.get_value("Fiscal Year", fiscal_year, "year_start_date")))
	return [str(add_months(start, i)) for i in range(12)]
