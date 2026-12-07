from frappe import _


def get_data():
	# custom_project_boq is on the item rows; Frappe resolves the filter to the child table
	return {
		"fieldname": "custom_project_boq",
		"transactions": [
			{"label": _("Procurement"), "items": ["Material Request", "Purchase Order", "Purchase Receipt"]},
			{"label": _("Billing"), "items": ["Purchase Invoice"]},
			{"label": _("Assets"), "items": ["Project Capitalization", "Asset"]},
		],
		"non_standard_fieldnames": {"Project Capitalization": "project_boq"},
	}
