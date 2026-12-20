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
