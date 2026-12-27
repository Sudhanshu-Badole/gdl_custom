"""The separation process inside HRMS' Tenure workspace, and a home page for employees and supervisors.

GDL does not use a separate HR app: onboarding and separation sit together in Tenure (HR's page), grievance and
training are left out for a later phase, and an employee only gets "My Separation" (the request, the checklist and
the exit interview; supervisors approve from the same page). HRMS rewrites its own workspaces on every update, so
this runs after every migrate and is safe to repeat."""

import json

import frappe

HR_ROLES = ("HR User", "HR Manager", "HRA", "System Manager")

STEPS = (
	(
		"Step 1 · Nomination (once per employee, any time)",
		"The employee lists the nominees whose shares total 100% and attaches the signed form. HR verifies it.",
		[("Employee Nomination", "Employee Nomination", "DocType")],
	),
	(
		"Step 2 · Separation Request",
		"The employee submits the request. The supervisor and then the CEO approve it. The CEO's approval opens the "
		"Exit Interview. HR then acknowledges it, which opens the Employee Separation.",
		[("Separation Request", "Separation Request", "DocType")],
	),
	(
		"Step 3 · Employee Separation (clearance checklist)",
		"Opened as a Draft when HR acknowledges. HR ticks each clearance item as it is cleared, attaches the "
		"clearance sign-off document and submits. Submit is refused until every item is ticked.",
		[("Employee Separation", "Employee Separation", "DocType")],
	),
	(
		"Step 4 · Exit Interview",
		"HR enters the date and interviewers and schedules it. The employee answers the questionnaire and HR "
		"completes the interview.",
		[("Exit Interview", "Exit Interview", "DocType"), ("Exit Interview Response", "Exit Interview Response", "DocType")],
	),
	(
		"Step 5 · Full and Final Statement",
		"HR prepares it from the Separation Request, reviews the benefits and recoveries, and submits it. Finance "
		"creates the payment. On the last working day the employee is closed automatically.",
		[("Full and Final Statement", "Full and Final Statement", "DocType")],
	),
)

SEPARATION_REPORTS = (
	("Employee Exits", "Employee"),
	("Separation Summary", "Separation Request"),
	("Nomination Gaps", "Employee Nomination"),
	("Full and Final Pending", "Full and Final Statement"),
	("Benefit and Recovery", "Full and Final Statement"),
	("Exit Interview Answers", "Exit Interview Response"),
)
SEPARATION_SETUP = (
	("Separation Type", "DocType"),
	("Separation Benefit Type", "DocType"),
	("Exit Interview Template", "DocType"),
	("Employee Separation Template", "DocType"),
	("HR Settings", "DocType"),
)


def apply():
	"""Rebuild the Tenure workspace and sidebar and the My Separation page; drop the old GDL HR page."""
	# developer mode would export the saved records into the apps' folders (HRMS', for Tenure): keep them in the database
	previous = frappe.flags.in_import
	frappe.flags.in_import = True
	try:
		_apply()
	finally:
		frappe.flags.in_import = previous


def _apply():
	for doctype in ("Workspace", "Workspace Sidebar"):
		if frappe.db.exists(doctype, "GDL HR"):
			frappe.delete_doc(doctype, "GDL HR", force=True, ignore_permissions=True)
	if frappe.db.exists("Workspace", "Tenure"):
		build_tenure()
	if frappe.db.exists("Workspace Sidebar", "Tenure"):
		build_tenure_sidebar()
	build_tenure_site_layer()
	build_my_separation()
	build_my_separation_site_layer()
	frappe.clear_cache()


# ---- Tenure (HR) ---------------------------------------------------------------------------------------------------


def block(kind, i, **data):
	return {"id": i, "type": kind, "data": {"col": 12, **data}}


def header(i, text, size="h5"):
	return block("header", i, text=f'<span class="{size}"><b>{text}</b></span>')


def tenure_workspace_module(ws):
	"""Keep the module HRMS gave the workspace. Newer HRMS uses a module called Tenure, and the app screen finds the
	Tenure tile through it; forcing another module hides the tile. A module that does not exist (an old local
	copy) falls back to HR."""
	for module in (frappe.db.get_value("Sidebar", "Tenure", "module") if frappe.db.exists("DocType", "Sidebar") else None, ws.module):
		if module and module in frappe.local.module_app:  # a module some installed app ships
			return module
	return "HR"


