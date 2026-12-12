"""Partner (Inventory Dimension on Supplier) on BTC stock rows.

A Partner is a supplier whose Alias is "BTC" (keeps the normal supplier list out of the picker). A Premium Received
row must name the partner the premium came from."""

import frappe
from frappe import _

PARTNER_ALIAS = "BTC"
PARTNER_FIELDS = ("partner", "to_partner")


def partner_filters():
	return {"alias": PARTNER_ALIAS, "disabled": 0}


@frappe.whitelist()
def partner_query(doctype, txt, searchfield, start, page_len, filters):
	"""Link query for the Partner fields: suppliers with Alias BTC."""
	return frappe.db.sql(
		"""select name, supplier_name from `tabSupplier`
		where alias = %(alias)s and disabled = 0 and (name like %(txt)s or supplier_name like %(txt)s)
		order by name limit %(start)s, %(page_len)s""",
		{"alias": PARTNER_ALIAS, "txt": f"%{txt}%", "start": int(start), "page_len": int(page_len)},
	)


def validate(doc, method=None):
	"""Stock Entry validate."""
	if not doc.meta.has_field("items"):
		return
	settings = frappe.get_cached_doc("GDL Setting")
	premium = doc.get("stock_entry_type") in ("Premium Received", "BTC Premium Received")

	for row in doc.get("items") or []:
		for fieldname in PARTNER_FIELDS:
			partner = row.get(fieldname)
			if partner and frappe.db.get_value("Supplier", partner, "alias") != PARTNER_ALIAS:
				frappe.throw(
					_("Row #{0}: Partner {1} must be a supplier with Alias {2}.").format(
						row.idx, frappe.bold(partner), PARTNER_ALIAS
					)
				)

		is_btc = settings.enable_btc_rules and settings.btc_item and row.item_code == settings.btc_item
		if premium and is_btc and not row.get("to_partner") and not row.get("partner"):
			frappe.throw(_("Row #{0}: Partner is mandatory on a Premium Received.").format(row.idx))
