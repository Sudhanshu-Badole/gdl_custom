// Project BOQ: lines from BOQ Templates or an Excel / CSV file, a summary by Item Group, and Material Request /
// Purchase Order / Purchase Invoice from an approved BOQ.
frappe.ui.form.on("Project BOQ", {
	setup(frm) {
		frm.set_query("project", () => ({
			filters: { custom_is_gdl_project: 1, custom_project_stage: ["not in", ["Closed", "Cancelled"]] },
		}));
		frm.set_query("cwip_account", () => ({
			filters: { company: frm.doc.company, account_type: "Capital Work in Progress", is_group: 0 },
		}));
		frm.set_query("cost_center", () => ({ filters: { company: frm.doc.company, is_group: 0 } }));
		frm.set_query("task", "items", () => ({ filters: { project: frm.doc.project } }));
		frm.set_query("item_code", "items", item_group_query(frm));
	},

	segregation: load_item_groups,

	refresh(frm) {
		if (frm._allowed_item_groups === undefined) load_item_groups(frm);
		render_summary(frm);
		if (frm.doc.docstatus === 0) {
			const group = __("Get Items From");
			frm.add_custom_button(__("BOQ Template"), () => get_from_templates(frm), group);
			frm.add_custom_button(__("Excel / CSV File"), () => upload_items(frm), group);
			frm.add_custom_button(
				__("Download Upload Template"),
				() => window.open("/api/method/gdl_custom_app.gdl_project.boq.download_upload_template"),
				group
			);
		}
		if (frm.doc.docstatus === 1 && (frm.doc.items || []).some((d) => flt(d.balance_qty) > 0)) {
			const make = (method) =>
				frappe.model.open_mapped_doc({ method: `gdl_custom_app.gdl_project.procurement.${method}`, frm });
			const group = __("Create");
			frm.add_custom_button(__("Material Request"), () => make("make_material_request"), group);
			frm.add_custom_button(__("Purchase Order"), () => make("make_purchase_order"), group);
			frm.add_custom_button(__("Purchase Invoice"), () => make("make_purchase_invoice"), group);
			frm.page.set_inner_btn_group_as_primary(group);
		}
	},
});

frappe.ui.form.on("Project BOQ Detail", {
	item_code(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.item_code) return;
		frappe.db.get_value("Item", row.item_code, "stock_uom").then((r) => {
			if (r.message) frappe.model.set_value(cdt, cdn, "uom", r.message.stock_uom);
		});
	},
	qty: update_amount,
	rate: update_amount,
	items_remove(frm) {
		update_total(frm);
		render_summary(frm);
	},
});

function update_amount(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	frappe.model.set_value(cdt, cdn, "amount", flt(row.qty) * flt(row.rate));
	update_total(frm);
	render_summary(frm);
}

function update_total(frm) {
	frm.set_value(
		"total_amount",
		(frm.doc.items || []).reduce((sum, d) => sum + flt(d.amount), 0)
	);
}

function add_lines(frm, lines, replace) {
	if (replace) frm.clear_table("items");
	// drop the empty rows a new form starts with
	frm.doc.items = (frm.doc.items || []).filter((d) => d.item_code);
	lines.forEach((line) => {
		const row = frm.add_child("items");
		Object.assign(row, line, { amount: flt(line.qty) * flt(line.rate) });
	});
	frm.doc.items.forEach((d, i) => (d.idx = i + 1));
	frm.refresh_field("items");
	update_total(frm);
	render_summary(frm);
}

function ask_and_add(frm, lines) {
	const existing = (frm.doc.items || []).filter((d) => d.item_code).length;
	if (!existing) {
		add_lines(frm, lines, false);
		return;
	}
	frappe.confirm(
		__("Replace the {0} existing lines? Choose No to add the new lines below them.", [existing]),
		() => add_lines(frm, lines, true),
		() => add_lines(frm, lines, false)
	);
}

function get_from_templates(frm) {
	if (!frm.doc.segregation) {
		frappe.msgprint(__("Select the Segregation first."));
		return;
	}
	new frappe.ui.form.MultiSelectDialog({
		doctype: "BOQ Template",
		target: frm,
		setters: { segregation: frm.doc.segregation },
		get_query() {
			return { filters: { disabled: 0, segregation: frm.doc.segregation } };
		},
		action(selections) {
			if (!selections.length) return;
			this.dialog.hide();
			frappe
				.xcall("gdl_custom_app.gdl_project.boq.get_template_items", {
					templates: selections,
					segregation: frm.doc.segregation,
				})
				.then((lines) => ask_and_add(frm, lines));
		},
	});
}

