"""Asset Movement (purpose Transfer): the asset's cost center moves with it.

Asset Movement Item carries the asset's current cost center (source, read-only) and the one it moves to (target,
mandatory on a Transfer; filled from the target location's cost center). On submit the Asset's cost center becomes the target, so all later depreciation posts to
it. Depreciation due up to the transfer date that has not been posted yet is posted first, in the old cost center.
When GDL Setting "Move Asset Balances on Transfer" is ticked, a Journal Entry also moves what the asset already
carries - its cost (gross value) and its accumulated depreciation - from the old cost center to the new one, so the
old cost center no longer shows an asset that has left it. Depreciation already posted stays where it was posted.

Cancelling the movement cancels that Journal Entry and restores the cost center the asset had before. A movement
cannot be cancelled while a later transfer of the same asset is still submitted.
"""

import frappe
from erpnext.assets.doctype.asset.asset import get_asset_value_after_depreciation
from erpnext.assets.doctype.asset_category.asset_category import get_asset_category_account
from frappe import _
from frappe.utils import flt, getdate

LIVE_STATUSES = ("Submitted", "Partially Depreciated", "Fully Depreciated")


def _is_transfer(doc):
	return doc.get("purpose") == "Transfer"


def validate(doc, method=None):
	if not _is_transfer(doc):
		return

	for row in doc.assets:
		current = frappe.db.get_value("Asset", row.asset, "cost_center")
		row.custom_source_cost_center = current

		if not row.custom_target_cost_center and row.get("target_location"):
			row.custom_target_cost_center = frappe.db.get_value("Location", row.target_location, "custom_cost_center")
		if not row.custom_target_cost_center:
			frappe.throw(
				_("Row #{0}: Target Cost Center is mandatory to transfer Asset {1}.").format(row.idx, row.asset)
			)
		if row.custom_target_cost_center == current:
			frappe.throw(
				_("Row #{0}: Asset {1} is already in Cost Center {2}.").format(
					row.idx, row.asset, frappe.bold(current)
				)
			)

		cost_center = frappe.db.get_value(
			"Cost Center", row.custom_target_cost_center, ["company", "is_group", "disabled"], as_dict=True
		)
		if cost_center.company != doc.company or cost_center.is_group or cost_center.disabled:
			frappe.throw(
				_("Row #{0}: Cost Center {1} must be an enabled, non-group cost center of {2}.").format(
					row.idx, row.custom_target_cost_center, doc.company
				)
			)


def on_submit(doc, method=None):
	if not _is_transfer(doc):
		return

	for row in doc.assets:
		_check_current_cost_center(row)
		_post_due_depreciation(row, doc.transaction_date)
		je_name = None
		if frappe.db.get_single_value("GDL Setting", "move_asset_balances_on_transfer"):
			je_name = _post_balance_entry(doc, row)
			if je_name:
				row.db_set("custom_cost_center_journal_entry", je_name, update_modified=False)
		_set_asset_cost_center(row.asset, row.custom_target_cost_center, _("Cost Center changed from {0} to {1} by {2}").format(
			row.custom_source_cost_center, row.custom_target_cost_center, doc.name
		))


def before_cancel(doc, method=None):
	if not _is_transfer(doc):
		return
	for row in doc.assets:
		later = frappe.db.sql(
			"""select asm.name from `tabAsset Movement Item` item
			join `tabAsset Movement` asm on asm.name = item.parent
			where item.asset=%s and asm.docstatus=1 and asm.purpose='Transfer' and asm.name != %s
				and ifnull(item.custom_target_cost_center, '') != ''
				and (asm.transaction_date, asm.creation) > (%s, %s)""",
			(row.asset, doc.name, doc.transaction_date, doc.creation),
		)
		if later:
			frappe.throw(
				_("Cannot cancel: Asset {0} has been transferred again in {1}. Cancel that movement first.").format(
					row.asset, later[0][0]
				)
			)


