import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
	"""Asset Movement Item: source/target cost center and the Journal Entry that moved the asset's balances."""
	create_custom_fields(
		{
			"Asset Movement Item": [
				{
					"fieldname": "custom_cost_center_section",
					"fieldtype": "Section Break",
					"label": "Cost Center Transfer",
					"insert_after": "to_employee",
					"depends_on": "eval:parent.purpose=='Transfer'",
				},
				{
					"fieldname": "custom_source_cost_center",
					"fieldtype": "Link",
					"label": "Current Cost Center",
					"options": "Cost Center",
					"fetch_from": "asset.cost_center",
					"read_only": 1,
					"no_copy": 1,
					"insert_after": "custom_cost_center_section",
				},
				{
					"fieldname": "custom_cost_center_column",
					"fieldtype": "Column Break",
					"insert_after": "custom_source_cost_center",
				},
				{
					"fieldname": "custom_target_cost_center",
					"fieldtype": "Link",
					"label": "Target Cost Center",
					"options": "Cost Center",
					"mandatory_depends_on": "eval:parent.purpose=='Transfer'",
					"no_copy": 1,
					"insert_after": "custom_cost_center_column",
				},
				{
					"fieldname": "custom_cost_center_journal_entry",
					"fieldtype": "Link",
					"label": "Cost Center Journal Entry",
					"options": "Journal Entry",
					"read_only": 1,
					"no_copy": 1,
					"insert_after": "custom_target_cost_center",
				},
			]
		}
	)
	frappe.clear_cache(doctype="Asset Movement Item")
