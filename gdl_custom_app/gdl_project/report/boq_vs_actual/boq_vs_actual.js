frappe.query_reports["BOQ vs Actual"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company") },
		{
			fieldname: "project",
			label: __("Project"),
			fieldtype: "Link",
			options: "Project",
			get_query: () => ({ filters: { custom_is_gdl_project: 1 } }),
		},
		{
			fieldname: "boq",
			label: __("BOQ"),
			fieldtype: "Link",
			options: "Project BOQ",
			get_query: () => {
				const project = frappe.query_report.get_filter_value("project");
				return { filters: Object.assign({ docstatus: 1 }, project ? { project } : {}) };
			},
		},
		{ fieldname: "segregation", label: __("Segregation"), fieldtype: "Link", options: "BOQ Segregation" },
		{ fieldname: "item_group", label: __("Item Group"), fieldtype: "Link", options: "Item Group" },
	],
	formatter(value, row, column, data, default_formatter) {
		// total row of a column without a total (rates, %, mixed units): blank, not 0
		if (column.disable_total && (value === "" || value == null)) return "";
		value = default_formatter(value, row, column, data);
		if (data && column.fieldname === "cost_variation" && data.cost_variation > 0.005) {
			return `<span style="color: var(--red-600)">${value}</span>`;
		}
		return value;
	},
};
