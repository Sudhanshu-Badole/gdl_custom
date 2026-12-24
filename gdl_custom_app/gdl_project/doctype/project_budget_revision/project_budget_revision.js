// Project Budget Revision: starts from the current lines of the approved budget; only changed lines are kept.
frappe.ui.form.on("Project Budget Revision", {
	setup(frm) {
		frm.set_query("project_budget", () => ({ filters: { docstatus: 1 } }));
	},

	refresh(frm) {
		if (frm.doc.docstatus === 0 && frm.doc.project_budget) {
			frm.add_custom_button(__("Get Budget Lines"), () => get_lines(frm));
		}
	},

	project_budget(frm) {
		if (frm.doc.project_budget && !(frm.doc.items || []).length) get_lines(frm);
	},
});

frappe.ui.form.on("Project Budget Revision Item", {
	// enter either the new total (Revised Amount) or the increase / decrease (Change): the other follows
	revised_amount(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		frappe.model.set_value(cdt, cdn, "change", flt(row.revised_amount) - flt(row.current_amount));
		set_total(frm);
	},
	change(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		frappe.model.set_value(cdt, cdn, "revised_amount", flt(row.current_amount) + flt(row.change));
		set_total(frm);
	},
});

function set_total(frm) {
	frm.set_value(
		"total_change",
		(frm.doc.items || []).reduce((s, d) => s + flt(d.revised_amount) - flt(d.current_amount), 0)
	);
}

function get_lines(frm) {
	frappe
		.xcall("gdl_custom_app.gdl_project.doctype.project_budget_revision.project_budget_revision.get_budget_lines", {
			project_budget: frm.doc.project_budget,
		})
		.then((lines) => {
			frm.clear_table("items");
			lines.forEach((line) => Object.assign(frm.add_child("items"), line, { change: 0 }));
			frm.refresh_field("items");
			frappe.show_alert({
				message: __("Enter the Change (+/−) or the new Revised Amount of the lines to revise, or add new lines. Unchanged lines are dropped on save."),
				indicator: "blue",
			});
		});
}
