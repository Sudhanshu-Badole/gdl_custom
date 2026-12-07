frappe.ui.form.on("Project Issue", {
	setup(frm) {
		frm.set_query("project", () => ({ filters: { custom_is_gdl_project: 1 } }));
		frm.set_query("task", () => ({ filters: { project: frm.doc.project } }));
	},
});
