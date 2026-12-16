// Asset Movement: the Target Cost Center follows the target location (Location > Cost Center) until the user picks another.
frappe.ui.form.on("Asset Movement Item", {
	target_location(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.target_location) return;
		frappe.db.get_value("Location", row.target_location, "custom_cost_center").then((r) => {
			const cost_center = r.message && r.message.custom_cost_center;
			if (cost_center) frappe.model.set_value(cdt, cdn, "custom_target_cost_center", cost_center);
		});
	},
});
