import frappe

from gdl_custom_app.gdl_project.setup import execute as project_setup

OLD_STAGES = ("Draft", "Proposed", "Approved")


def execute():
	"""GDL Project: projects are created straight in Planning (no draft / propose / approve steps) and the Project
	Template carries the GDL defaults. Projects still in one of the removed stages move to Planning."""
	if not frappe.get_meta("Project").has_field("custom_project_stage"):
		return
	project_setup()
	for name in frappe.get_all("Project", filters={"custom_project_stage": ["in", OLD_STAGES]}, pluck="name"):
		frappe.db.set_value("Project", name, "custom_project_stage", "Planning", update_modified=False)
	frappe.db.commit()
