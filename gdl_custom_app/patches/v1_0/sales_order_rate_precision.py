from frappe.custom.doctype.property_setter.property_setter import make_property_setter
import frappe

RATE_FIELDS = (
	"rate",
	"price_list_rate",
	"base_rate",
	"base_price_list_rate",
	"net_rate",
	"base_net_rate",
	"rate_with_margin",
	"base_rate_with_margin",
)
# Sales Invoice Item already has 4 decimals (btc_entry_type_setup); the documents it is made from follow it
DOCTYPES = ("Sales Order Item", "Delivery Note Item")


def execute():
	"""Sales Order and Delivery Note item rates to 4 decimals, so a rate such as 10.3125 is not cut to 10.31 on the way
	to the invoice."""
	for doctype in DOCTYPES:
		meta = frappe.get_meta(doctype)
		for fieldname in RATE_FIELDS:
			if meta.has_field(fieldname):
				make_property_setter(doctype, fieldname, "precision", "4", "Select", validate_fields_for_doctype=False)
		frappe.clear_cache(doctype=doctype)
