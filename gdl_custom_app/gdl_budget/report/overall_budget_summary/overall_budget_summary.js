frappe.query_reports["Overall Budget Summary"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", reqd: 1, default: frappe.defaults.get_user_default("Company") },
		{ fieldname: "fiscal_year", label: __("Fiscal Year"), fieldtype: "Link", options: "Fiscal Year", reqd: 1, default: frappe.defaults.get_user_default("fiscal_year") },
		{ fieldname: "budget_type", label: __("Type"), fieldtype: "Select", options: "\nCAPEX\nOpex\nInventory" },
		{ fieldname: "gl_account", label: __("GL Account"), fieldtype: "Link", options: "Account" }
	],
};
