from frappe.custom.doctype.property_setter.property_setter import make_property_setter

# The warehouse and row cost center fields of a Stock Entry are checked by utils/stock_access.py: Frappe would
# apply the user's permission to every one of them, which hides a transfer from the users of its receiving side.
FIELDS = {
	"Stock Entry": ("from_warehouse", "to_warehouse", "cost_center"),
	"Stock Entry Detail": ("s_warehouse", "t_warehouse", "cost_center"),
}


def execute():
	for doctype, fieldnames in FIELDS.items():
		for fieldname in fieldnames:
			make_property_setter(doctype, fieldname, "ignore_user_permissions", 1, "Check")
