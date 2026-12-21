const HR_ROLES = ["System Manager", "HR Manager", "HR User"];

frappe.ui.form.on("Employee Nomination", {
	setup(frm) {
		// an employee sees and files only their own record; HR can pick anyone
		frm.set_query("employee", () =>
			HR_ROLES.some((role) => frappe.user.has_role(role)) ? {} : { filters: { user_id: frappe.session.user } }
		);
	},

	setup_nominee_query(frm) {
		// the nominee is picked from the Employee master; the employee cannot nominate themselves
		frm.set_query("nominee_employee", "nominees", () => ({
			filters: { name: ["!=", frm.doc.employee || ""], status: "Active" },
		}));
	},

	onload(frm) {
		frm.trigger("setup_nominee_query");
		if (frm.is_new() && !frm.doc.employee) {
			frappe.db
				.get_value("Employee", { user_id: frappe.session.user, status: "Active" }, "name")
				.then((r) => {
					if (r.message && r.message.name) frm.set_value("employee", r.message.name);
				});
		}
	},

	employee(frm) {
		// a new nomination starts from the nominees already on the Employee master
		if (!frm.is_new() || !frm.doc.employee || (frm.doc.nominees || []).length) return;
		frappe
			.xcall("gdl_custom_app.gdl_hr.doctype.employee_nomination.employee_nomination.get_master_nominees", {
				employee: frm.doc.employee,
			})
			.then((rows) => {
				if (!rows || !rows.length) return;
				rows.forEach((row) => frm.add_child("nominees", row));
				frm.refresh_field("nominees");
				frm.set_value(
					"total_share",
					Math.round(rows.reduce((sum, r) => sum + (r.share_percent || 0), 0) * 100) / 100
				);
				frappe.show_alert({ message: __("Nominees loaded from the Employee master. Check them before saving."), indicator: "blue" });
			});
	},

	refresh(frm) {
		frm.dashboard.clear_headline();
		if (frm.doc.total_share && frm.doc.total_share !== 100) {
			frm.dashboard.set_headline_alert(
				__("The shares total {0}%. They must total exactly 100% before you submit.", [frm.doc.total_share]),
				"orange"
			);
		}
	},
});

frappe.ui.form.on("Employee Nominee", {
	share_percent(frm) {
		const total = (frm.doc.nominees || []).reduce((sum, row) => sum + (row.share_percent || 0), 0);
		frm.set_value("total_share", Math.round(total * 100) / 100);
	},
	nominees_remove(frm) {
		const total = (frm.doc.nominees || []).reduce((sum, row) => sum + (row.share_percent || 0), 0);
		frm.set_value("total_share", Math.round(total * 100) / 100);
	},
});
