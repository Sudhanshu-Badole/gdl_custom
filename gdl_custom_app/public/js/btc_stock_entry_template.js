// Stock Entry field templates: a BTC entry type shows only the BTC fields it needs, every other entry type shows
// none of them. Server-side rules: gdl_custom_app/btc/entry_types.py (type vs rows) and btc/receipts.py.
(() => {
	const TRANSFER_TYPE = "BTC Transfer";
	const ISSUE_TYPES = ["BTC Issue", "BTC Material Issue"]; // BTC issues, incl. the network fee of a transfer
	const RECEIPT_TYPES = [
		"BTC Mining",
		"BTC Premium Received",
		"BTC Put Exercised",
		"Mining",
		"Premium Received",
		"Put Exercised",
	];

	// BTC-only fields of a Stock Entry row, by what each template needs
	const ROW_FIELDS = {
		transfer: [
			"zone", "to_zone", "wallet", "to_wallet", "partner", "to_partner", "custom_balance",
			"custom_transfer_status", "custom_expiry_date", "custom_fee_qty", "custom_fee_rate",
		],
		receipt: ["to_zone", "to_wallet", "to_partner", "custom_usd_rate"],
		issue: ["zone", "wallet", "custom_balance", "custom_issue_fee_rate"],
	};
	const ALL_BTC_ROW_FIELDS = [
		...new Set([
			...ROW_FIELDS.transfer,
			...ROW_FIELDS.receipt,
			"custom_issue_fee_rate",
			"custom_wallet_custodian",
			"custom_to_wallet_custodian",
		]),
	];
	// ordinary stock fields a BTC row has no use for
	const NORMAL_ONLY_ROW_FIELDS = [
		"batch_no", "serial_no", "use_serial_batch_fields", "serial_and_batch_bundle", "bom_no", "is_finished_item",
		"is_scrap_item", "allow_alternative_item", "retain_sample", "quality_inspection", "set_basic_rate_manually",
	];
	// Columns of the item table (about ten fit). The grid reads them from the user's saved column settings, so the
	// template swaps those in memory for the form's lifetime (never saved) and puts them back for other types.
	const COLUMNS = {
		transfer: [
			["item_code", 2], ["qty", 1], ["zone", 1], ["wallet", 1], ["to_zone", 1], ["to_wallet", 1],
			["custom_transfer_status", 1], ["custom_fee_qty", 1], ["custom_fee_rate", 1],
		],
		receipt: [
			["item_code", 2], ["qty", 1], ["custom_usd_rate", 1], ["basic_rate", 1], ["to_zone", 1],
			["to_wallet", 1], ["to_partner", 1], ["amount", 1],
		],
		issue: [["item_code", 2], ["qty", 1], ["zone", 1], ["wallet", 1], ["custom_issue_fee_rate", 1], ["expense_account", 2]],
	};
	const HEADER_FIELDS = {
		transfer: ["custom_usd_btn_rate", "custom_fee_stock_entry", "custom_fee_charge_for"],
		receipt: ["custom_usd_btn_rate", "custom_revenue_account"],
		issue: ["custom_usd_btn_rate", "custom_fee_charge_for"],
	};

	const template_of = (entry_type) =>
		entry_type === TRANSFER_TYPE
			? "transfer"
			: ISSUE_TYPES.includes(entry_type)
				? "issue"
				: RECEIPT_TYPES.includes(entry_type)
					? "receipt"
					: null;

	const set_grid_columns = (frm, template) => {
		const user_settings = (frappe.model.user_settings[frm.doctype] ||= {});
		const grid_view = (user_settings.GridView ||= {});
		const key = "Stock Entry Detail";
		frm.__saved_item_columns ||= JSON.parse(JSON.stringify(grid_view[key] || []));
		grid_view[key] = template
			? COLUMNS[template].map(([fieldname, columns]) => ({ fieldname, columns }))
			: frm.__saved_item_columns.filter((c) => !ALL_BTC_ROW_FIELDS.includes(c.fieldname));
	};

	const apply_template = (frm) => {
		const template = template_of(frm.doc.stock_entry_type);
		const grid = frm.fields_dict.items && frm.fields_dict.items.grid;
		if (!grid) return;

		const show = new Set(template ? ROW_FIELDS[template] : []);
		const set = (field, visible) => {
			if (!grid.get_docfield(field)) return;
			grid.update_docfield_property(field, "hidden", visible ? 0 : 1);
			// the BTC fields of the template also become columns of the item table
			if (show.has(field)) grid.update_docfield_property(field, "in_list_view", 1);
		};
		ALL_BTC_ROW_FIELDS.forEach((field) => set(field, show.has(field)));
		NORMAL_ONLY_ROW_FIELDS.forEach((field) => {
			if (grid.get_docfield(field)) grid.update_docfield_property(field, "hidden", template ? 1 : 0);
		});
		set_grid_columns(frm, template);
		grid.reset_grid();

		const header_show = new Set(template ? HEADER_FIELDS[template] : []);
		const all_header = [...new Set([...HEADER_FIELDS.transfer, ...HEADER_FIELDS.receipt, ...HEADER_FIELDS.issue])];
		all_header.forEach((field) => {
			if (frm.fields_dict[field]) frm.toggle_display(field, header_show.has(field));
		});
	};

	// show the USD to BTN rate as soon as the type and date are known (it is also set again on save)
	const show_btn_rate = (frm) => {
		if (frm.doc.docstatus !== 0 || !template_of(frm.doc.stock_entry_type) || !frm.doc.posting_date) return;
		frappe
			.xcall("gdl_custom_app.btc.exchange.get_btn_rate_for_form", {
				posting_date: frm.doc.posting_date,
				side: template_of(frm.doc.stock_entry_type) === "receipt" ? "for_buying" : "for_selling",
			})
			.then((rate) => {
				if (flt(rate) && flt(rate) !== flt(frm.doc.custom_usd_btn_rate)) frm.set_value("custom_usd_btn_rate", rate);
				if (!flt(rate)) {
					frappe.show_alert({
						message: __("No USD to BTN rate in Currency Exchange for {0}.", [frm.doc.posting_date]),
						indicator: "orange",
					});
				}
			});
	};

	frappe.ui.form.on("Stock Entry", {
		refresh(frm) {
			apply_template(frm);
			show_btn_rate(frm);
		},
		stock_entry_type(frm) {
			apply_template(frm);
			show_btn_rate(frm);
		},
		posting_date: show_btn_rate,
		onload_post_render: apply_template,
	});
})();
