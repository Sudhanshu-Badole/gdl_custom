frappe.query_reports["Project Asset Register"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company") },
		{
			fieldname: "project",
			label: __("Project"),
			fieldtype: "Link",
			options: "Project",
			get_query: () => ({ filters: { custom_is_gdl_project: 1 } }),
		},
		{ fieldname: "asset_category", label: __("Asset Category"), fieldtype: "Link", options: "Asset Category" },
		{ fieldname: "department", label: __("Responsible Department"), fieldtype: "Link", options: "Department" },
		{ fieldname: "location", label: __("Location"), fieldtype: "Link", options: "Location" },
	],
};
