import frappe


def execute():
	"""BOQ Segregation gets its allowed Item Groups. Civil and Electrical start with the Projects item groups of the
	client's item tree when those exist; GDL can change them on the segregation."""
	frappe.reload_doc("gdl_project", "doctype", "boq_segregation_item_group")
	frappe.reload_doc("gdl_project", "doctype", "boq_segregation")
	for segregation, group in (("Civil", "Civil Items"), ("Electrical", "Electrical Items")):
		if not (frappe.db.exists("BOQ Segregation", segregation) and frappe.db.exists("Item Group", group)):
			continue
		doc = frappe.get_doc("BOQ Segregation", segregation)
		if not doc.item_groups:
			doc.append("item_groups", {"item_group": group})
			doc.save(ignore_permissions=True)
