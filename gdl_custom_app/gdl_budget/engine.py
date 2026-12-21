"""Centralized budget engine for CAPEX and Inventory (stock) budgets.

Budgets are held per (Company, Fiscal Year, Cost Center, GL Account) on submitted Budget Allocation documents.
Consumption is kept in the Budget Utilization ledger (one row per transaction row):

	Commitment = unreceived / unbilled value of a submitted Purchase Order
	Actual     = value received (Purchase Receipt) or billed without a receipt (Purchase Invoice)

	Available = Effective Budget - Actual - Outstanding Commitment

A purchase is never both Commitment and Actual: when a receipt is submitted the Purchase Order commitment is
re-synced from the PO's received/billed quantities, so it drops by the received share. Standard GL / Stock Ledger
postings are never touched.
"""

import frappe
from frappe import _
from frappe.utils import add_months, cint, flt, get_first_day, getdate

from erpnext.accounts.utils import get_fiscal_year

MODE_IGNORE = "Ignore"

# Closed Purchase Orders no longer carry an outstanding commitment. PO "Close" fires no document event, so
# closed POs are excluded when the ledger is summed instead of being re-synced.
_ACTIVE_JOIN = """
	left join `tabPurchase Order` po
		on u.reference_doctype = 'Purchase Order' and po.name = u.reference_name
"""
_ACTIVE_COND = " and u.is_cancelled = 0 and (po.name is null or po.status != 'Closed')"


# --------------------------------------------------------------------------------------------------------------
# Settings and masters
# --------------------------------------------------------------------------------------------------------------


def get_settings():
	return frappe.get_cached_doc("Budget Control Settings")


def get_company_currency(company):
	return frappe.get_cached_value("Company", company, "default_currency")


def fiscal_year_for(date, company):
	return get_fiscal_year(getdate(date), company=company)[0]


def month_start(date):
	return get_first_day(getdate(date))


def get_descendants(cost_center):
	"""The cost center and everything beneath it (a leaf returns just itself)."""
	lft, rgt = frappe.db.get_value("Cost Center", cost_center, ["lft", "rgt"]) or (None, None)
	if lft is None:
		return [cost_center]
	return frappe.get_all("Cost Center", filters={"lft": [">=", lft], "rgt": ["<=", rgt]}, pluck="name") or [cost_center]


def get_ancestors(cost_center):
	lft, rgt = frappe.db.get_value("Cost Center", cost_center, ["lft", "rgt"]) or (None, None)
	if lft is None:
		return []
	return frappe.get_all(
		"Cost Center", filters={"lft": ["<", lft], "rgt": [">", rgt]}, order_by="lft desc", pluck="name"
	)


# --------------------------------------------------------------------------------------------------------------
# GL resolution
# --------------------------------------------------------------------------------------------------------------


def _mapping_category(company, account):
	if not account:
		return None
	return frappe.db.get_value(
		"Budget GL Mapping", {"company": company, "gl_account": account, "enabled": 1}, "budget_category"
	)


def _item_group_gl(company, item_group):
	"""GL mapped to the item group, or to the nearest mapped parent group."""
	if not item_group:
		return None
	lft, rgt = frappe.db.get_value("Item Group", item_group, ["lft", "rgt"]) or (None, None)
	chain = [item_group]
	if lft is not None:
		chain = frappe.get_all(
			"Item Group", filters={"lft": ["<=", lft], "rgt": [">=", rgt]}, order_by="lft desc", pluck="name"
		)
	rows = frappe.db.sql(
		"""select c.item_group, m.gl_account, m.budget_category
		from `tabBudget Item Group Map` c
		join `tabBudget GL Mapping` m on m.name = c.parent
		where m.company = %s and m.enabled = 1 and c.item_group in %s""",
		(company, tuple(chain)),
		as_dict=True,
	)
	by_group = {r.item_group: r for r in rows}
	for group in chain:
		if group in by_group:
			return by_group[group].gl_account, by_group[group].budget_category
	return None


