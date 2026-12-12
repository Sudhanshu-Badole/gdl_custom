// Stock Entry and the user's Warehouse / Cost Center User Permissions (rules: gdl_custom_app/utils/stock_access.py).
//  - the source warehouse is limited to the user's permitted warehouses; the target of a Material Transfer is free;
//  - a user with a single (or default) warehouse gets it pre-filled where the stock comes from / goes to,
//    and its cost center on the rows.
(() => {
	let context;
	const get_context = () =>
		(context ||= frappe.xcall("gdl_custom_app.utils.stock_access.get_user_stock_context").catch(() => ({})));

	// Which warehouse fields the permission applies to for this purpose.
	const restricted = (purpose) => ({
		source: purpose !== "Material Receipt",
		target: purpose !== "Material Transfer" && purpose !== "Material Issue",
	});

	const permitted_query = (ctx) => () =>
		ctx.warehouses ? { filters: [["Warehouse", "name", "in", ctx.warehouses]] } : {};

	frappe.ui.form.on("Stock Entry", {
		async setup(frm) {
			const ctx = await get_context();
			if (!ctx.warehouses) return;
			const query = permitted_query(ctx);
			const apply = () => {
				const r = restricted(frm.doc.purpose);
				frm.set_query("from_warehouse", r.source ? query : () => ({}));
				frm.set_query("to_warehouse", r.target ? query : () => ({}));
				frm.set_query("s_warehouse", "items", r.source ? query : () => ({}));
				frm.set_query("t_warehouse", "items", r.target ? query : () => ({}));
			};
			frm.__apply_warehouse_filters = apply;
			apply();
		},

		purpose(frm) {
			frm.__apply_warehouse_filters && frm.__apply_warehouse_filters();
		},

		async onload(frm) {
			if (!frm.is_new() || frm.doc.docstatus !== 0) return;
			const ctx = await get_context();
			if (!ctx.warehouse) return;

			const purpose = frm.doc.purpose;
			// the user's own warehouse is where stock leaves from, or arrives at on a receipt
			const field = purpose === "Material Receipt" ? "to_warehouse" : "from_warehouse";
			if (!frm.doc[field]) await frm.set_value(field, ctx.warehouse);
			// a transfer to the same warehouse is never meant: leave the target for the user to pick
			if (purpose === "Material Transfer" && frm.doc.to_warehouse === frm.doc.from_warehouse) {
				await frm.set_value("to_warehouse", null);
			}
		},
	});

	frappe.ui.form.on("Stock Entry Detail", {
		async items_add(frm, cdt, cdn) {
			const ctx = await get_context();
			const row = locals[cdt][cdn];
			if (ctx.cost_center && !row.cost_center) frappe.model.set_value(cdt, cdn, "cost_center", ctx.cost_center);
		},
	});
})();
