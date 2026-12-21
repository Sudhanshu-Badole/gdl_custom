import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.custom.doctype.property_setter.property_setter import make_property_setter


def execute():
	"""The exit interview is a survey: no Method and no Interviewers."""
	if frappe.db.exists("Custom Field", "Exit Interview-custom_method"):
		frappe.db.set_value("Custom Field", "Exit Interview-custom_method", "hidden", 1)
	make_property_setter("Exit Interview", "interviewers", "mandatory_depends_on", "", "Code")
	make_property_setter("Exit Interview", "interviewers", "hidden", 1, "Check")
	frappe.clear_cache(doctype="Exit Interview")
