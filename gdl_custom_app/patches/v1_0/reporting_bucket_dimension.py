import frappe
from erpnext.accounts.doctype.accounting_dimension.accounting_dimension import (
	make_dimension_in_accounting_doctypes,
)

BUCKETS = ["Cash Management", "Tactical Trade", "Yield Generation", "Internal Transfer", "Liquidation"]

# the old Select options on Purchase Order / Sales Order -> the new bucket
OLD_TO_NEW = {
	"Cash Mgmt": "Cash Management",
	"Tactical Trade – Puts": "Tactical Trade",
	"Yield Generation – Call": "Yield Generation",
}
OLD_FIELDS = ("Purchase Order-custom_reporting_bucket", "Sales Order-custom_reporting_bucket")


def execute():
	"""Reporting Bucket becomes an Accounting Dimension (field `reporting_bucket` on every transaction and GL Entry),
	replacing the Select custom_reporting_bucket of Purchase / Sales Order, which affected no GL."""
	for bucket in BUCKETS:
		if not frappe.db.exists("Reporting Bucket", bucket):
			frappe.get_doc({"doctype": "Reporting Bucket", "bucket_name": bucket}).insert(ignore_permissions=True)

	if not frappe.db.exists("Accounting Dimension", "Reporting Bucket"):
		frappe.get_doc(
			{"doctype": "Accounting Dimension", "document_type": "Reporting Bucket", "label": "Reporting Bucket"}
		).insert(ignore_permissions=True)
		frappe.db.commit()

	# the dimension's fields are normally added by a background job; do it here so the data move below can follow
	dimension = frappe.get_doc("Accounting Dimension", "Reporting Bucket")
	if not frappe.db.has_column("Purchase Order", dimension.fieldname):
		make_dimension_in_accounting_doctypes(dimension)
		frappe.db.commit()

	for doctype, old in (("Purchase Order", "custom_reporting_bucket"), ("Sales Order", "custom_reporting_bucket")):
		if not frappe.db.has_column(doctype, old):
			continue
		for old_value, new_value in OLD_TO_NEW.items():
			frappe.db.sql(
				f"update `tab{doctype}` set reporting_bucket=%s where {old}=%s and ifnull(reporting_bucket,'')=''",
				(new_value, old_value),
			)
	for name in OLD_FIELDS:
		if frappe.db.exists("Custom Field", name):
			frappe.delete_doc("Custom Field", name, force=True, ignore_permissions=True)
	frappe.clear_cache()
