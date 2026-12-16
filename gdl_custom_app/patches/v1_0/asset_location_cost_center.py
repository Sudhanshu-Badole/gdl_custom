import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
	"""A Location knows its cost center, and an Asset Movement takes its Target Cost Center from the target location.
	Locations that have no cost center yet take the one on their own warehouse ("<Location> - WH"), else are matched by name to a cost center of the company (e.g. Dochula ->
	"DOC - Dochula - GDL"); only an unambiguous match is used, the rest are left for the client to set."""
	create_custom_fields(
		{
			"Location": [
				{
					"fieldname": "custom_cost_center",
					"fieldtype": "Link",
					"label": "Cost Center",
					"options": "Cost Center",
					"link_filters": '[["Cost Center","is_group","=",0],["Cost Center","disabled","=",0]]',
					"insert_after": "location_name",
					"description": "Assets moved to this location take this cost center.",
				}
			],
			"Asset Movement Item": [
				{
					"fieldname": "custom_target_cost_center",
					"fieldtype": "Link",
					"label": "Target Cost Center",
					"options": "Cost Center",
					# filled by the form script and validate(), never by fetch_from, which would overwrite a chosen value
					"fetch_from": "",
					"mandatory_depends_on": "eval:parent.purpose=='Transfer'",
					"no_copy": 1,
					"insert_after": "custom_cost_center_column",
				}
			],
		},
		update=True,
	)

	for location in frappe.get_all("Location", {"custom_cost_center": ["is", "not set"]}, pluck="name"):
		# the location's own warehouse ("<Location> - WH") already carries its cost center
		main = frappe.get_all(
			"Warehouse",
			{"custom_location": location, "is_group": 0, "warehouse_name": f"{location} - WH", "custom_cost_center": ["is", "set"]},
			pluck="custom_cost_center",
		)
		if len(main) == 1:
			frappe.db.set_value("Location", location, "custom_cost_center", main[0], update_modified=False)
			continue
		matches = frappe.get_all(
			"Cost Center",
			filters={"is_group": 0, "disabled": 0, "cost_center_name": ["like", f"%{location}%"]},
			pluck="name",
		)
		if len(matches) == 1:
			frappe.db.set_value("Location", location, "custom_cost_center", matches[0], update_modified=False)
	frappe.clear_cache(doctype="Location")
	frappe.clear_cache(doctype="Asset Movement Item")
