// Budget availability for Material Request and Purchase Order (CAPEX / Inventory budgets).
(function () {
	function show_budget(frm) {
		frappe.call({
			method: "gdl_custom_app.gdl_budget.integration.get_budget_status",
			args: { doc: frm.doc },
			freeze: true,
			callback(r) {
				const res = r.message || {};
				if (!(res.rows || []).length) {
					frappe.msgprint(__("None of the items on this document are charged to a CAPEX or Inventory budget."));
					return;
				}
				const fmt = (v) => format_currency(v, res.currency);
				const rows = res.rows
					.map(
						(d) => `<tr class="${d.exceeds ? "text-danger" : ""}">
							<td>${d.budget_category}</td><td>${d.cost_center}</td><td>${d.gl_account}</td>
							<td class="text-right">${fmt(d.approved)}</td><td class="text-right">${fmt(d.actual)}</td>
							<td class="text-right">${fmt(d.commitment)}</td><td class="text-right">${fmt(d.available)}</td>
							<td class="text-right"><b>${fmt(d.requested)}</b></td></tr>`
					)
					.join("");
				const html = `<div style="overflow-x:auto"><table class="table table-bordered table-sm" style="font-size:12px"><thead><tr>
						<th>${__("Category")}</th><th>${__("Cost Center")}</th><th>${__("GL Account")}</th>
						<th class="text-right">${__("Approved")}</th><th class="text-right">${__("Actual")}</th>
						<th class="text-right">${__("Commitment")}</th><th class="text-right">${__("Available")}</th>
						<th class="text-right">${__("This Document")}</th></tr></thead><tbody>${rows}</tbody></table></div>
						<p class="text-muted small">${__("Rows in red exceed the available budget.")}</p>`;
				new frappe.ui.Dialog({
					title: __("Budget Availability"),
					size: "extra-large",
					fields: [{ fieldtype: "HTML", fieldname: "budget_table", options: html }],
				}).show();
			},
		});
	}

	const handler = {
		refresh(frm) {
			if (frm.doc.docstatus === 2) return;
			frm.add_custom_button(__("Check Budget"), () => show_budget(frm), __("Budget"));
		},
	};
	frappe.ui.form.on("Material Request", handler);
	frappe.ui.form.on("Purchase Order", handler);
})();
