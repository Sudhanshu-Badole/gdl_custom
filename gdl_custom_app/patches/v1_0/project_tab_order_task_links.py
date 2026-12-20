import json

import frappe

from gdl_custom_app.gdl_project.setup import execute as project_setup

# tab blocks of the Project form, in the order they now appear
BLOCKS = (
	("custom_budget_tab", "custom_budget_html"),
	("custom_boq_tab", "custom_boq_html"),
	("custom_planning_tab", "custom_planning_html", "custom_progress_section", "custom_progress_history"),
	("custom_issues_tab", "custom_issues_html"),
)


def execute():
	"""Project tabs in the order Budget & Cost, BOQ, Planning & Progress, Issues & Risks, and the BOQ and Milestone
	links on the Task."""
	project_setup()
	ps = frappe.db.get_value(
		"Property Setter", {"doc_type": "Project", "property": "field_order"}, ["name", "value"], as_dict=True
	)
	if not ps:
		return
	order = json.loads(ps.value)
	flat = [f for block in BLOCKS for f in block]
	if not all(f in order for f in flat):
		return
	start = min(order.index(f) for f in flat)
	rest = [f for f in order if f not in flat]
	anchor = order[start - 1] if start else None
	at = rest.index(anchor) + 1 if anchor in rest else 0
	rest[at:at] = flat
	frappe.db.set_value("Property Setter", ps.name, "value", json.dumps(rest))
	frappe.clear_cache(doctype="Project")
