// BOQ Template: items come from the Item Groups of the segregation, and picking an item puts the item's stock unit of
// measure on the line (it stays editable).
frappe.ui.form.on("BOQ Template", {
	setup(frm) {
		frm.set_query("item_code", "items", item_group_query(frm));
	},
	segregation: load_item_groups,
	refresh(frm) {
		if (frm._allowed_item_groups === undefined) load_item_groups(frm);
	},
});

frappe.ui.form.on("BOQ Template Item", {
	item_code(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.item_code) return;
		frappe.db.get_value("Item", row.item_code, "stock_uom").then((r) => {
			if (r.message) frappe.model.set_value(cdt, cdn, "uom", r.message.stock_uom);
		});
	},
});

// Items can only come from the Item Groups the segregation allows (empty list: no restriction)
function load_item_groups(frm) {
	frm._allowed_item_groups = null;
	if (!frm.doc.segregation) return;
	frappe
		.call("gdl_custom_app.gdl_project.boq.item_groups_for_segregation", { segregation: frm.doc.segregation })
		.then((r) => (frm._allowed_item_groups = r.message || null));
}
function item_group_query(frm) {
	return () => ({ filters: frm._allowed_item_groups ? { item_group: ["in", frm._allowed_item_groups] } : {} });
}
