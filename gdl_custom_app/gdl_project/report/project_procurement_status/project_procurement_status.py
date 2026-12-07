"""Project Procurement Status: the Purchase Orders and vendor bills (Purchase Invoices) of GDL projects with their
receipt / billing progress and what is still outstanding."""

import frappe
from frappe import _
from frappe.utils import flt


def execute(filters=None):
	filters = frappe._dict(filters or {})
	return columns(), data(filters)


def columns():
	return [
		{"fieldname": "project", "label": _("Project"), "fieldtype": "Link", "options": "Project", "width": 140},
		{"fieldname": "voucher_type", "label": _("Document Type"), "fieldtype": "Data", "width": 120},
		{
			"fieldname": "voucher_no",
			"label": _("Document"),
			"fieldtype": "Dynamic Link",
			"options": "voucher_type",
			"width": 170,
		},
		{"fieldname": "date", "label": _("Date"), "fieldtype": "Date", "width": 95},
		{"fieldname": "supplier", "label": _("Supplier"), "fieldtype": "Link", "options": "Supplier", "width": 160},
		{"fieldname": "boq", "label": _("BOQ"), "fieldtype": "Data", "width": 160},
		{"fieldname": "reference", "label": _("Against"), "fieldtype": "Data", "width": 150},
		{"fieldname": "project_amount", "label": _("Project Amount"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "grand_total", "label": _("Document Total"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "per_received", "label": _("Received %"), "fieldtype": "Percent", "width": 90},
		{"fieldname": "per_billed", "label": _("Billed %"), "fieldtype": "Percent", "width": 90},
		{"fieldname": "outstanding", "label": _("Outstanding"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "due_date", "label": _("Due Date"), "fieldtype": "Date", "width": 95},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 120},
	]


def data(filters):
	values = {
		"company": filters.company,
		"project": filters.project,
		"supplier": filters.supplier,
		"from_date": filters.from_date,
		"to_date": filters.to_date,
	}
	common = """d.docstatus = 1 and pr.custom_is_gdl_project = 1
		and (%(company)s is null or d.company = %(company)s)
		and (%(supplier)s is null or d.supplier = %(supplier)s)"""

	orders = frappe.db.sql(
		f"""select pr.name as project, 'Purchase Order' as voucher_type, d.name as voucher_no,
			d.transaction_date as date, d.supplier, group_concat(distinct i.custom_project_boq) as boq,
			group_concat(distinct i.material_request) as reference,
			sum(i.base_net_amount) as project_amount, d.base_grand_total as grand_total,
			d.per_received, d.per_billed, d.status, d.schedule_date as due_date,
			d.base_grand_total * (1 - d.per_billed / 100) as unbilled
		from `tabPurchase Order Item` i
			join `tabPurchase Order` d on d.name = i.parent
			join `tabProject` pr on pr.name = coalesce(nullif(i.project, ''), d.project)
		where {common}
			and (%(project)s is null or pr.name = %(project)s)
			and (%(from_date)s is null or d.transaction_date >= %(from_date)s)
			and (%(to_date)s is null or d.transaction_date <= %(to_date)s)
		group by pr.name, d.name""",
		values,
		as_dict=True,
	)
	bills = frappe.db.sql(
		f"""select pr.name as project, 'Purchase Invoice' as voucher_type, d.name as voucher_no,
			d.posting_date as date, d.supplier, group_concat(distinct i.custom_project_boq) as boq,
			group_concat(distinct i.purchase_order) as reference,
			sum(i.base_net_amount) as project_amount, d.base_grand_total as grand_total,
			d.outstanding_amount as outstanding, d.due_date, d.status
		from `tabPurchase Invoice Item` i
			join `tabPurchase Invoice` d on d.name = i.parent
			join `tabProject` pr on pr.name = coalesce(nullif(i.project, ''), d.project)
		where {common}
			and (%(project)s is null or pr.name = %(project)s)
			and (%(from_date)s is null or d.posting_date >= %(from_date)s)
			and (%(to_date)s is null or d.posting_date <= %(to_date)s)
		group by pr.name, d.name""",
		values,
		as_dict=True,
	)
	out = []
	for row in orders:
		if filters.outstanding_only and (row.status in ("Closed", "Completed") or flt(row.per_billed) >= 100):
			continue
		row.status = _(row.status)
		row.pop("unbilled", None)
		out.append(row)
	for row in bills:
		if filters.outstanding_only and flt(row.outstanding) <= 0:
			continue
		row.status = _(row.status)
		out.append(row)
	out.sort(key=lambda r: (r.project, str(r.date), r.voucher_type))
	return out