def build_tenure():
	ws = frappe.get_doc("Workspace", "Tenure")
	ws.module = tenure_workspace_module(ws)
	content = [
		block("number_card", "nc1", number_card_name="New Hires (This Year)", col=4),
		block("number_card", "nc2", number_card_name="Employee Exits (This Year)", col=4),
		block("spacer", "sp0"),
		header("h-onb", "Onboarding"),
	]
	shortcuts = [{"label": "Employee Onboarding", "link_to": "Employee Onboarding", "type": "DocType", "doc_view": "List", "color": "Grey"}]
	content.append(block("shortcut", "s-onb", shortcut_name="Employee Onboarding", col=3))
	content += [block("spacer", "sp1"), header("h-sep", "Employee Separation", "h4"), block("paragraph", "p-sep", text="Follow the steps in order.")]
	for n, (title, desc, links) in enumerate(STEPS, 1):
		content += [block("spacer", f"sp-{n}"), header(f"hs-{n}", title), block("paragraph", f"ps-{n}", text=desc)]
		for k, (label, link_to, kind) in enumerate(links):
			shortcuts.append({"label": label, "link_to": link_to, "type": kind, "doc_view": "List", "color": "Grey"})
			content.append(block("shortcut", f"s-{n}{k}", shortcut_name=label, col=3))
	content += [
		block("spacer", "spz"),
		block("card", "c-rep", card_name="Reports", col=6),
		block("card", "c-set", card_name="Separation Setup", col=6),
	]
	ws.content = json.dumps(content)
	ws.set("shortcuts", shortcuts)
	ws.set("quick_lists", [])
	links = [{"type": "Card Break", "label": "Reports", "hidden": 0, "link_count": len(SEPARATION_REPORTS), "onboard": 0}]
	for report, ref in SEPARATION_REPORTS:
		links.append({"type": "Link", "label": report, "link_to": report, "link_type": "Report", "is_query_report": 1, "report_ref_doctype": ref, "hidden": 0, "onboard": 0})
	links.append({"type": "Card Break", "label": "Separation Setup", "hidden": 0, "link_count": len(SEPARATION_SETUP), "onboard": 0})
	for label, kind in SEPARATION_SETUP:
		links.append({"type": "Link", "label": label, "link_to": label, "link_type": kind, "hidden": 0, "onboard": 0})
	ws.set("links", links)
	ws.set("roles", [{"role": r} for r in HR_ROLES])
	ws.flags.ignore_permissions = True
	ws.save()


def sidebar_item(**kw):
	return {"child": 0, "collapsible": 1, "indent": 0, "keep_closed": 0, "show_arrow": 0, **kw}


def build_tenure_sidebar():
	sb = frappe.get_doc("Workspace Sidebar", "Tenure")
	items = [
		sidebar_item(label="Home", link_to="Tenure", link_type="Workspace", type="Link", icon="home"),
		sidebar_item(label="Onboarding", type="Section Break", icon="user-plus"),
		sidebar_item(child=1, label="Employee Onboarding", link_to="Employee Onboarding", link_type="DocType", type="Link"),
		sidebar_item(label="Separation", type="Section Break", icon="log-out"),
	]
	for title, _desc, links in STEPS:
		for label, link_to, kind in links:
			items.append(sidebar_item(child=1, label=label, link_to=link_to, link_type=kind, type="Link"))
	items.append(sidebar_item(label="Reports", type="Section Break", icon="chart-bar"))
	for report, _ref in SEPARATION_REPORTS:
		items.append(sidebar_item(child=1, label=report, link_to=report, link_type="Report", type="Link"))
	items.append(sidebar_item(label="Setup", type="Section Break", icon="settings"))
	for label, kind in SEPARATION_SETUP:
		items.append(sidebar_item(child=1, label=label, link_to=label, link_type=kind, type="Link"))
	sb.set("items", items)
	sb.flags.ignore_permissions = True
	sb.save()


