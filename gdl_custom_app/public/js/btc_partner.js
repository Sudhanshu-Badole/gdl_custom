// Stock Entry rows: the Partner fields only offer suppliers with Alias BTC (btc/partners.py checks again on save).
frappe.ui.form.on("Stock Entry", {
	setup(frm) {
		["partner", "to_partner"].forEach((field) => {
			frm.set_query(field, "items", () => ({
				query: "gdl_custom_app.btc.partners.partner_query",
			}));
		});
	},
});
