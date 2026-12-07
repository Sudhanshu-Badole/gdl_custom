frappe.query_reports["Active Projects"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company") },
		{
			fieldname: "stage",
			label: __("Stage"),
			fieldtype: "Select",
			options: ["", "Approved", "Planning", "In Progress", "On Hold"],
		},
		{ fieldname: "project_type", label: __("Project Type"), fieldtype: "Link", options: "Project Type" },
		{ fieldname: "priority", label: __("Priority"), fieldtype: "Select", options: ["", "Critical", "High", "Medium", "Low"] },
		{ fieldname: "project_manager", label: __("Project Manager"), fieldtype: "Link", options: "User" },
		{ fieldname: "department", label: __("Department"), fieldtype: "Link", options: "Department" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (!data) return value;
		const red = (v) => `<span style="color: var(--red-600)">${v}</span>`;
		const orange = (v) => `<span style="color: var(--orange-600)">${v}</span>`;
		if (column.fieldname === "used_percent" && data.used_percent > 100) return red(value);
		if (column.fieldname === "used_percent" && data.used_percent >= 90) return orange(value);
		if (column.fieldname === "progress_variance" && data.progress_variance < -5) return red(value);
		if (column.fieldname === "days_to_end" && data.days_to_end < 0) return red(value);
		if (["overdue_tasks", "critical_issues"].includes(column.fieldname) && data[column.fieldname] > 0) return red(value);
		return value;
	},
};
