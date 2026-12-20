from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
	"""Next promotion date: years for promotion on the Employee Grade, last and next promotion date on the Employee."""
	create_custom_fields(
		{
			"Employee Grade": [
				{
					"fieldname": "custom_years_for_promotion",
					"label": "Years for Promotion",
					"fieldtype": "Float",
					"insert_after": "default_salary_structure",
					"description": "Years of service in this grade before the next promotion. Leave empty for none.",
				}
			],
			"Employee": [
				{
					"fieldname": "custom_promotion_section",
					"label": "Promotion",
					"fieldtype": "Section Break",
					"insert_after": "grade",
				},
				{
					"fieldname": "custom_last_promotion_date",
					"label": "Last Promotion Date",
					"fieldtype": "Date",
					"insert_after": "custom_promotion_section",
					"description": "Empty until the first promotion: the Date of Joining is used.",
				},
				{
					"fieldname": "custom_promotion_column",
					"fieldtype": "Column Break",
					"insert_after": "custom_last_promotion_date",
				},
				{
					"fieldname": "custom_next_promotion_date",
					"label": "Next Promotion Date",
					"fieldtype": "Date",
					"insert_after": "custom_promotion_column",
					"in_standard_filter": 1,
					"description": "Worked out from the grade's Years for Promotion. HR can change it. HR is reminded "
					"three months before.",
				},
				{
					"fieldname": "custom_promotion_reminder_for",
					"label": "Promotion Reminder Sent For",
					"fieldtype": "Date",
					"insert_after": "custom_next_promotion_date",
					"hidden": 1,
					"read_only": 1,
					"no_copy": 1,
				},
			],
		},
		update=True,
	)
