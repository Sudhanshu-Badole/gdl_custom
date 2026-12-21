from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
	"""Employee Separation clearance: a Cleared tick per activity instead of a Task per activity."""
	create_custom_fields(
		{
			"Employee Boarding Activity": [
				{"fieldname": "custom_cleared", "label": "Cleared", "fieldtype": "Check", "insert_after": "activity_name", "in_list_view": 1, "description": "HR ticks the item once it is cleared."},
				{"fieldname": "custom_cleared_by", "label": "Cleared By", "fieldtype": "Data", "read_only": 1, "insert_after": "custom_cleared"},
				{"fieldname": "custom_cleared_on", "label": "Cleared On", "fieldtype": "Date", "read_only": 1, "insert_after": "custom_cleared_by"},
			]
		},
		update=True,
	)
