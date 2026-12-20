"""Next promotion date of an employee, and the reminder to HR three months before it.

The years of service a grade needs for promotion are kept on the Employee Grade (Years for Promotion). The next
promotion date is that many years after the last promotion (or the date of joining, until there is one). HR can
overwrite it; it is worked out again when the grade or the last promotion date changes."""

import frappe
from frappe import _
from frappe.utils import add_months, cint, flt, getdate, nowdate

REMINDER_MONTHS = 3


def calculate_next_promotion_date(employee):
	"""The date, or None when the grade has no promotion period or the employee has no start date."""
	if not employee.get("grade"):
		return None
	years = flt(frappe.get_cached_value("Employee Grade", employee.grade, "custom_years_for_promotion"))
	start = employee.get("custom_last_promotion_date") or employee.get("date_of_joining")
	if years <= 0 or not start:
		return None
	return add_months(getdate(start), cint(round(years * 12)))


def validate(doc, method=None):
	if doc.is_new() or doc.has_value_changed("grade") or doc.has_value_changed("custom_last_promotion_date"):
		forced = not doc.is_new()
		if forced or not doc.get("custom_next_promotion_date"):
			doc.custom_next_promotion_date = calculate_next_promotion_date(doc)


def on_promotion_submit(doc, method=None):
	"""The promotion date starts the next promotion period."""
	employee = frappe.get_doc("Employee", doc.employee)
	employee.custom_last_promotion_date = doc.promotion_date
	employee.custom_next_promotion_date = None
	employee.save(ignore_permissions=True)


def send_reminders():
	"""Scheduler entry point (daily): promotions due within three months, once for each due date."""
	today = getdate(nowdate())
	due = frappe.get_all(
		"Employee",
		filters={
			"status": "Active",
			"custom_next_promotion_date": ["between", [today, add_months(today, REMINDER_MONTHS)]],
		},
		fields=["name", "employee_name", "grade", "department", "custom_next_promotion_date", "custom_promotion_reminder_for"],
		order_by="custom_next_promotion_date",
	)
	due = [d for d in due if d.custom_promotion_reminder_for != d.custom_next_promotion_date]
	if not due:
		return
	users = frappe.get_all("Has Role", filters={"role": "HR Manager", "parenttype": "User"}, pluck="parent")
	users = [u for u in set(users) if u not in ("Administrator", "Guest") and frappe.db.get_value("User", u, "enabled")]
	if users:
		rows = "".join(
			f"<tr><td>{d.name}</td><td>{d.employee_name}</td><td>{d.grade or ''}</td>"
			f"<td>{frappe.format(d.custom_next_promotion_date, {'fieldtype': 'Date'})}</td></tr>"
			for d in due
		)
		frappe.sendmail(
			recipients=users,
			subject=_("Promotions due within {0} months").format(REMINDER_MONTHS),
			message=_("These employees reach their next promotion date within {0} months:").format(REMINDER_MONTHS)
			+ f"<br><br><table border='1' cellpadding='4' style='border-collapse:collapse'><tr><th>{_('Employee')}</th>"
			f"<th>{_('Name')}</th><th>{_('Grade')}</th><th>{_('Next Promotion Date')}</th></tr>{rows}</table>",
		)
	for d in due:
		frappe.db.set_value(
			"Employee", d.name, "custom_promotion_reminder_for", d.custom_next_promotion_date, update_modified=False
		)
	frappe.db.commit()
