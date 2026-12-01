frappe.query_reports["Budget Exceeded Report"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", reqd: 1, default: frappe.defaults.get_user_default("Company") },
		{ fieldname: "fiscal_year", label: __("Fiscal Year"), fieldtype: "Link", options: "Fiscal Year", reqd: 1, default: frappe.defaults.get_user_default("fiscal_year") },
		{ fieldname: "budget_type", label: __("Type"), fieldtype: "Select", options: "\nCAPEX\nOpex\nInventory" },
		{ fieldname: "cost_center", label: __("Cost Center"), fieldtype: "Link", options: "Cost Center" },
		{ fieldname: "gl_account", label: __("GL Account"), fieldtype: "Link", options: "Account" },
		{ fieldname: "min_utilization", label: __("Utilization % At Least"), fieldtype: "Float", default: 100, description: __("100 = exceeded, 80 = near limit") }
	],
};