def separation_sidebar_items():
	"""The separation links as sidebar rows: section breaks and indented links."""
	rows = [{"type": "Section Break", "label": "Separation", "icon": "log-out", "link_type": "DocType"}]
	for _title, _desc, links in STEPS:
		for label, link_to, kind in links:
			rows.append({"type": "Link", "label": label, "link_to": link_to, "link_type": kind, "child": 1})
	rows.append({"type": "Section Break", "label": "Separation Reports", "icon": "chart-bar", "link_type": "DocType"})
	for report, _ref in SEPARATION_REPORTS:
		rows.append({"type": "Link", "label": report, "link_to": report, "link_type": "Report", "child": 1})
	rows.append({"type": "Section Break", "label": "Separation Setup", "icon": "settings", "link_type": "DocType"})
	for label, kind in SEPARATION_SETUP:
		rows.append({"type": "Link", "label": label, "link_to": label, "link_type": kind, "child": 1})
	return rows


def tenure_module():
	module = None
	if frappe.db.exists("DocType", "Sidebar") and frappe.db.exists("Sidebar", "Tenure"):
		module = frappe.db.get_value("Sidebar", "Tenure", "module")
	return module or frappe.db.get_value("Workspace", "Tenure", "module")


def add_site_layer_items(module, rows, drop=()):
	"""Newer Frappe (16.5x) builds the sidebar from the 'Sidebar' doctype and the site's 'Custom Sidebar' layer, not
	from 'Workspace Sidebar'. Replace the rows this app added to the module's site layer; the layer survives app
	updates and other rows are kept. A row with hidden=1 hides an item the module already lists; `drop` names links
	this app added earlier and no longer wants."""
	if not frappe.db.exists("DocType", "Custom Sidebar"):
		return False  # older Frappe: the Workspace Sidebar did the work
	if not module or module not in frappe.local.module_app:
		return False
	name = frappe.db.get_value("Custom Sidebar", {"module": module, "user": ["in", ["", None]]})
	doc = frappe.get_doc("Custom Sidebar", name) if name else frappe.new_doc("Custom Sidebar")
	if not name:
		doc.module = module
	ours = {(r["type"], r.get("link_to") or r["label"]) for r in rows}
	kept = []
	for row in doc.get("sidebar_items") or []:
		if (row.type, row.link_to or row.label) in ours:
			continue  # re-added below
		if row.added and row.link_to in drop:
			continue
		row = row.as_dict()
		for key in ("name", "parent", "parentfield", "parenttype", "idx", "creation", "modified", "owner", "modified_by"):
			row.pop(key, None)
		kept.append(row)
	doc.set("sidebar_items", kept + [{**row, "added": 0 if row.get("hidden") else 1} for row in rows])
	doc.flags.ignore_permissions = True
	doc.save()
	return True


def build_tenure_site_layer():
	add_site_layer_items(tenure_module(), separation_sidebar_items())


MY_SEPARATION_LINKS = (
	("Separation Request", "Separation Request"),
	("Checklist", "Employee Separation"),
	("Exit Interview", "Exit Interview"),
	("Exit Questionnaire", "Exit Interview Response"),
)
MY_SEPARATION_HIDDEN = ("Separation Type", "Employee Nomination")


def build_my_separation_site_layer():
	"""My Separation's menu on Frappe 16.5x: its module's own doctypes only, so add the HRMS ones (Exit Interview)."""
	module = frappe.db.get_value("Workspace", "My Separation", "module")
	rows = [
		{"type": "Link", "label": label, "link_to": doctype, "link_type": "DocType"} for label, doctype in MY_SEPARATION_LINKS
	]
	rows += [
		{"type": "Link", "label": doctype, "link_to": doctype, "link_type": "DocType", "hidden": 1}
		for doctype in MY_SEPARATION_HIDDEN
	]
	add_site_layer_items(module, rows, drop=MY_SEPARATION_HIDDEN)


# ---- My Separation (employees and supervisors) ------------------------------------------------------------------


