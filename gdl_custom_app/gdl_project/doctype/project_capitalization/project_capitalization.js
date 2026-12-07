// Project Capitalization: assets and their CWIP cost from an approved BOQ, technical verification, then Capitalize
// (creates the assets through ERPNext's Asset Capitalization).
frappe.ui.form.on("Project Capitalization", {
	setup(frm) {
		frm.set_query("project", () => ({
			filters: { custom_is_gdl_project: 1, custom_project_stage: ["in", ["In Progress", "Completed", "Closed"]] },
		}));
		frm.set_query("project_boq", () => ({ filters: { project: frm.doc.project, docstatus: 1 } }));
		frm.set_query("item_code", "assets", () => ({ filters: { is_fixed_asset: 1, disabled: 0 } }));
		frm.set_query("cost_center", () => ({ filters: { company: frm.doc.company, is_group: 0 } }));
	},

	refresh(frm) {
		if (frm.doc.docstatus === 0 && frm.doc.project_boq) {
			frm.add_custom_button(__("Get CWIP Costs"), () => get_costs(frm));
		}
		if (frm.doc.docstatus === 1) {
			frm.add_custom_button(__("Assets"), () =>
				frappe.set_route("List", "Asset", { custom_project_capitalization: frm.doc.name })
			);
		}
	},

	project_boq(frm) {
		if (frm.doc.project_boq && !(frm.doc.costs || []).length) get_costs(frm);
	},
});

frappe.ui.form.on("Project Capitalization Cost", {
	amount(frm) {
		const per_asset = {};
		(frm.doc.costs || []).forEach((c) => (per_asset[c.asset_key] = (per_asset[c.asset_key] || 0) + flt(c.amount)));
		(frm.doc.assets || []).forEach((a) => frappe.model.set_value(a.doctype, a.name, "cost", per_asset[a.asset_key] || 0));
		frm.set_value("total_cost", Object.values(per_asset).reduce((s, v) => s + v, 0));
	},
});

function get_costs(frm) {
	frm.call({ doc: frm.doc, method: "get_costs", freeze: true }).then(() => {
		frm.refresh_fields();
		frm.dirty();
		if ((frm.doc.assets || []).some((a) => !a.item_code)) {
			frappe.show_alert({
				message: __("Select the Asset Item (a fixed asset item) of each asset; its Asset Category sets the depreciation."),
				indicator: "orange",
			});
		}
	});
}
