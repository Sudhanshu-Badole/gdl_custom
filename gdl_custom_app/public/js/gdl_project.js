// GDL Project: Project Type (drives the Project ID), lifecycle dialogs, reason for date changes, BOQ tab.
(function () {
	const PRE_APPROVAL = ["Draft", "Proposed"];
	// workflow action -> fields to capture before it runs
	const ACTION_FIELDS = {
		"Put On Hold": [
			{ fieldname: "custom_hold_reason", fieldtype: "Small Text", label: __("Reason for Hold"), reqd: 1 },
			{
				fieldname: "custom_expected_resumption_date",
				fieldtype: "Date",
				label: __("Expected Resumption Date"),
				reqd: 1,
			},
		],
		Close: [
			{
				fieldname: "custom_closure_remarks",
				fieldtype: "Small Text",
				label: __("Closure Review Remarks"),
				reqd: 1,
				description: __("Outcome of the completion review: deliverables, open issues, handover."),
			},
		],
		"Cancel Project": [
			{ fieldname: "custom_cancellation_reason", fieldtype: "Small Text", label: __("Cancellation Reason"), reqd: 1 },
		],
	};

	function dates_changed(frm) {
		const saved = frm._gdl_saved_dates || [];
		return saved[0] !== frm.doc.expected_start_date || saved[1] !== frm.doc.expected_end_date;
	}

	function toggle_date_reason(frm) {
		const needs_reason =
			frm.doc.custom_is_gdl_project &&
			!PRE_APPROVAL.includes(frm.doc.custom_project_stage || "Draft") &&
			!frm.is_new() &&
			dates_changed(frm);
		frm.toggle_reqd("custom_schedule_change_reason", needs_reason);
		if (needs_reason) {
			frappe.show_alert({ message: __("The dates were approved: enter the Reason for Date Change."), indicator: "orange" });
		}
	}

	function render_boq(frm) {
		const field = frm.get_field("custom_boq_html");
		if (!field || !frm.doc.custom_is_gdl_project || frm.is_new()) return;
		frappe
			.xcall("gdl_custom_app.gdl_project.project.get_boq_summary", { project: frm.doc.name })
			.then((res) => field.$wrapper.html(boq_html(frm, res)));
	}

	function boq_html(frm, res) {
		const esc = frappe.utils.escape_html;
		const fmt = (v) => format_currency(v, res.currency);
		const new_btn = `<button class="btn btn-xs btn-default gdl-new-boq">${__("New BOQ")}</button>`;
		if (!(res.boqs || []).length) {
			return `<div class="text-muted" style="margin: 10px 0">${__("No BOQ yet.")} ${new_btn}</div>`;
		}
		const boq_rows = res.boqs
			.map(
				(b) => `<tr>
					<td><a href="/app/project-boq/${encodeURIComponent(b.name)}">${esc(b.name)}</a><br>
						<span class="text-muted small">${esc(b.boq_title || "")}</span></td>
					<td>${esc(b.segregation)}</td><td>${esc(__(b.workflow_state || ""))}</td>
					<td class="text-right">${fmt(b.total_amount)}</td><td class="text-right">${fmt(b.ordered_amount)}</td>
					<td class="text-right">${fmt(b.billed_amount)}</td></tr>`
			)
			.join("");
		let group_rows = "";
		let segregation = null;
		(res.groups || []).forEach((g) => {
			if (g.segregation !== segregation) {
				segregation = g.segregation;
				group_rows += `<tr class="active"><td colspan="5"><b>${esc(segregation)}</b></td></tr>`;
			}
			group_rows += `<tr><td style="padding-left: 20px">${esc(g.item_group || __("(No Item Group)"))}</td>
				<td class="text-right">${g.line_count}</td><td class="text-right">${fmt(g.amount)}</td>
				<td class="text-right">${fmt(g.ordered)}</td><td class="text-right">${fmt(g.billed)}</td></tr>`;
		});
		return `<div style="margin: 10px 0">
			<div class="flex justify-between align-center" style="margin-bottom: 8px">
				<b>${__("Bills of Quantities")}</b>${new_btn}</div>
			<table class="table table-bordered table-sm" style="font-size: 12px"><thead><tr>
				<th>${__("BOQ")}</th><th>${__("Segregation")}</th><th>${__("Status")}</th>
				<th class="text-right">${__("BOQ Amount")}</th><th class="text-right">${__("Ordered")}</th>
				<th class="text-right">${__("Billed")}</th></tr></thead><tbody>${boq_rows}</tbody></table>
			${
				group_rows
					? `<b>${__("Approved BOQs by Item Group")}</b>
				<table class="table table-bordered table-sm" style="font-size: 12px; margin-top: 8px"><thead><tr>
					<th>${__("Segregation / Item Group")}</th><th class="text-right">${__("Lines")}</th>
					<th class="text-right">${__("BOQ Amount")}</th><th class="text-right">${__("Ordered")}</th>
					<th class="text-right">${__("Billed")}</th></tr></thead><tbody>${group_rows}</tbody></table>`
					: ""
			}</div>`;
	}

	frappe.ui.form.on("Project", {
		setup(frm) {
			frm.set_query("custom_cwip_account", () => ({
				filters: { company: frm.doc.company, account_type: "Capital Work in Progress", is_group: 0 },
			}));
			frm.set_query("project_type", () => ({ filters: { custom_type_code: ["is", "set"] } }));
		},

		refresh(frm) {
			frm._gdl_saved_dates = [frm.doc.expected_start_date, frm.doc.expected_end_date];
			frm.toggle_reqd("project_type", frm.is_new());
			frm.set_df_property("project_type", "read_only", frm.doc.custom_is_gdl_project ? 1 : 0);
			// the Project Stage drives the status of a GDL project
			frm.set_df_property("status", "read_only", frm.doc.custom_is_gdl_project ? 1 : 0);
			toggle_date_reason(frm);
			render_boq(frm);
			frm.get_field("custom_boq_html")?.$wrapper.off("click.gdl").on("click.gdl", ".gdl-new-boq", () =>
				frappe.new_doc("Project BOQ", { project: frm.doc.name })
			);
			if (frm.doc.custom_is_gdl_project && !frm.is_new()) {
				frm.add_custom_button(__("Project BOQ"), () => frappe.new_doc("Project BOQ", { project: frm.doc.name }), __("Create"));
			}
		},

		expected_start_date: toggle_date_reason,
		expected_end_date: toggle_date_reason,

		before_workflow_action(frm) {
			const fields = ACTION_FIELDS[frm.selected_workflow_action];
			if (!fields) return;
			// apply_workflow reloads the project from the database, so the answers are saved first
			return new Promise((resolve) => {
				frappe.dom.unfreeze();
				const dialog = new frappe.ui.Dialog({
					title: __(frm.selected_workflow_action),
					fields: fields.map((df) => Object.assign({ default: frm.doc[df.fieldname] }, df)),
					primary_action_label: __(frm.selected_workflow_action),
					primary_action(values) {
						dialog.hide();
						// an unchanged form is not saved (frm.save() would never settle)
						frm.set_value(values)
							.then(() => (frm.is_dirty() ? frm.save() : null))
							.then(() => resolve());
					},
				});
				dialog.show();
			});
		},
	});
})();