def resolve_gl(row, company):
	"""Return (gl_account, budget_category) the row is charged to, or None when it is not budgeted here.

	A fixed asset is charged to the *intended final asset GL* of its Asset Category, never to the CWIP account a
	receipt may post to, so the later CWIP -> asset capitalization cannot consume the budget a second time."""
	item_code = row.get("item_code")
	item = None
	if item_code:
		item = frappe.get_cached_value(
			"Item", item_code, ["is_fixed_asset", "asset_category", "item_group"], as_dict=True
		)

	if item and item.is_fixed_asset and item.asset_category:
		try:
			from erpnext.assets.doctype.asset_category.asset_category import get_asset_category_account

			account = get_asset_category_account(
				"fixed_asset_account", asset_category=item.asset_category, company=company
			)
		except Exception:
			account = None
		category = _mapping_category(company, account)
		if category:
			return account, category

	hit = _item_group_gl(company, row.get("item_group") or (item and item.item_group))
	if hit:
		return hit

	account = row.get("expense_account")
	category = _mapping_category(company, account)
	if category:
		return account, category
	return None


def collect_amounts(doc, row_amount):
	"""{(cost_center, gl_account, budget_category): amount} for the budgeted rows of a document."""
	totals = {}
	for row in doc.get("items") or []:
		resolved = resolve_gl(row, doc.company)
		if not resolved:
			continue
		cost_center = row.get("cost_center") or doc.get("cost_center")
		if not cost_center:
			continue
		amount = flt(row_amount(row))
		if not amount:
			continue
		key = (cost_center, resolved[0], resolved[1])
		totals[key] = totals.get(key, 0) + amount
	return totals


# --------------------------------------------------------------------------------------------------------------
# Position (approved / committed / actual / available)
# --------------------------------------------------------------------------------------------------------------


def _find_item(company, fiscal_year, cost_center, gl_account, lock=False):
	rows = frappe.db.sql(
		f"""select i.name, i.parent, i.cost_center, i.gl_account, i.budget_amount, i.adjustment_amount,
			a.budget_category
		from `tabBudget Allocation Item` i
		join `tabBudget Allocation` a on a.name = i.parent
		where a.docstatus = 1 and a.company = %s and a.fiscal_year = %s
			and i.cost_center = %s and i.gl_account = %s
		limit 1 {"for update" if lock else ""}""",
		(company, fiscal_year, cost_center, gl_account),
		as_dict=True,
	)
	return rows[0] if rows else None


def get_allocation_item(company, fiscal_year, cost_center, gl_account, lock=False):
	"""The allocation item that governs the cost center and the cost centers whose consumption it absorbs.

	With "Group Cost Center Budget" enabled a leaf without a budget of its own falls back to the nearest
	ancestor that has one (which then absorbs the consumption of all its descendants)."""
	item = _find_item(company, fiscal_year, cost_center, gl_account, lock)
	if item:
		return item, get_descendants(item.cost_center)
	if cint(get_settings().group_cost_center_budget):
		for ancestor in get_ancestors(cost_center):
			item = _find_item(company, fiscal_year, ancestor, gl_account, lock)
			if item:
				return item, get_descendants(ancestor)
	return None, [cost_center]


def _utilization(company, fiscal_year, gl_account, cost_centers, upto_month=None, lock=False):
	args = [company, fiscal_year, gl_account, tuple(cost_centers)]
	month_cond = ""
	if upto_month:
		month_cond = " and u.month_start <= %s"
		args.append(upto_month)
	rows = frappe.db.sql(
		f"""select u.entry_type, sum(u.amount) as amount
		from `tabBudget Utilization` u {_ACTIVE_JOIN}
		where u.company = %s and u.fiscal_year = %s and u.gl_account = %s and u.cost_center in %s
			{_ACTIVE_COND} {month_cond}
		group by u.entry_type {"for update" if lock else ""}""",
		args,
		as_dict=True,
	)
	out = {"Commitment": 0.0, "Actual": 0.0}
	for r in rows:
		out[r.entry_type] = flt(r.amount)
	return out


