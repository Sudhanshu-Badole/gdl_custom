import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter


def execute():
	"""Exit Interview: Final Decision is always 'Exit Confirmed' and read only."""
	make_property_setter("Exit Interview", "employee_status", "default", "Exit Confirmed", "Text")
	make_property_setter("Exit Interview", "employee_status", "read_only", 1, "Check")
	frappe.db.sql(
		"update `tabExit Interview` set employee_status = 'Exit Confirmed' where ifnull(employee_status, '') = ''"
	)
	frappe.clear_cache(doctype="Exit Interview")