def on_cancel(doc, method=None):
	if not _is_transfer(doc):
		return
	for row in doc.assets:
		if row.custom_cost_center_journal_entry:
			je = frappe.get_doc("Journal Entry", row.custom_cost_center_journal_entry)
			if je.docstatus == 1:
				je.cancel()
		_set_asset_cost_center(row.asset, row.custom_source_cost_center, _("Cost Center restored to {0} on cancelling {1}").format(
			row.custom_source_cost_center, doc.name
		))


def _post_due_depreciation(row, transfer_date):
	"""Post the depreciation scheduled up to the transfer date that is still unposted, while the asset is still in
	its old cost center, so that cost center carries the expense for the period the asset was in it."""
	from erpnext.assets.doctype.asset.depreciation import make_depreciation_entry

	if not frappe.db.get_value("Asset", row.asset, "calculate_depreciation"):
		return

	due = frappe.db.sql(
		"""select distinct ads.name from `tabAsset Depreciation Schedule` ads
		join `tabDepreciation Schedule` ds on ds.parent = ads.name
		where ads.asset = %s and ads.docstatus = 1 and ifnull(ds.journal_entry, '') = '' and ds.schedule_date <= %s""",
		(row.asset, getdate(transfer_date)),
		pluck=True,
	)
	for schedule in due:
		make_depreciation_entry(schedule, getdate(transfer_date))
	if due:
		frappe.msgprint(
			_("Depreciation of Asset {0} up to {1} was posted in Cost Center {2} before the transfer.").format(
				row.asset, frappe.format(getdate(transfer_date), {"fieldtype": "Date"}), row.custom_source_cost_center
			),
			alert=True,
		)


def _check_current_cost_center(row):
	current = frappe.db.get_value("Asset", row.asset, "cost_center")
	if current != row.custom_source_cost_center:
		frappe.throw(
			_("Row #{0}: Asset {1} is in Cost Center {2}, not {3}. Reload the movement.").format(
				row.idx, row.asset, current, row.custom_source_cost_center
			)
		)


def _set_asset_cost_center(asset, cost_center, message):
	from erpnext.assets.doctype.asset_activity.asset_activity import add_asset_activity

	frappe.db.set_value("Asset", asset, "cost_center", cost_center)
	add_asset_activity(asset, message)


def _post_balance_entry(doc, row):
	"""Journal Entry moving the asset's cost and accumulated depreciation to the target cost center."""
	asset = frappe.get_doc("Asset", row.asset)
	if asset.status not in LIVE_STATUSES:
		return None

	gross = flt(asset.total_asset_cost or asset.net_purchase_amount)
	accumulated = max(gross - flt(get_asset_value_after_depreciation(asset.name)), 0) if asset.calculate_depreciation else 0
	if not gross and not accumulated:
		return None

	fixed_asset_account = get_asset_category_account("fixed_asset_account", asset=asset.name)
	accumulated_account = get_asset_category_account("accumulated_depreciation_account", asset=asset.name)
	source, target = row.custom_source_cost_center, row.custom_target_cost_center

	# cost: Dr target / Cr source; accumulated depreciation (a credit balance): Dr source / Cr target
	lines = [(fixed_asset_account, target, gross, 0), (fixed_asset_account, source, 0, gross)]
	if accumulated:
		lines += [(accumulated_account, source, accumulated, 0), (accumulated_account, target, 0, accumulated)]

	je = frappe.new_doc("Journal Entry")
	je.update(
		{
			"voucher_type": "Journal Entry",
			"company": doc.company,
			"posting_date": getdate(doc.transaction_date),
			"user_remark": _("Asset {0} transferred from cost center {1} to {2} ({3})").format(
				asset.name, source, target, doc.name
			),
		}
	)
	for account, cost_center, debit, credit in lines:
		je.append(
			"accounts",
			{
				"account": account,
				"cost_center": cost_center,
				"debit_in_account_currency": debit,
				"credit_in_account_currency": credit,
			},
		)
	je.insert()
	je.submit()
	return je.name
