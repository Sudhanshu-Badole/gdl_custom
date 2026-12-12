import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

SALES_INVOICE_RATE_FIELDS = (
	"rate",
	"price_list_rate",
	"base_rate",
	"base_price_list_rate",
	"net_rate",
	"base_net_rate",
	"rate_with_margin",
	"base_rate_with_margin",
)

# receipt type -> the GDL Setting field that held its income account until it moved onto the type
LEGACY_ACCOUNT_FIELD = {
	"Mining": "mining_income_account",
	"Premium Received": "premium_income_account",
	"Put Exercised": "put_exercised_account",
}


def execute():
	"""BTC entry types: a revenue account on the Stock Entry Type (shown on the Stock Entry), seeded from GDL Setting;
	Sales Invoice rates to 4 decimals (electricity). Quantities are already 8 decimals (btc_qty_precision)."""
	create_custom_fields(
		{
			"Stock Entry Type": [
				{
					"fieldname": "custom_revenue_account",
					"fieldtype": "Link",
					"label": "Revenue Account",
					"options": "Account",
					"insert_after": "purpose",
					"depends_on": "eval:doc.purpose=='Material Receipt'",
					"link_filters": '[["Account","is_group","=",0],["Account","root_type","=","Income"]]',
					"description": "BTC receipts of this type post their revenue here.",
				}
			],
			"Stock Entry": [
				{
					"fieldname": "custom_revenue_account",
					"fieldtype": "Link",
					"label": "Revenue Account",
					"options": "Account",
					"fetch_from": "stock_entry_type.custom_revenue_account",
					"read_only": 1,
					"no_copy": 1,
					"insert_after": "stock_entry_type",
					"depends_on": "eval:doc.custom_revenue_account",
				}
			],
		}
	)

	settings = frappe.get_single("GDL Setting")
	for name, field in LEGACY_ACCOUNT_FIELD.items():
		account = settings.get(field)
		for entry_type in (name, f"BTC {name}"):
			if account and frappe.db.exists("Stock Entry Type", entry_type):
				if not frappe.db.get_value("Stock Entry Type", entry_type, "custom_revenue_account"):
					frappe.db.set_value("Stock Entry Type", entry_type, "custom_revenue_account", account)

	for fieldname in SALES_INVOICE_RATE_FIELDS:
		make_property_setter(
			"Sales Invoice Item", fieldname, "precision", "4", "Select", validate_fields_for_doctype=False
		)
	for doctype in ("Stock Entry Type", "Stock Entry", "Sales Invoice Item"):
		frappe.clear_cache(doctype=doctype)
