frappe.ui.form.on("Project Expense", {
	setup(frm) {
		frm.set_query("expense_type", "items", () => ({ filters: { disabled: 0 } }));
		frm.set_query("cwip_account", () => ({
			filters: { company: frm.doc.company, account_type: "Capital Work in Progress", is_group: 0 },
		}));
	},

	refresh(frm) {
		if (frm.doc.docstatus === 1 && !frm.doc.journal_entry) {
			frm.add_custom_button(__("Create Journal Entry"), () => {
				frappe.prompt(
					{
						fieldname: "credit_account",
						fieldtype: "Link",
						options: "Account",
						label: __("Credit Account"),
						reqd: 1,
						description: __("The account the expense is paid or payable from."),
						get_query: () => ({ filters: { company: frm.doc.company, is_group: 0 } }),
					},
					(values) =>
						frm
							.call("create_journal_entry", { credit_account: values.credit_account })
							.then((r) => r.message && frappe.set_route("Form", "Journal Entry", r.message)),
					__("Book to Accounts"),
					__("Create")
				);
			});
		}
	},

	project(frm) {
		if (!frm.doc.project) return;
		frappe.db.get_value("Company", frm.doc.company, "capital_work_in_progress_account").then((r) => {
			if (r.message && !frm.doc.cwip_account) frm.set_value("cwip_account", r.message.capital_work_in_progress_account);
		});
	},
});

frappe.ui.form.on("Project Expense Item", {
	amount(frm) {
		frm.set_value("total_amount", (frm.doc.items || []).reduce((sum, r) => sum + (r.amount || 0), 0));
	},
	items_remove(frm) {
		frm.set_value("total_amount", (frm.doc.items || []).reduce((sum, r) => sum + (r.amount || 0), 0));
	},
});
