import frappe


def execute():
	"""No notifications for Employee Nomination."""
	for name in ("Employee Nomination - Submitted", "Employee Nomination - Verified", "Employee Nomination - Returned"):
		if frappe.db.exists("Notification", name):
			frappe.delete_doc("Notification", name, force=True, ignore_permissions=True)