def build_my_separation():
	content = [
		header("h", "My Separation", "h4"),
		block("paragraph", "p", text="Your separation request, its checklist and your exit interview."),
		block("shortcut", "s1", shortcut_name="Separation Request", col=3),
		block("shortcut", "s2", shortcut_name="Employee Separation", col=3),
		block("shortcut", "s3", shortcut_name="Exit Interview", col=3),
		block("shortcut", "s4", shortcut_name="Employee Nomination", col=3),
		block("spacer", "sp"),
		header("hs", "For supervisors"),
		block("paragraph", "ps", text="Requests of your team waiting for your approval."),
		block("shortcut", "s5", shortcut_name="Requests to Approve", col=3),
	]
	shortcuts = [
		{"label": "Separation Request", "link_to": "Separation Request", "type": "DocType", "doc_view": "List", "color": "Grey"},
		{"label": "Employee Separation", "link_to": "Employee Separation", "type": "DocType", "doc_view": "List", "color": "Grey"},
		{"label": "Exit Interview", "link_to": "Exit Interview", "type": "DocType", "doc_view": "List", "color": "Grey"},
		{"label": "Employee Nomination", "link_to": "Employee Nomination", "type": "DocType", "doc_view": "List", "color": "Grey"},
		{
			"label": "Requests to Approve",
			"link_to": "Separation Request",
			"type": "DocType",
			"doc_view": "List",
			"color": "Orange",
			"stats_filter": json.dumps({"workflow_state": "Pending Supervisor Approval"}),
		},
	]
	values = {
		"doctype": "Workspace",
		"name": "My Separation",
		"label": "My Separation",
		"title": "My Separation",
		"module": "GDL HR",
		"app": "gdl_custom_app",
		"type": "Workspace",
		"public": 1,
		"icon": "log-out",
		"sequence_id": 61,
		"content": json.dumps(content),
		"shortcuts": shortcuts,
		"roles": [{"role": "Employee"}],
	}
	if frappe.db.exists("Workspace", "My Separation"):
		ws = frappe.get_doc("Workspace", "My Separation")
		ws.update({k: v for k, v in values.items() if k not in ("doctype", "name")})
		ws.flags.ignore_permissions = True
		ws.save()
	else:
		ws = frappe.get_doc(values)
		ws.flags.ignore_permissions = True
		ws.insert()
	sidebar = [
		sidebar_item(label="Home", link_to="My Separation", link_type="Workspace", type="Link", icon="home"),
		sidebar_item(label="Separation Request", link_to="Separation Request", link_type="DocType", type="Link"),
		sidebar_item(label="Checklist", link_to="Employee Separation", link_type="DocType", type="Link"),
		sidebar_item(label="Exit Interview", link_to="Exit Interview", link_type="DocType", type="Link"),
	]
	if frappe.db.exists("Workspace Sidebar", "My Separation"):
		sb = frappe.get_doc("Workspace Sidebar", "My Separation")
		sb.set("items", sidebar)
		sb.flags.ignore_permissions = True
		sb.save()
	else:
		sb = frappe.get_doc(
			{"doctype": "Workspace Sidebar", "title": "My Separation", "module": "GDL HR", "app": "gdl_custom_app", "header_icon": "log-out", "items": sidebar}
		)
		sb.flags.ignore_permissions = True
		sb.insert()
	build_my_separation_icon()


def build_my_separation_icon():
	"""The tile on the Frappe HR app screen: employees do not see Tenure any more, so My Separation needs its own."""
	values = {
		"label": "My Separation",
		"icon_type": "Link",
		"link_type": "Workspace Sidebar",
		"link_to": "My Separation",
		"parent_icon": "Frappe HR" if frappe.db.exists("Desktop Icon", "Frappe HR") else None,
		"logo_url": "/assets/hrms/icons/desktop_icons/employee_lifecycle.svg",
		"standard": 0,
		"hidden": 0,
		"roles": [{"role": "Employee"}],
	}
	if frappe.db.exists("Desktop Icon", "My Separation"):
		icon = frappe.get_doc("Desktop Icon", "My Separation")
		icon.update(values)
		icon.flags.ignore_permissions = True
		icon.save()
	else:
		icon = frappe.get_doc({"doctype": "Desktop Icon", **values})
		icon.flags.ignore_permissions = True
		icon.insert()
