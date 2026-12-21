from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
	"""Exit Interview: HR can choose which question set the employee gets."""
	create_custom_fields(
		{
			"Exit Interview": [
				{
					"fieldname": "custom_template",
					"label": "Questionnaire Template",
					"fieldtype": "Link",
					"options": "Exit Interview Template",
					"insert_after": "custom_method",
					"description": "The questions sent to the employee when the interview is scheduled. Empty: the "
					"default GDL Exit Interview template.",
				}
			]
		},
		update=True,
	)
