import frappe


def execute():
	"""Asset Movement Item > Target Cost Center must not be a fetch_from field: fetch_from overwrote a cost center
	chosen by hand (or blanked it when the location had none) and made the transfer fail. The form script
	(public/js/gdl_asset_movement.js) and utils/asset_cost_center.py fill it from the Location instead.

	asset_location_cost_center already ran on sites that took the first version, so it cannot be fixed there."""
	name = "Asset Movement Item-custom_target_cost_center"
	if frappe.db.exists("Custom Field", name):
		frappe.db.set_value("Custom Field", name, {"fetch_from": "", "fetch_if_empty": 0})
		frappe.clear_cache(doctype="Asset Movement Item")
