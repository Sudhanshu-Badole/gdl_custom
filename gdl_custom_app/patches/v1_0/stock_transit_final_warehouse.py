from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
	"""Stock Entry: Final Target Warehouse of a transfer that goes through Transit."""
	create_custom_fields(
		{
			"Stock Entry": [
				{
					"fieldname": "custom_final_target_warehouse",
					"label": "Final Target Warehouse",
					"fieldtype": "Link",
					"options": "Warehouse",
					"insert_after": "add_to_transit",
					"no_copy": 1,
					"ignore_user_permissions": 1,
					"description": "The warehouse the stock is finally going to. Its users are told when the stock "
					"reaches the Transit warehouse.",
				}
			]
		},
		update=True,
	)
