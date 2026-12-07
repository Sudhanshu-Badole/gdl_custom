// Project Budget: lines by Cost Category and Fiscal Year, an optional monthly split, approval via workflow.
frappe.ui.form.on("Project Budget", {
	setup(frm) {
		frm.set_query("project", () => ({
			filters: { custom_is_gdl_project: 1, custom_project_stage: ["not in", ["Closed", "Cancelled"]] },
		}));
		frm.set_query("cost_category", "items", () => ({ filters: { disabled: 0 } }));
		frm.set_query("cost_category", "monthly", () => ({ filters: { disabled: 0 } }));
	},

	refresh(frm) {
		if (frm.doc.docstatus === 0 && (frm.doc.items || []).length) {
			frm.add_custom_button(__("Split Evenly by Month"), () => {
				frm.call({ doc: frm.doc, method: "split_evenly" }).then(() => frm.dirty());
			});
		}
		if (frm.doc.docstatus === 1) {
			frm.add_custom_button(__("Revise Budget"), () =>
				frappe.new_doc("Project Budget Revision", { project_budget: frm.doc.name })
			);
			frm.add_custom_button(__("Budget Utilization"), () =>
				frappe.set_route("query-report", "Project Budget Utilization", { project: frm.doc.project })
			);
		}
	},
});

frappe.ui.form.on("Project Budget Item", {
	original_amount: set_totals,
	items_remove: set_totals,
});

function set_totals(frm) {
	const sum = (field) => (frm.doc.items || []).reduce((s, d) => s + flt(d[field]), 0);
	frm.set_value("total_original", sum("original_amount"));
}
