"""Cash Put: an advance paid before BTC is received. No wallet or BTC quantity is involved, so it is kept apart from
BTC Restriction (which holds BTC in a wallet). It records the party, the USD amount and the start and expiry dates; an
active one past its expiry date is marked Expired by the daily job."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate, nowdate


class BTCCashPut(Document):
	def validate(self):
		if getdate(self.expiry_date) < getdate(self.start_date):
			frappe.throw(_("Expiry Date cannot be before the Start Date."))
		if (self.amount_usd or 0) <= 0:
			frappe.throw(_("Amount (USD) must be greater than zero."))
		self.currency = "USD"
		if self.state == "Active" and getdate(self.expiry_date) < getdate(nowdate()):
			self.state = "Expired"


def expire_cash_puts():
	"""Daily: Active cash puts whose expiry date has passed become Expired."""
	for name in frappe.get_all("BTC Cash Put", {"state": "Active", "expiry_date": ["<", nowdate()]}, pluck="name"):
		frappe.db.set_value("BTC Cash Put", name, "state", "Expired")
