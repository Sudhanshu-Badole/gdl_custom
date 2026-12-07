frappe.query_reports["Overall Project Details"] = {
	filters: [
		{
			fieldname: "project",
			label: __("Project"),
			fieldtype: "Link",
			options: "Project",
			reqd: 1,
			get_query: () => ({ filters: { custom_is_gdl_project: 1 } }),
		},
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		return column.fieldname === "section" && value ? `<b>${value}</b>` : value;
	},
};
