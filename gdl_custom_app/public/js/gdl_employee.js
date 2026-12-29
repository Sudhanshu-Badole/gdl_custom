// The Employee ID follows the Employee Number: rename after a save that changed the number.
frappe.ui.form.on("Employee", {
	after_save(frm) {
		const old_name = frm.doc.name;
		if (!frm.doc.employee_number || frm.doc.employee_number === old_name) return;

		frappe.call({
			method: "gdl_custom_app.gdl_hr.employee_naming.sync_employee_id",
			args: { employee: old_name },
			freeze: true,
			callback({ message }) {
				if (message && message !== old_name) {
					$(document).trigger("rename", [frm.doctype, old_name, message]);
				}
			},
		});
	},
});
