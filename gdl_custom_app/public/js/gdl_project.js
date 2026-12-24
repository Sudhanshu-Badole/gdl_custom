// GDL Project: Project Type (drives the Project ID), lifecycle dialogs, reason for date changes, the dashboard cards
// and the Planning & Progress / BOQ / Budget & Cost / Issues & Risks tabs.
(function () {
	const PRE_APPROVAL = ["Planning"];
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
			!PRE_APPROVAL.includes(frm.doc.custom_project_stage || "Planning") &&
			!frm.is_new() &&
			dates_changed(frm);
		frm.toggle_reqd("custom_schedule_change_reason", needs_reason);
		if (needs_reason) {
			frappe.show_alert({ message: __("The dates were baselined at the start of execution: enter the Reason for Date Change."), indicator: "orange" });
		}
	}

	function propose_end_date(frm) {
		// a template with a planned duration also proposes the end date once the start date is known
		if (!frm.doc.project_template || !frm.is_new() || !frm.doc.expected_start_date || frm.doc.expected_end_date) return;
		frappe.db.get_value("Project Template", frm.doc.project_template, "custom_default_duration").then((r) => {
			const days = r.message && r.message.custom_default_duration;
			if (days) frm.set_value("expected_end_date", frappe.datetime.add_days(frm.doc.expected_start_date, days - 1));
		});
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
					<td class="text-right">${fmt(b.billed_amount)}</td><td class="text-right">${fmt(b.capitalized_amount)}</td></tr>`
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
				<th class="text-right">${__("Billed")}</th><th class="text-right">${__("Capitalized")}</th></tr></thead>
				<tbody>${boq_rows}</tbody></table>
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

	// ---- Dashboard and tab summaries (gdl_custom_app.gdl_project.overview.get_overview) ----------------------

	const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const date = (v) => (v ? frappe.datetime.str_to_user(String(v).slice(0, 10)) : ""); // Task dates are datetimes in v16
	const link = (doctype, name, label) =>
		`<a href="/app/${frappe.router.slug(doctype)}/${encodeURIComponent(name)}">${esc(label || name)}</a>`;
	// list filters go in the query string; list conditions such as ["in", [...]] as JSON
	const list_link = (doctype, filters, label) => {
		const query = Object.entries(filters)
			.map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(typeof v === "object" ? JSON.stringify(v) : v)}`)
			.join("&");
		return `<a class="small" href="/app/${frappe.router.slug(doctype)}?${query}">${label}</a>`;
	};
	const pill = (text, color) => `<span class="indicator-pill ${color}">${esc(__(text))}</span>`;
	const MILESTONE_COLOR = { Achieved: "green", "Achieved Late": "orange", Delayed: "red", Due: "orange", Upcoming: "blue" };

	function render_overview(frm) {
		if (!frm.doc.custom_is_gdl_project || frm.is_new()) return;
		frappe.xcall("gdl_custom_app.gdl_project.overview.get_overview", { project: frm.doc.name }).then((data) => {
			render_cards(frm, data);
			frm.get_field("custom_planning_html")?.$wrapper.html(planning_html(frm, data));
			frm.get_field("custom_budget_html")?.$wrapper.html(budget_html(frm, data));
			frm.get_field("custom_issues_html")?.$wrapper.html(issues_html(frm, data));
		});
	}

	function card(title, value, sub, color) {
		return `<div class="gdl-card" style="flex: 1 1 130px; min-width: 130px; border: 1px solid var(--border-color);
			border-radius: var(--border-radius-md); padding: 10px 12px; background: var(--card-bg)">
			<div class="text-muted small">${title}</div>
			<div style="font-size: 18px; font-weight: 600; ${color ? `color: var(--${color}-600)` : ""}">${value}</div>
			<div class="small text-muted">${sub || "&nbsp;"}</div></div>`;
	}

	function render_cards(frm, d) {
		const p = d.progress;
		const behind = p.variance < -5;
		const b = d.budget && d.budget.totals;
		const fmt = (v) => format_currency(v, d.currency);
		const m = d.next_milestone;
		const approvals = d.pending_approvals || [];
		const cards = [
			card(
				__("Overall Progress"),
				`${p.actual}%`,
				__("Planned {0}% ({1}{2})", [p.planned, p.variance > 0 ? "+" : "", p.variance]),
				behind ? "red" : p.variance < 0 ? "orange" : "green"
			),
			card(
				__("Budget Used"),
				b && b.revised ? `${b.used_percent}%` : b && b.used ? fmt(b.used) : __("No budget"),
				b ? __("{0} of {1}", [fmt(b.used), fmt(b.revised)]) : "",
				!b || !b.revised ? null : b.used_percent > 100 ? "red" : b.used_percent >= 90 ? "orange" : "green"
			),
			card(
				__("Next Milestone"),
				m ? date(m.planned) : __("None"),
				m ? `${esc(m.subject)} · ${esc(__(m.status === "Delayed" ? "Delayed" : "On time"))}` : "",
				m && m.status === "Delayed" ? "red" : null
			),
			card(
				__("Pending Approvals"),
				approvals.length,
				approvals.length
					? approvals.slice(0, 2).map((a) => link(a.doctype, a.name, `${__(a.doctype)}: ${__(a.state)}`)).join("<br>")
					: __("Nothing waiting for you"),
				approvals.length ? "orange" : null
			),
			card(
				__("Critical Issues"),
				d.issues.critical,
				d.issues.critical
					? list_link("Project Issue", { project: frm.doc.name, severity: ["in", ["Critical", "High"]] }, __("View"))
					: __("No high-priority matters"),
				d.issues.critical ? "red" : null
			),
		];
		// own field at the top of the Details tab: Frappe's form dashboard area sits in the Connections tab
		frm.get_field("custom_dashboard_html")?.$wrapper.html(
			`<div class="flex flex-wrap" style="gap: 10px; margin-bottom: 6px">${cards.join("")}</div>`
		);
	}

	function planning_html(frm, d) {
		const t = d.tasks;
		const new_task = `<button class="btn btn-xs btn-default gdl-new" data-doctype="Task">${__("New Task")}</button>`;
		const counts = [
			[__("Total"), t.total, {}],
			[__("Completed"), t.completed, { status: "Completed" }],
			[__("Ongoing"), t.ongoing, { status: ["in", ["Working", "Pending Review"]] }],
			[__("Overdue"), t.overdue, { exp_end_date: ["<", frappe.datetime.get_today()], status: ["not in", ["Completed", "Cancelled"]] }],
			[__("Not Started"), t.not_started, { status: "Open" }],
		]
			.map(
				([label, n, f]) =>
					`<td class="text-center">${list_link("Task", Object.assign({ project: frm.doc.name }, f), `<b style="font-size: 16px">${n}</b>`)}<br><span class="text-muted small">${label}</span></td>`
			)
			.join("");
		const milestones = d.milestones.length
			? d.milestones
					.map(
						(m) => `<tr><td>${link("Task", m.name, m.subject)}</td><td>${date(m.planned)}</td>
						<td>${date(m.completed_on)}</td><td>${esc(m.responsible || "")}</td>
						<td>${pill(m.status, MILESTONE_COLOR[m.status])}</td></tr>`
					)
					.join("")
			: `<tr><td colspan="5" class="text-muted">${__("No milestones yet: tick Is Milestone on the key tasks.")}</td></tr>`;
		const overdue = d.overdue_tasks
			.map(
				(o) => `<tr><td>${link("Task", o.name, o.subject)}</td><td>${date(o.due)}</td><td>${esc(__(o.status))}</td>
				<td>${esc(__(o.priority || ""))}</td><td>${esc(o.responsible || "")}</td></tr>`
			)
			.join("");
		return `<div style="margin: 10px 0">
			<div class="flex justify-between align-center" style="margin-bottom: 8px">
				<b>${__("Progress")}: ${d.progress.actual}% ${__("actual")} / ${d.progress.planned}% ${__("planned")}</b>
				<span>${new_task} ${list_link("Task", { project: frm.doc.name }, __("All Tasks"))} ·
				<a class="small" href="/app/task/view/gantt?project=${encodeURIComponent(frm.doc.name)}">${__("Gantt")}</a></span></div>
			<table class="table table-bordered table-sm"><tr>${counts}</tr></table>
			<b>${__("Milestones")}</b>
			<table class="table table-bordered table-sm" style="font-size: 12px; margin-top: 6px"><thead><tr>
				<th>${__("Milestone")}</th><th>${__("Planned")}</th><th>${__("Achieved On")}</th><th>${__("Responsible")}</th>
				<th>${__("Status")}</th></tr></thead><tbody>${milestones}</tbody></table>
			${
				overdue
					? `<b class="text-danger">${__("Overdue Tasks")}</b>
				<table class="table table-bordered table-sm" style="font-size: 12px; margin-top: 6px"><thead><tr>
					<th>${__("Task")}</th><th>${__("Due")}</th><th>${__("Status")}</th><th>${__("Priority")}</th>
					<th>${__("Responsible")}</th></tr></thead><tbody>${overdue}</tbody></table>`
					: ""
			}</div>`;
	}

	function budget_html(frm, d) {
		const b = d.budget;
		if (!b) return `<div class="text-muted" style="margin: 10px 0">${__("You cannot see the project budget.")}</div>`;
		const fmt = (v) => format_currency(v, d.currency);
		const actions = b.budget
			? `${link("Project Budget", b.budget, __("Open Budget"))} ·
				<a class="small gdl-new" data-doctype="Project Budget Revision" data-budget="${esc(b.budget)}" href="#">${__("Revise Budget")}</a>`
			: `<button class="btn btn-xs btn-default gdl-new" data-doctype="Project Budget">${__("New Project Budget")}</button>`;
		const expenses = `${list_link("Project Expense", { project: frm.doc.name }, __("Project Expenses"))} ·
			<a class="small gdl-new" data-doctype="Project Expense" href="#">${__("New Project Expense")}</a>`;
		const report = (name, label) =>
			`<a class="small" href="/app/query-report/${encodeURIComponent(name)}?project=${encodeURIComponent(frm.doc.name)}">${label}</a>`;
		const row = (r, bold) => {
			const color = r.revised && r.used_percent > 100 ? "red" : r.revised && r.used_percent >= 90 ? "orange" : "";
			const wrap = (v) => (bold ? `<b>${v}</b>` : v);
			return `<tr><td>${wrap(esc(r.category || __("Total")))}</td>
				<td class="text-right">${wrap(fmt(r.original))}</td>
				<td class="text-right">${Math.abs(flt(r.revised) - flt(r.original)) < 0.005 ? '<span class="text-muted">—</span>' : wrap(fmt(r.revised))}</td>
				<td class="text-right">${wrap(fmt(r.actual))}</td><td class="text-right">${wrap(fmt(r.committed))}</td>
				<td class="text-right">${wrap(fmt(r.remaining))}</td>
				<td class="text-right" style="${color ? `color: var(--${color}-600)` : ""}">${wrap(r.used_percent + "%")}</td></tr>`;
		};
		const body = b.rows.length
			? b.rows.map((r) => row(r)).join("") + row(Object.assign({ category: __("Total") }, b.totals), true)
			: `<tr><td colspan="7" class="text-muted">${__("No budget or cost yet.")}</td></tr>`;
		return `<div style="margin: 10px 0">
			<div class="flex justify-between align-center" style="margin-bottom: 8px">
				<b>${__("Budget vs Actual by Cost Category")}</b><span>${actions} · ${expenses}</span></div>
			<table class="table table-bordered table-sm" style="font-size: 12px"><thead><tr>
				<th>${__("Cost Category")}</th><th class="text-right">${__("Original")}</th>
				<th class="text-right">${__("Revised")}</th><th class="text-right">${__("Actual")}</th>
				<th class="text-right">${__("Committed")}</th><th class="text-right">${__("Remaining")}</th>
				<th class="text-right">${__("Used")}</th></tr></thead><tbody>${body}</tbody></table>
			<div class="small text-muted">${__("Used = actual cost + open purchase orders and unbooked project expenses. Remaining = budget − used. Revised is shown only for lines that were revised.")}</div>
			<div style="margin-top: 6px">${report("Project Budget Utilization", __("Budget Utilization by Fiscal Year"))} ·
				${report("BOQ vs Actual", __("BOQ vs Actual"))} · ${report("Project Procurement Status", __("Procurement Status"))}</div>
			</div>`;
	}

	function issues_html(frm, d) {
		const SEVERITY = { Critical: "red", High: "orange", Medium: "yellow", Low: "gray" };
		const rows = d.issues.open
			.map(
				(i) => `<tr><td>${link("Project Issue", i.name, i.subject)}</td><td>${esc(__(i.issue_type))}</td>
				<td>${pill(i.severity, SEVERITY[i.severity])}</td><td>${esc(__(i.status))}</td>
				<td>${esc(i.responsible || "")}</td><td>${date(i.due_date)}</td></tr>`
			)
			.join("");
		return `<div style="margin: 10px 0">
			<div class="flex justify-between align-center" style="margin-bottom: 8px">
				<b>${__("Open Issues and Risks")} (${d.issues.open.length})</b>
				<span><button class="btn btn-xs btn-default gdl-new" data-doctype="Project Issue">${__("New Issue / Risk")}</button>
				${list_link("Project Issue", { project: frm.doc.name }, __("All, including closed"))}</span></div>
			<table class="table table-bordered table-sm" style="font-size: 12px"><thead><tr>
				<th>${__("Subject")}</th><th>${__("Type")}</th><th>${__("Severity")}</th><th>${__("Status")}</th>
				<th>${__("Responsible")}</th><th>${__("Due")}</th></tr></thead>
				<tbody>${rows || `<tr><td colspan="6" class="text-muted">${__("No open issues or risks.")}</td></tr>`}</tbody></table></div>`;
	}

	function bind_new_buttons(frm) {
		["custom_planning_html", "custom_budget_html", "custom_issues_html"].forEach((fieldname) => {
			frm.get_field(fieldname)?.$wrapper.off("click.gdl").on("click.gdl", ".gdl-new", function (e) {
				e.preventDefault();
				const doctype = $(this).attr("data-doctype");
				const values =
					doctype === "Project Budget Revision" ? { project_budget: $(this).attr("data-budget") } : { project: frm.doc.name };
				frappe.new_doc(doctype, values);
			});
		});
	}

	frappe.ui.form.on("Project", {
		setup(frm) {
			frm.set_query("custom_cwip_account", () => ({
				filters: { company: frm.doc.company, account_type: "Capital Work in Progress", is_group: 0 },
			}));
			frm.set_query("project_type", () => ({ filters: { custom_type_code: ["is", "set"] } }));
		},

		project_template(frm) {
			if (!frm.doc.project_template || !frm.is_new()) return;
			frappe
				.xcall("gdl_custom_app.gdl_project.project.get_template_defaults", { template: frm.doc.project_template })
				.then((t) => {
					const fill = (field, value) => value && !frm.doc[field] && frm.set_value(field, value);
					fill("project_type", t.project_type);
					fill("priority", t.custom_priority);
					fill("cost_center", t.custom_cost_center);
					fill("custom_cwip_account", t.custom_cwip_account);
					if (t.custom_default_duration && frm.doc.expected_start_date && !frm.doc.expected_end_date) {
						frm.set_value("expected_end_date", frappe.datetime.add_days(frm.doc.expected_start_date, t.custom_default_duration - 1));
					}
				});
		},

		refresh(frm) {
			frm._gdl_saved_dates = [frm.doc.expected_start_date, frm.doc.expected_end_date];
			frm.toggle_reqd("project_type", frm.is_new());
			frm.set_df_property("project_type", "read_only", frm.doc.custom_is_gdl_project ? 1 : 0);
			// the Project Stage drives the status of a GDL project
			frm.set_df_property("status", "read_only", frm.doc.custom_is_gdl_project ? 1 : 0);
			toggle_date_reason(frm);
			render_boq(frm);
			render_overview(frm);
			bind_new_buttons(frm);
			frm.get_field("custom_boq_html")?.$wrapper.off("click.gdl").on("click.gdl", ".gdl-new-boq", () =>
				frappe.new_doc("Project BOQ", { project: frm.doc.name })
			);
			if (frm.doc.custom_is_gdl_project && !frm.is_new()) {
				const create = (doctype) => frappe.new_doc(doctype, { project: frm.doc.name });
				frm.add_custom_button(__("Project BOQ"), () => create("Project BOQ"), __("Create"));
				frm.add_custom_button(__("Task"), () => create("Task"), __("Create"));
				frm.add_custom_button(__("Project Budget"), () => create("Project Budget"), __("Create"));
				frm.add_custom_button(__("Project Expense"), () => create("Project Expense"), __("Create"));
				frm.add_custom_button(__("Issue / Risk"), () => create("Project Issue"), __("Create"));
			}
		},

		expected_start_date(frm) {
			toggle_date_reason(frm);
			propose_end_date(frm);
		},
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

// Task: the BOQ and the milestone are picked from the task's own project
frappe.ui.form.on("Task", {
	setup(frm) {
		frm.set_query("custom_boq", () => ({ filters: { project: frm.doc.project || "" } }));
		frm.set_query("custom_milestone", () => ({
			filters: { project: frm.doc.project || "", is_milestone: 1, name: ["!=", frm.doc.name || ""] },
		}));
	},
});