def get_position(company, fiscal_year, cost_center, gl_account, on_date=None, lock=False):
	"""Budget position for one GL x Cost Center. `lock` takes row locks so concurrent submissions serialise."""
	item, scope = get_allocation_item(company, fiscal_year, cost_center, gl_account, lock)
	approved = flt(item.budget_amount) if item else 0.0
	adjustment = flt(item.adjustment_amount) if item else 0.0
	effective = approved + adjustment

	used = _utilization(company, fiscal_year, gl_account, scope, lock=lock)
	actual, commitment = used["Actual"], used["Commitment"]

	month_effective = month_used = None
	if item and on_date:
		upto = month_start(on_date)
		cumulative = (
			frappe.db.sql(
				"""select sum(amount) from `tabBudget Monthly Distribution`
				where parent = %s and cost_center = %s and gl_account = %s and month_start <= %s""",
				(item.parent, item.cost_center, item.gl_account, upto),
			)[0][0]
			or 0
		)
		# Revisions / transfers are spread in proportion to the original monthly distribution
		month_effective = flt(cumulative) * (effective / approved) if approved else 0.0
		m = _utilization(company, fiscal_year, gl_account, scope, upto_month=upto, lock=lock)
		month_used = m["Actual"] + m["Commitment"]

	return frappe._dict(
		item=item,
		scope=scope,
		approved=approved,
		adjustment=adjustment,
		effective=effective,
		actual=actual,
		commitment=commitment,
		available=effective - actual - commitment,
		utilization=((actual + commitment) / effective * 100) if effective else (100.0 if actual + commitment else 0.0),
		month_effective=month_effective,
		month_available=(month_effective - month_used) if month_effective is not None else None,
	)


def refresh_item(company, fiscal_year, cost_center, gl_account):
	"""Write the current consumption back onto the governing (submitted) allocation item."""
	pos = get_position(company, fiscal_year, cost_center, gl_account)
	if not pos.item:
		return
	frappe.db.set_value(
		"Budget Allocation Item",
		pos.item.name,
		{
			"effective_budget": pos.effective,
			"committed_amount": pos.commitment,
			"actual_amount": pos.actual,
			"available_budget": pos.available,
			"utilization_percent": pos.utilization,
		},
		update_modified=False,
	)


# --------------------------------------------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------------------------------------------


def effective_mode(settings, mode):
	if mode == MODE_IGNORE:
		return MODE_IGNORE
	if mode == "Stop" and (settings.budget_exceeded == "Warning" or settings.negative_budget == "Allowed"):
		return "Warning"
	return mode


def _existing_ledger_amount(doctype, name, key):
	if not name:
		return 0.0
	cost_center, gl_account, _category = key
	return flt(
		frappe.db.sql(
			"""select sum(amount) from `tabBudget Utilization`
			where reference_doctype = %s and reference_name = %s and cost_center = %s and gl_account = %s
				and is_cancelled = 0""",
			(doctype, name, cost_center, gl_account),
		)[0][0]
	)


def check_budget(doc, amounts, mode, label, on_date, lock=False):
	"""Validate requested amounts against the available budget; throws on Stop, messages on Warning.

	`amounts` is {(cost_center, gl_account, category): requested amount}. For documents already in the ledger
	only the increase over what they already hold is checked."""
	settings = get_settings()
	if not cint(settings.budget_control) or not amounts:
		return
	mode = effective_mode(settings, mode)
	if mode == MODE_IGNORE:
		return

	company = doc.company
	currency = get_company_currency(company)
	fiscal_year = fiscal_year_for(on_date, company)
	near_limit = flt(settings.near_limit_percent)

	stops, warns = [], []
	for key in sorted(amounts):
		cost_center, gl_account, _category = key
		requested = flt(amounts[key]) - _existing_ledger_amount(doc.doctype, doc.name, key)
		if requested <= 0:
			continue
		pos = get_position(company, fiscal_year, cost_center, gl_account, on_date, lock=lock)

		exceeded = None
		if not pos.item:
			exceeded = _(
				"No approved budget exists for {0} under {1} Cost Center for fiscal year {2}; the requested {3} value is {4} {5}."
			).format(
				frappe.bold(gl_account), frappe.bold(cost_center), fiscal_year, label, currency, f"{requested:,.2f}"
			)
		elif cint(settings.annual_budget_control) and requested > pos.available + 1e-6:
			exceeded = _(
				"Budget Exceeded! The available budget for {0} under {1} Cost Center is {2} {3}, whereas the requested {4} value is {2} {5}."
			).format(
				frappe.bold(gl_account), frappe.bold(cost_center), currency, f"{pos.available:,.2f}", label, f"{requested:,.2f}"
			)
		elif cint(settings.monthly_budget_control) and pos.month_available is not None and requested > pos.month_available + 1e-6:
			exceeded = _(
				"Monthly Budget Exceeded! The cumulative available budget up to {0} for {1} under {2} Cost Center is {3} {4}, whereas the requested {5} value is {3} {6}."
			).format(
				frappe.format(month_start(on_date), "Date"),
				frappe.bold(gl_account),
				frappe.bold(cost_center),
				currency,
				f"{pos.month_available:,.2f}",
				label,
				f"{requested:,.2f}",
			)

		if exceeded:
			(stops if mode == "Stop" else warns).append(exceeded)
			continue

		if pos.effective and near_limit:
			after = (pos.actual + pos.commitment + requested) / pos.effective * 100
			if after >= near_limit:
				warns.append(
					_("Budget for {0} under {1} Cost Center will be {2}% utilized after this {3}.").format(
						frappe.bold(gl_account), frappe.bold(cost_center), f"{after:,.1f}", label
					)
				)

	if warns:
		frappe.msgprint("<br>".join(warns), title=_("Budget Warning"), indicator="orange", alert=not stops)
	if stops:
		frappe.throw("<br><br>".join(stops), title=_("Budget Exceeded"))


