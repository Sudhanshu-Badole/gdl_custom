// Purchase Order and Material Request: picking a warehouse on an item row puts the warehouse's cost center on the row.
// The server applies the same rule on save (utils/warehouse_cost_center.py).
const set_cost_center_from_warehouse = {
	warehouse(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.warehouse) return;
		frappe.db.get_value("Warehouse", row.warehouse, "custom_cost_center").then((r) => {
			const cost_center = r.message && r.message.custom_cost_center;
			if (cost_center && cost_center !== row.cost_center) {
				frappe.model.set_value(cdt, cdn, "cost_center", cost_center);
			}
		});
	},
};
frappe.ui.form.on("Purchase Order Item", set_cost_center_from_warehouse);
frappe.ui.form.on("Material Request Item", set_cost_center_from_warehouse);

// Purchase Order: Frappe checks the user's Cost Center permissions on the values the form sends, before the server
// puts the warehouse's cost center on the rows. A row left with the item's or the company's default cost center
// (Head Office) is refused to a user who may only use their own farm's. So the cost centers are put right on the
// form just before it is saved, and the header cost center follows the rows.
frappe.ui.form.on("Purchase Order", {
	async before_save(frm) {
		const cache = {};
		const cost_center_of = async (warehouse) => {
			if (!(warehouse in cache)) {
				const r = await frappe.db.get_value("Warehouse", warehouse, "custom_cost_center");
				cache[warehouse] = (r.message && r.message.custom_cost_center) || null;
			}
			return cache[warehouse];
		};
		const centers = [];
		for (const row of frm.doc.items || []) {
			if (!row.warehouse) continue;
			const cc = await cost_center_of(row.warehouse);
			if (cc && row.cost_center !== cc) frappe.model.set_value(row.doctype, row.name, "cost_center", cc);
			if (cc) centers.push(cc);
		}
		if (centers.length && !centers.includes(frm.doc.cost_center)) {
			frm.set_value("cost_center", centers[0]);
		}
	},
});
