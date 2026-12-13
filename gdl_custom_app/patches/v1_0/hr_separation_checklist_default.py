import frappe

from gdl_custom_app.gdl_hr.separation import fill_clearance_checklist


def execute():
	"""Draft Employee Separations opened directly from the list have no checklist: give them the GDL clearance one."""
	for name in frappe.get_all("Employee Separation", filters={"docstatus": 0}, pluck="name"):
		if frappe.db.count("Employee Boarding Activity", {"parent": name, "parenttype": "Employee Separation"}):
			continue
		doc = frappe.get_doc("Employee Separation", name)
		fill_clearance_checklist(doc)
		if doc.get("activities"):
			doc.flags.ignore_permissions = True
			doc.save()
	frappe.db.commit()
