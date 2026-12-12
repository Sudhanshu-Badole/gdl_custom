"""Project Asset Register: fixed assets created from GDL projects, with the BBP register fields (asset number, name,
category, location, project reference, capitalization date, value, useful life, depreciation method, responsible
department) and the trail back to the BOQ and the capitalization."""

import frappe
from frappe import _
from frappe.utils import cint


def execute(filters=None):
	filters = frappe._dict(filters or {})
	return columns(), data(filters)


def columns():
	return [
		{"fieldname": "asset", "label": _("Asset Number"), "fieldtype": "Link", "options": "Asset", "width": 150},
		{"fieldname": "asset_name", "label": _("Asset Name"), "fieldtype": "Data", "width": 200},
		{"fieldname": "asset_category", "label": _("Asset Category"), "fieldtype": "Link", "options": "Asset Category", "width": 150},
		{"fieldname": "location", "label": _("Location"), "fieldtype": "Link", "options": "Location", "width": 110},
		{"fieldname": "project", "label": _("Project"), "fieldtype": "Link", "options": "Project", "width": 130},
		{"fieldname": "project_boq", "label": _("BOQ"), "fieldtype": "Link", "options": "Project BOQ", "width": 160},
		{
			"fieldname": "capitalization",
			"label": _("Capitalization"),
			"fieldtype": "Link",
			"options": "Project Capitalization",
			"width": 160,
		},
		{"fieldname": "capitalization_date", "label": _("Capitalization Date"), "fieldtype": "Date", "width": 110},
		{"fieldname": "asset_value", "label": _("Asset Value"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "value_after_depreciation", "label": _("Current Value"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "useful_life", "label": _("Useful Life (Months)"), "fieldtype": "Int", "width": 100},
		{"fieldname": "depreciation_method", "label": _("Depreciation Method"), "fieldtype": "Data", "width": 130},
		{"fieldname": "department", "label": _("Responsible Department"), "fieldtype": "Link", "options": "Department", "width": 150},
		{"fieldname": "custodian", "label": _("Custodian"), "fieldtype": "Link", "options": "Employee", "width": 120},
		{
			"fieldname": "maintenance_department",
			"label": _("Maintenance Department"),
			"fieldtype": "Link",
			"options": "Department",
			"width": 150,
		},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 100},
	]


def data(filters):
	conditions = {"custom_project": ["is", "set"], "docstatus": ["<", 2]}
	for field in ("company", "asset_category", "department", "location"):
		if filters.get(field):
			conditions[field] = filters.get(field)
	if filters.project:
		conditions["custom_project"] = filters.project
	assets = frappe.get_all(
		"Asset",
		filters=conditions,
		fields=[
			"name",
			"asset_name",
			"asset_category",
			"location",
			"custom_project",
			"custom_project_boq",
			"custom_project_capitalization",
			"available_for_use_date",
			"total_asset_cost",
			"department",
			"custodian",
			"custom_maintenance_department",
			"status",
		],
		order_by="custom_project, available_for_use_date, name",
	)
	books = {}
	if assets:
		for b in frappe.get_all(
			"Asset Finance Book",
			filters={"parenttype": "Asset", "parent": ["in", [a.name for a in assets]]},
			fields=["parent", "depreciation_method", "total_number_of_depreciations", "frequency_of_depreciation", "value_after_depreciation", "idx"],
			order_by="idx",
		):
			books.setdefault(b.parent, b)  # the first finance book
	out = []
	for a in assets:
		book = books.get(a.name)
		out.append(
			{
				"asset": a.name,
				"asset_name": a.asset_name,
				"asset_category": a.asset_category,
				"location": a.location,
				"project": a.custom_project,
				"project_boq": a.custom_project_boq,
				"capitalization": a.custom_project_capitalization,
				"capitalization_date": a.available_for_use_date,
				"asset_value": a.total_asset_cost,
				"value_after_depreciation": book.value_after_depreciation if book else a.total_asset_cost,
				"useful_life": cint(book.total_number_of_depreciations) * cint(book.frequency_of_depreciation)
				if book
				else None,
				"depreciation_method": _(book.depreciation_method) if book else "",
				"department": a.department,
				"custodian": a.custodian,
				"maintenance_department": a.custom_maintenance_department,
				"status": _(a.status),
			}
		)
	return out