function upload_items(frm) {
	if (!frm.doc.segregation) {
		frappe.msgprint(__("Select the Segregation first."));
		return;
	}
	new frappe.ui.FileUploader({
		allow_multiple: false,
		restrictions: { allowed_file_types: [".xlsx", ".csv"] },
		on_success(file) {
			frappe
				.xcall(
					"gdl_custom_app.gdl_project.boq.import_boq_items",
					{ file_url: file.file_url, segregation: frm.doc.segregation },
					"POST",
					{ freeze: true, freeze_message: __("Reading BOQ lines...") }
				)
				.then((res) => {
					ask_and_add(frm, res.items);
					if (res.created.length) {
						frappe.msgprint({
							title: __("New Items Created"),
							message: __("{0} items were not in the Item master and were created: {1}", [
								res.created.length,
								res.created.join(", "),
							]),
							indicator: "blue",
						});
					}
				});
		},
	});
}

// Lines grouped by Item Group with 1 / 1.1 numbering and group totals, as BOQs are usually laid out.
function render_summary(frm) {
	const field = frm.get_field("group_summary");
	if (!field) return;
	const items = (frm.doc.items || []).filter((d) => d.item_code);
	if (!items.length) {
		field.$wrapper.html("");
		return;
	}
	const esc = frappe.utils.escape_html;
	const currency = erpnext.get_currency(frm.doc.company);
	const fmt = (v) => format_currency(v, currency);
	const submitted = frm.doc.docstatus === 1;
	const groups = [];
	const by_name = {};
	items.forEach((d) => {
		const name = d.item_group || __("(No Item Group)");
		if (!by_name[name]) groups.push((by_name[name] = { name, rows: [] }));
		by_name[name].rows.push(d);
	});

	const extra_head = submitted
		? `<th class="text-right">${__("Ordered")}</th><th class="text-right">${__("Billed")}</th>
			<th class="text-right">${__("Balance")}</th>`
		: "";
	const cols = submitted ? 9 : 6;
	let body = "";
	let grand = 0;
	groups.forEach((g, gi) => {
		let total = 0;
		body += `<tr class="active"><td><b>${gi + 1}</b></td><td colspan="${cols - 1}"><b>${esc(g.name)}</b></td></tr>`;
		g.rows.forEach((d, ri) => {
			total += flt(d.amount);
			const extra = submitted
				? `<td class="text-right">${flt(d.ordered_qty)}</td><td class="text-right">${flt(d.billed_qty)}</td>
					<td class="text-right">${flt(d.balance_qty)}</td>`
				: "";
			body += `<tr><td>${gi + 1}.${ri + 1}</td><td>${esc(d.item_name || d.item_code)}</td>
				<td>${esc(d.uom || "")}</td><td class="text-right">${flt(d.qty)}</td>
				<td class="text-right">${fmt(d.rate)}</td><td class="text-right">${fmt(d.amount)}</td>${extra}</tr>`;
		});
		grand += total;
		body += `<tr><td></td><td colspan="4" class="text-right">${__("Total")}</td>
			<td class="text-right"><b>${fmt(total)}</b></td>${submitted ? "<td colspan='3'></td>" : ""}</tr>`;
	});
	body += `<tr><td></td><td colspan="4" class="text-right"><b>${__("Grand Total")}</b></td>
		<td class="text-right"><b>${fmt(grand)}</b></td>${submitted ? "<td colspan='3'></td>" : ""}</tr>`;

	field.$wrapper.html(`<div style="overflow-x: auto"><table class="table table-bordered table-sm" style="font-size: 12px">
		<thead><tr><th style="width: 50px">${__("Sl")}</th><th>${__("Item")}</th><th>${__("Unit")}</th>
			<th class="text-right">${__("Quantity")}</th><th class="text-right">${__("Rate")}</th>
			<th class="text-right">${__("Amount")}</th>${extra_head}</tr></thead>
		<tbody>${body}</tbody></table></div>`);
}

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
