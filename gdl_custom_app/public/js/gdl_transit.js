// Stock Entry through Transit: Final Target Warehouse is asked for when the entry is added to transit, and the
// receiving entry (End Transit) fills its target from it.
frappe.ui.form.on("Stock Entry", {
	refresh(frm) {
		const transit = frm.doc.purpose === "Material Transfer" && frm.doc.add_to_transit;
		frm.toggle_display("custom_final_target_warehouse", !!transit || !!frm.doc.custom_final_target_warehouse);
		frm.toggle_reqd("custom_final_target_warehouse", !!transit);
		frm.set_df_property("custom_final_target_warehouse", "read_only", frm.doc.docstatus > 0 || frm.doc.outgoing_stock_entry ? 1 : 0);
		if (frm.is_new() && frm.doc.outgoing_stock_entry && !frm.doc.custom_final_target_warehouse) {
			frappe.db.get_value("Stock Entry", frm.doc.outgoing_stock_entry, "custom_final_target_warehouse").then((r) => {
				const final = r.message && r.message.custom_final_target_warehouse;
				if (!final) return;
				frm.set_value("custom_final_target_warehouse", final);
				(frm.doc.items || []).forEach((row) => {
					if (!row.t_warehouse) frappe.model.set_value(row.doctype, row.name, "t_warehouse", final);
				});
			});
		}
	},
	add_to_transit(frm) {
		frm.trigger("refresh");
	},
});
