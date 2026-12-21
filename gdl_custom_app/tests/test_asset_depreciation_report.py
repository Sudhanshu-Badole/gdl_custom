"""GDL Asset Depreciation Ledger: column order, extra columns and the total row."""

import frappe
from frappe.tests import IntegrationTestCase

from gdl_custom_app.gdl_custom_app.report.gdl_asset_depreciation_ledger.gdl_asset_depreciation_ledger import (
	execute,
	get_columns,
)

ORDER = [
	"asset", "asset_name", "asset_category", "location", "custodian_name", "purchase_date", "depreciation_date",
	"useful_life", "end_of_life_date", "status",
]
TAIL = ["net_purchase_amount", "additional_value", "depreciation_amount", "accumulated_depreciation_amount",
	"termination_depreciation", "value_after_depreciation"]


class TestGDLAssetDepreciationLedger(IntegrationTestCase):
	def test_column_order_follows_the_request(self):
		fields = [c["fieldname"] for c in get_columns()]
		self.assertEqual(fields[: len(ORDER)], ORDER)
		self.assertEqual([f for f in fields if f in TAIL], TAIL)

	def test_total_row_adds_up_the_depreciation(self):
		company = frappe.db.get_value("Company", {}, "name")
		_, data = execute({"company": company, "from_date": "2026-01-01", "to_date": "2026-12-31", "include_default_book_assets": 0})
		if not data:
			self.skipTest("no depreciation entries")
		*rows, total = data
		self.assertEqual(total["asset"], "Total")
		self.assertAlmostEqual(total["depreciation_amount"], sum(r["depreciation_amount"] for r in rows), 2)