PO_FARM_ROLE = "PO FARM"


def is_po_farm_user(po):
	"""The one-time limit is for the farm purchasers: the users with the PO FARM role. Whoever creates a Purchase
	Order without that role (Head Office, Administrator) is not limited."""
	user = po.owner if not po.is_new() and po.get("owner") else frappe.session.user
	return user != "Administrator" and PO_FARM_ROLE in frappe.get_roles(user)


def check_one_time_limit(po):
	"""A Purchase Order of a PO FARM user cannot be above the one-time purchase limit. Users without that role are
	not limited."""
	settings = get_settings()
	if not cint(settings.budget_control) or not cint(settings.enable_one_time_limit):
		return
	limit = flt(settings.one_time_purchase_limit)
	if not limit or effective_mode(settings, settings.purchase_order_validation) == MODE_IGNORE:
		return
	if not is_po_farm_user(po):
		return
	total = sum(flt(row.base_net_amount) for row in po.items)
	if total > limit + 1e-6:
		currency = get_company_currency(po.company)
		frappe.throw(
			_("Purchase Order value is {0} {1}, which exceeds the one-time purchase limit of {0} {2} for your role.").format(
				currency, f"{total:,.2f}", f"{limit:,.2f}"
			),
			title=_("One-time Purchase Limit Exceeded"),
		)


# --------------------------------------------------------------------------------------------------------------
# Ledger
# --------------------------------------------------------------------------------------------------------------


def _ledger_row(doc, row, entry_type, amount, key, posting_date, source_po=None):
	cost_center, gl_account, category = key
	return {
		"doctype": "Budget Utilization",
		"company": doc.company,
		"fiscal_year": fiscal_year_for(posting_date, doc.company),
		"budget_category": category,
		"cost_center": cost_center,
		"gl_account": gl_account,
		"entry_type": entry_type,
		"amount": amount,
		"posting_date": getdate(posting_date),
		"month_start": month_start(posting_date),
		"reference_doctype": doc.doctype,
		"reference_name": doc.name,
		"reference_row": row.name,
		"source_purchase_order": source_po,
		"is_cancelled": 0,
	}


def _touched_keys(filters):
	return {
		(r.company, r.fiscal_year, r.cost_center, r.gl_account)
		for r in frappe.get_all(
			"Budget Utilization",
			filters=filters,
			fields=["company", "fiscal_year", "cost_center", "gl_account"],
		)
	}


def replace_rows(doc, rows):
	"""Idempotently replace the active ledger rows of `doc` (so partial receipts, amendments and returns always
	end in a consistent state) and refresh the allocation items that were touched."""
	filters = {"reference_doctype": doc.doctype, "reference_name": doc.name, "is_cancelled": 0}
	keys = _touched_keys(filters)
	frappe.db.delete("Budget Utilization", filters)
	for values in rows:
		frappe.get_doc(values).insert(ignore_permissions=True)
		keys.add((values["company"], values["fiscal_year"], values["cost_center"], values["gl_account"]))
	for key in keys:
		refresh_item(*key)


def cancel_rows(doc):
	"""Keep the history but take a cancelled document's rows out of every total."""
	filters = {"reference_doctype": doc.doctype, "reference_name": doc.name, "is_cancelled": 0}
	keys = _touched_keys(filters)
	frappe.db.set_value("Budget Utilization", filters, "is_cancelled", 1, update_modified=False)
	for key in keys:
		refresh_item(*key)


