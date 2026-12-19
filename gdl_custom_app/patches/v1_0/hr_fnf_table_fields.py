import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from gdl_custom_app.gdl_hr.setup_phase3 import CUSTOM_FIELDS


def execute():
	"""The Full and Final Statement table fields (Payees, Information Items) were missing on sites where
	hr_fnf_setup ran, so "Prepare Full and Final Statement" failed with AttributeError: custom_payees. Create
	the custom fields again; it is idempotent, and the child doctypes exist by now (post model sync)."""
	frappe.db.commit()
	create_custom_fields(CUSTOM_FIELDS, update=True)
	frappe.clear_cache(doctype="Full and Final Statement")
