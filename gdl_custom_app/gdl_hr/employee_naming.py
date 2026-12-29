"""Employee ID: an existing Employee Number is kept, a blank one becomes E<YY><serial>.

YY is the year of Date of Joining. The serial is one running counter across all years.
HR Settings "Employee Number" naming then uses the number as the Employee ID. When the number
is changed later, the ID is renamed to match; when it is removed, a new one is generated.
"""

import frappe
from frappe import _
from frappe.model.naming import make_autoname
from frappe.utils import cstr, getdate

SERIES_KEY = "GDL-EMP-"
DIGITS = 4


def next_serial():
	# the key has no year in it, so the counter runs on across years
	return make_autoname(f"{SERIES_KEY}.{'#' * DIGITS}").removeprefix(SERIES_KEY)


def uses_employee_number():
	return frappe.db.get_single_value("HR Settings", "emp_created_by") == "Employee Number"


def set_employee_number(doc, method=None):
	"""New employee: keep the typed number, generate one if blank."""
	if not uses_employee_number():
		return

	doc.employee_number = cstr(doc.employee_number).strip() or generate_number(doc)


def validate_employee_number(doc, method=None):
	"""Saved employee: refill a removed number, reject one that belongs to someone else."""
	before = doc.get_doc_before_save()
	if not before or not uses_employee_number():
		return

	doc.employee_number = cstr(doc.employee_number).strip()
	if doc.employee_number == cstr(before.employee_number):
		return

	if not doc.employee_number:
		doc.employee_number = generate_number(doc)
	elif is_taken(doc.employee_number, doc.name):
		frappe.throw(_("Employee Number {0} is already used by another employee").format(doc.employee_number))


@frappe.whitelist()
def sync_employee_id(employee: str):
	"""Rename the employee to its Employee Number. Called by the form after a save."""
	doc = frappe.get_doc("Employee", employee)
	doc.check_permission("write")
	if not uses_employee_number() or not doc.employee_number or doc.employee_number == doc.name:
		return doc.name

	return frappe.rename_doc("Employee", doc.name, doc.employee_number)


def generate_number(doc):
	if not doc.date_of_joining:
		frappe.throw(_("Date of Joining is required to generate the Employee Number"))

	year = getdate(doc.date_of_joining).strftime("%y")
	number = f"E{year}{next_serial()}"
	# an old number typed by hand may already look like a generated one
	while is_taken(number):
		number = f"E{year}{next_serial()}"

	return number


def is_taken(number, employee=None):
	others = {"name": ("!=", employee or "")}
	return frappe.db.exists("Employee", {**others, "employee_number": number}) or (
		number != employee and frappe.db.exists("Employee", number)
	)