def po_row_outstanding_fraction(po_row):
	qty, amount = flt(po_row.qty), flt(po_row.amount)
	received = flt(po_row.received_qty) / qty if qty else 0
	billed = flt(po_row.billed_amt) / amount if amount else 0
	return max(0.0, 1 - max(received, billed))


def sync_purchase_order(po):
	"""Commitment = unreceived (and unbilled) share of each budgeted PO row, in company currency."""
	if isinstance(po, str):
		po = frappe.get_doc("Purchase Order", po)
	if po.docstatus != 1 or po.status in ("Closed", "Cancelled"):
		return cancel_rows(po)

	rows = []
	for item in po.items:
		resolved = resolve_gl(item, po.company)
		cost_center = item.cost_center or po.get("cost_center")
		if not resolved or not cost_center:
			continue
		outstanding = flt(item.base_net_amount) * po_row_outstanding_fraction(item)
		if outstanding <= 0:
			continue
		key = (cost_center, resolved[0], resolved[1])
		rows.append(_ledger_row(po, item, "Commitment", outstanding, key, po.transaction_date))
	replace_rows(po, rows)


def sync_purchase_receipt(pr, cancel=False):
	"""Actual = value received (valuation based, so valuation adjustments are included); then relieve the PO."""
	if cancel or pr.docstatus != 1:
		cancel_rows(pr)
	else:
		rows = []
		for item in pr.items:
			resolved = resolve_gl(item, pr.company)
			cost_center = item.cost_center or pr.get("cost_center")
			if not resolved or not cost_center:
				continue
			amount = flt(item.valuation_rate) * flt(item.stock_qty) or flt(item.base_net_amount)
			if not amount:
				continue
			key = (cost_center, resolved[0], resolved[1])
			rows.append(
				_ledger_row(pr, item, "Actual", amount, key, pr.posting_date, source_po=item.get("purchase_order"))
			)
		replace_rows(pr, rows)
	for po in {i.get("purchase_order") for i in pr.items if i.get("purchase_order")}:
		sync_purchase_order(po)


def sync_purchase_invoice(pi, cancel=False):
	"""Invoices only recognise actual for rows no Purchase Receipt has already accounted for."""
	if cancel or pi.docstatus != 1:
		cancel_rows(pi)
	else:
		rows = []
		for item in pi.items:
			if item.get("pr_detail"):
				continue  # already counted when the receipt was submitted
			resolved = resolve_gl(item, pi.company)
			cost_center = item.cost_center or pi.get("cost_center")
			if not resolved or not cost_center:
				continue
			amount = flt(item.base_net_amount)
			if pi.update_stock and flt(item.valuation_rate) and flt(item.stock_qty):
				amount = flt(item.valuation_rate) * flt(item.stock_qty)
			po_detail = item.get("po_detail")
			if po_detail and not pi.update_stock and not pi.is_return:
				# billed straight from the PO: skip any share a separate receipt already recognised
				po_row = frappe.db.get_value("Purchase Order Item", po_detail, ["qty", "received_qty"], as_dict=True)
				if po_row and flt(po_row.qty):
					amount *= max(0.0, 1 - min(1.0, flt(po_row.received_qty) / flt(po_row.qty)))
			if not amount:
				continue
			key = (cost_center, resolved[0], resolved[1])
			rows.append(
				_ledger_row(pi, item, "Actual", amount, key, pi.posting_date, source_po=item.get("purchase_order"))
			)
		replace_rows(pi, rows)
	for po in {i.get("purchase_order") for i in pi.items if i.get("purchase_order")}:
		sync_purchase_order(po)


# --------------------------------------------------------------------------------------------------------------
# Revisions / transfers adjust the effective budget
# --------------------------------------------------------------------------------------------------------------


def adjust_budget(company, fiscal_year, cost_center, gl_account, delta, lock=True):
	"""Add `delta` to the revision/transfer adjustment of the allocation item (exact cost center match)."""
	item = _find_item(company, fiscal_year, cost_center, gl_account, lock=lock)
	if not item:
		frappe.throw(
			_("No approved Budget Allocation exists for {0} under {1} Cost Center in fiscal year {2}.").format(
				frappe.bold(gl_account), frappe.bold(cost_center), fiscal_year
			)
		)
	frappe.db.set_value(
		"Budget Allocation Item",
		item.name,
		"adjustment_amount",
		flt(item.adjustment_amount) + flt(delta),
		update_modified=False,
	)
	refresh_item(company, fiscal_year, cost_center, gl_account)
	return item
