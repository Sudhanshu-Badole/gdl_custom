frappe.query_reports["Project Budget Utilization"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company"), reqd: 1 },
		{
			fieldname: "project",
			label: __("Project"),
			fieldtype: "Link",
			options: "Project",
			get_query: () => ({ filters: { custom_is_gdl_project: 1 } }),
		},
		{ fieldname: "department", label: __("Department"), fieldtype: "Link", options: "Department" },
		{ fieldname: "fiscal_year", label: __("Fiscal Year"), fieldtype: "Link", options: "Fiscal Year" },
		{ fieldname: "cost_category", label: __("Cost Category"), fieldtype: "Link", options: "Project Cost Category" },
		{
			fieldname: "group_by",
			label: __("Show"),
			fieldtype: "Select",
			options: [
				{ value: "Cost Category", label: __("By Cost Category and Fiscal Year") },
				{ value: "Project", label: __("By Project") },
				{ value: "Department", label: __("By Department") },
			],
			default: "Cost Category",
		},
		{ fieldname: "only_overruns", label: __("Only Over Budget"), fieldtype: "Check" },
	],
	formatter(value, row, column, data, default_formatter) {
		// total row of a column without a total (rates, %, mixed units): blank, not 0
		if (column.disable_total && (value === "" || value == null)) return "";
		value = default_formatter(value, row, column, data);
		if (!data) return value;
		if (column.fieldname === "used_percent" && data.used_percent > 100) return `<b style="color: var(--red-600)">${value}</b>`;
		if (column.fieldname === "used_percent" && data.used_percent >= 90) return `<span style="color: var(--orange-600)">${value}</span>`;
		if (["variance", "remaining"].includes(column.fieldname) && data[column.fieldname] < 0)
			return `<span style="color: var(--red-600)">${value}</span>`;
		return value;
	},
};
