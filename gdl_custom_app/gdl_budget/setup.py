"""Idempotent setup for GDL Budget Management: roles, budget categories, approval workflows, control settings
defaults and (best effort) the CAPEX / Inventory GL mappings from the design specification.
Run from the budget_setup patch; safe to re-run."""

import frappe

ROLES = (
	"Budget Preparer",
	"Budget Reviewer",
	"Budget Approver",
	"Procurement Officer",
	"Finance Officer",
	"Finance Manager",
	"Department Head",
	"PO FARM",  # limited to the one-time purchase limit; users without it can raise larger Purchase Orders
)

CATEGORIES = (
	("CAPEX", "CAPEX", "Procurement and acquisition of fixed assets"),
	("Inventory", "Inventory", "Procurement of inventory and stock items"),
)

CAPEX_GLS = (
	"Land & Land Development",
	"Building-Permanent",
	"Building-Semi-Permanent",
	"Building-Temporary",
	"Compound Wall & Fencings",
	"Road & Culverts",
	"Water Supply & Sanitation",
	"Machine Houses-Containers/Infrastructures",
	"Data Processing Equipment",
	"Furniture & Fixtures",
	"Electrical Equipment",
	"Office Equipment",
	"Electro-Mechanical Items",
	"Motor Vehicles",
	"Curtains & Carpets",
	"Arts & Potraits",
	"Low Value Asset",
	"General Asset",
	"Tools and Plant",
	"Machines",
	"Computer Softwares",
	"Right of Use Assets",
)

# (inventory GL, illustrative item group from the specification)
INVENTORY_GLS = (
	("Stationary at stock", "Stationery"),
	("Electrical Equipment", "Electrical Items"),
	("Vehicle", "Vehicle Spare Parts"),
	("Tools & Plants", "Tools"),
	("Office Equipment", "Office Equipment"),
	("Machines", "Machinery"),
	("Inform. Technology", "IT Equipment"),
	("General Item", "General Items"),
	("Fire Fighting/Safety", "Safety Equipment"),
	("Furniture & Fixtures", "Furniture"),
	("Civil Item", "Civil Materials"),
	("Liveries (Stock)", "Uniforms"),
)

# (state, doc_status, allow_edit role, style)
ALLOCATION_STATES = (
	("Draft", 0, "Budget Preparer", "Warning"),
	("Pending Review", 0, "Budget Reviewer", "Primary"),
	("Pending Approval", 0, "Budget Approver", "Primary"),
	("Approved", 1, "Budget Approver", "Success"),
	("Rejected", 0, "Budget Preparer", "Danger"),
	("Cancelled", 2, "Budget Approver", "Inverse"),
)
ALLOCATION_TRANSITIONS = (
	("Draft", "Submit for Review", "Pending Review", "Budget Preparer"),
	("Pending Review", "Recommend", "Pending Approval", "Budget Reviewer"),
	("Pending Review", "Return to Preparer", "Draft", "Budget Reviewer"),
	("Pending Review", "Reject", "Rejected", "Budget Reviewer"),
	("Pending Approval", "Approve", "Approved", "Budget Approver"),
	("Pending Approval", "Return to Preparer", "Draft", "Budget Approver"),
	("Pending Approval", "Reject", "Rejected", "Budget Approver"),
	("Rejected", "Revise", "Draft", "Budget Preparer"),
	("Approved", "Cancel", "Cancelled", "Budget Approver"),
)

SIMPLE_STATES = (
	("Draft", 0, "Budget Preparer", "Warning"),
	("Pending Approval", 0, "Budget Approver", "Primary"),
	("Approved", 1, "Budget Approver", "Success"),
	("Rejected", 0, "Budget Preparer", "Danger"),
	("Cancelled", 2, "Budget Approver", "Inverse"),
)
SIMPLE_TRANSITIONS = (
	("Draft", "Submit for Approval", "Pending Approval", "Budget Preparer"),
	("Pending Approval", "Approve", "Approved", "Budget Approver"),
	("Pending Approval", "Reject", "Rejected", "Budget Approver"),
	("Rejected", "Revise", "Draft", "Budget Preparer"),
	("Approved", "Cancel", "Cancelled", "Budget Approver"),
)

WORKFLOWS = (
	("Budget Allocation", "Budget Allocation Approval", ALLOCATION_STATES, ALLOCATION_TRANSITIONS),
	("Budget Revision", "Budget Revision Approval", SIMPLE_STATES, SIMPLE_TRANSITIONS),
	("Budget Transfer", "Budget Transfer Approval", SIMPLE_STATES, SIMPLE_TRANSITIONS),
)


def execute():
	create_roles()
	create_categories()
	create_workflows()
	set_settings_defaults()
	return create_gl_mappings()


def create_roles():
	for role in ROLES:
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(ignore_permissions=True)


def create_categories():
	for name, ctype, description in CATEGORIES:
		if not frappe.db.exists("Budget Category", name):
			frappe.get_doc(
				{"doctype": "Budget Category", "category_name": name, "category_type": ctype, "description": description}
			).insert(ignore_permissions=True)


def create_workflows():
	for doctype, name, states, transitions in WORKFLOWS:
		for state, _status, _role, style in states:
			if not frappe.db.exists("Workflow State", state):
				frappe.get_doc({"doctype": "Workflow State", "workflow_state_name": state, "style": style}).insert(
					ignore_permissions=True
				)
		for action in {t[1] for t in transitions}:
			if not frappe.db.exists("Workflow Action Master", action):
				frappe.get_doc({"doctype": "Workflow Action Master", "workflow_action_name": action}).insert(
					ignore_permissions=True
				)

		if frappe.db.exists("Workflow", name):
			wf = frappe.get_doc("Workflow", name)
			wf.set("states", [])
			wf.set("transitions", [])
		else:
			wf = frappe.new_doc("Workflow")
			wf.workflow_name = name
		wf.document_type = doctype
		wf.workflow_state_field = "workflow_state"
		wf.is_active = 1
		wf.send_email_alert = 0
		for state, status, role, _style in states:
			wf.append("states", {"state": state, "doc_status": str(status), "allow_edit": role})
		for state, action, next_state, role in transitions:
			wf.append(
				"transitions",
				{"state": state, "action": action, "next_state": next_state, "allowed": role, "allow_self_approval": 1},
			)
		wf.save(ignore_permissions=True)


def set_settings_defaults():
	"""Make Central Stores exempt from the one-time purchase limit when the cost center exists."""
	settings = frappe.get_doc("Budget Control Settings")
	if not settings.exempt_cost_centers:
		for cc in frappe.get_all("Cost Center", filters={"cost_center_name": "Central Stores", "is_group": 0}, pluck="name"):
			settings.append("exempt_cost_centers", {"cost_center": cc})
	settings.save(ignore_permissions=True)


def _find_account(company, account_name, account_type):
	return frappe.db.get_value(
		"Account",
		{"company": company, "account_name": account_name, "is_group": 0, "disabled": 0, "account_type": account_type},
		"name",
	)


def create_gl_mappings():
	"""Map the specification's CAPEX and Inventory GLs to GDL's chart of accounts by account name.
	Returns the names that could not be matched; those mappings are created by hand in Budget GL Mapping."""
	unmatched = []
	for company in frappe.get_all("Company", pluck="name"):
		for gl in CAPEX_GLS:
			account = _find_account(company, gl, "Fixed Asset")
			if not account:
				unmatched.append((company, "CAPEX", gl))
				continue
			_ensure_mapping(company, "CAPEX", account)
		for gl, item_group in INVENTORY_GLS:
			account = _find_account(company, gl, "Stock")
			if not account:
				unmatched.append((company, "Inventory", gl))
				continue
			mapping = _ensure_mapping(company, "Inventory", account)
			if mapping and frappe.db.exists("Item Group", item_group):
				doc = frappe.get_doc("Budget GL Mapping", mapping)
				if item_group not in [r.item_group for r in doc.item_groups]:
					taken = frappe.db.sql(
						"""select 1 from `tabBudget Item Group Map` c join `tabBudget GL Mapping` m on m.name = c.parent
						where c.item_group = %s and m.company = %s""",
						(item_group, company),
					)
					if not taken:
						doc.append("item_groups", {"item_group": item_group})
						doc.save(ignore_permissions=True)
	for company, category, gl in unmatched:
		print(f"[GDL Budget] No matching account for {category} GL '{gl}' in {company} - map it manually.")
	return unmatched


def _ensure_mapping(company, category, account):
	existing = frappe.db.get_value("Budget GL Mapping", {"company": company, "gl_account": account})
	if existing:
		return existing
	doc = frappe.get_doc(
		{"doctype": "Budget GL Mapping", "company": company, "budget_category": category, "gl_account": account, "enabled": 1}
	)
	doc.insert(ignore_permissions=True)
	return doc.name
