app_name = "gdl_custom_app"
app_title = "Digital Asset Process"
app_publisher = "Sudhanshu Badole"
app_description = "GDL Customization"
app_email = "admin@corenex.in"
app_license = "mit"

# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
# Login page branding (scoped to /login inside the files)
web_include_css = "/assets/gdl_custom_app/css/gdl_login.css?v=2"
web_include_js = "/assets/gdl_custom_app/js/gdl_login.js"

add_to_apps_screen = [
	{
		"name": "gdl_custom_app",
		"logo": "/assets/gdl_custom_app/images/btc-inventory.svg",
		"title": "Digital Asset Process",
		"route": "/desk/btc-inventory",
		"has_permission": "gdl_custom_app.utils.btc_access.can_see_app",
	}
]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/gdl_custom_app/css/gdl_custom_app.css"
# app_include_js = "/assets/gdl_custom_app/js/gdl_custom_app.js"

# include js, css files in header of web template
# web_include_css = "/assets/gdl_custom_app/css/gdl_custom_app.css"
# web_include_js = "/assets/gdl_custom_app/js/gdl_custom_app.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "gdl_custom_app/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
doctype_js = {
	"Asset Movement": "public/js/gdl_asset_movement.js",
	"Project": "public/js/gdl_project.js",
	"Task": "public/js/gdl_project.js",
	"Employee": "public/js/gdl_employee.js",
	"Exit Interview": "public/js/gdl_exit_interview.js",
	"Employee Separation": "public/js/gdl_employee_separation.js",
	"Full and Final Statement": "public/js/gdl_full_and_final.js",
	"Stock Entry": [
		"public/js/btc_cost_center.js",
		"public/js/btc_defaults.js",
		"public/js/btc_balance.js",
		"public/js/btc_fee_links.js",
		"public/js/gdl_stock_access.js",
		"public/js/btc_partner.js",
		"public/js/btc_stock_entry_template.js",
		"public/js/gdl_transit.js",
	],
	"Sales Invoice": "public/js/btc_cost_center.js",
	"Delivery Note": ["public/js/btc_cost_center.js", "public/js/btc_balance.js", "public/js/btc_defaults.js"],
	"Purchase Receipt": ["public/js/btc_cost_center.js", "public/js/btc_defaults.js"],
	"Purchase Order": ["public/js/btc_defaults.js", "public/js/gdl_budget.js", "public/js/gdl_warehouse_cost_center.js"],
	"Material Request": ["public/js/gdl_budget.js", "public/js/gdl_warehouse_cost_center.js"],
	"Sales Order": "public/js/btc_defaults.js",
	"Stock Reconciliation": "public/js/btc_cost_center.js",
	"Item": "public/js/item_code.js",
	"Payment Entry": "public/js/btc_payment.js",
}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "gdl_custom_app/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "gdl_custom_app.utils.jinja_methods",
# 	"filters": "gdl_custom_app.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "gdl_custom_app.install.before_install"
# HRMS rewrites its workspaces on update: put the separation steps back in Tenure
after_migrate = ["gdl_custom_app.gdl_hr.workspace.apply"]

# after_install = "gdl_custom_app.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "gdl_custom_app.uninstall.before_uninstall"
# after_uninstall = "gdl_custom_app.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "gdl_custom_app.utils.before_app_install"
# after_app_install = "gdl_custom_app.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "gdl_custom_app.utils.before_app_uninstall"
# after_app_uninstall = "gdl_custom_app.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "gdl_custom_app.build.after_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "gdl_custom_app.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# Document Events
# ---------------
# Hook on document methods and events

# doc_events = {
# 	"*": {
# 		"on_update": "method",
# 		"on_cancel": "method",
# 		"on_trash": "method"
# 	}
# }

# Scheduled Tasks
# ---------------

scheduler_events = {
	"daily": [
		"gdl_custom_app.gdl_custom_app.doctype.btc_restriction.btc_restriction.expire_restrictions",
		"gdl_custom_app.gdl_custom_app.doctype.btc_cash_put.btc_cash_put.expire_cash_puts",
		"gdl_custom_app.gdl_hr.closure.close_due_separations",
		"gdl_custom_app.gdl_hr.promotion.send_reminders",
		"gdl_custom_app.gdl_project.alerts.daily",
	],
}

permission_query_conditions = {
	"Stock Entry": [
		"gdl_custom_app.utils.stock_access.get_permission_query_conditions",
		"gdl_custom_app.utils.btc_access.stock_entry_conditions",
	],
	"Stock Reconciliation": "gdl_custom_app.utils.btc_access.stock_reconciliation_conditions",
	"Delivery Note": "gdl_custom_app.utils.btc_access.delivery_note_conditions",
	"Sales Order": "gdl_custom_app.utils.btc_access.sales_order_conditions",
	"Sales Invoice": "gdl_custom_app.utils.btc_access.sales_invoice_conditions",
	"Purchase Order": "gdl_custom_app.utils.btc_access.purchase_order_conditions",
	"Purchase Receipt": "gdl_custom_app.utils.btc_access.purchase_receipt_conditions",
	"Purchase Invoice": "gdl_custom_app.utils.btc_access.purchase_invoice_conditions",
	"Stock Ledger Entry": "gdl_custom_app.utils.btc_access.stock_ledger_entry_conditions",
	"Separation Request": "gdl_custom_app.gdl_hr.doctype.separation_request.separation_request.get_permission_query_conditions",
	"Exit Interview Response": "gdl_custom_app.gdl_hr.doctype.exit_interview_response.exit_interview_response.get_permission_query_conditions",
	"Employee Nomination": "gdl_custom_app.gdl_hr.doctype.employee_nomination.employee_nomination.get_permission_query_conditions",
}

has_permission = {
	"Stock Entry": [
		"gdl_custom_app.utils.stock_access.has_permission",
		"gdl_custom_app.utils.btc_access.has_permission",
	],
	"Stock Reconciliation": "gdl_custom_app.utils.btc_access.has_permission",
	"Delivery Note": "gdl_custom_app.utils.btc_access.has_permission",
	"Sales Order": "gdl_custom_app.utils.btc_access.has_permission",
	"Sales Invoice": "gdl_custom_app.utils.btc_access.has_permission",
	"Purchase Order": "gdl_custom_app.utils.btc_access.has_permission",
	"Purchase Receipt": "gdl_custom_app.utils.btc_access.has_permission",
	"Purchase Invoice": "gdl_custom_app.utils.btc_access.has_permission",
	"Separation Request": "gdl_custom_app.gdl_hr.doctype.separation_request.separation_request.has_permission",
	"Exit Interview Response": "gdl_custom_app.gdl_hr.doctype.exit_interview_response.exit_interview_response.has_permission",
	"Employee Nomination": "gdl_custom_app.gdl_hr.doctype.employee_nomination.employee_nomination.has_permission",
}

# scheduler_events = {
# 	"all": [
# 		"gdl_custom_app.tasks.all"
# 	],
# 	"daily": [
# 		"gdl_custom_app.tasks.daily"
# 	],
# 	"hourly": [
# 		"gdl_custom_app.tasks.hourly"
# 	],
# 	"weekly": [
# 		"gdl_custom_app.tasks.weekly"
# 	],
# 	"monthly": [
# 		"gdl_custom_app.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "gdl_custom_app.install.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
# extend_doctype_class = {
# 	"Task": "gdl_custom_app.custom.task.CustomTaskMixin"
# }

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "gdl_custom_app.event.get_events"
# }
override_whitelisted_methods = {
	# Stock Ledger shows BTC quantities with 8 decimals
	"frappe.desk.query_report.run": "gdl_custom_app.overrides.query_report.run",
}
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "gdl_custom_app.task.get_dashboard_data"
# }
override_doctype_dashboards = {
	"Project": "gdl_custom_app.gdl_project.project.get_dashboard_data",
}

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["gdl_custom_app.utils.before_request"]
# after_request = ["gdl_custom_app.utils.after_request"]

# Job Events
# ----------
# before_job = ["gdl_custom_app.utils.before_job"]
# after_job = ["gdl_custom_app.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"gdl_custom_app.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []


required_apps = ["frappe", "erpnext", "hrms"]

# Cost Center auto-fill + BTC stock rules (gdl_custom_app/utils/btc.py). validate,
# so it edits the rows in the same save, before any stock/GL posting.
_btc = "gdl_custom_app.utils.btc.apply_btc_rules_and_cost_centers"
# GDL Project: BOQ rows on purchase documents (gdl_custom_app/gdl_project/procurement.py)
_boq = "gdl_custom_app.gdl_project.procurement"
# GDL Project: Cost Category on project cost rows, Project Budget warnings (gdl_project/cost_category.py, budget.py)
_cc = "gdl_custom_app.gdl_project.cost_category"
_budget_warning = "gdl_custom_app.gdl_project.budget.warn_purchase"
doc_events = {
	"Item": {"before_insert": "gdl_custom_app.utils.item_code.set_item_code"},
	"Stock Entry": {
		"before_validate": ["gdl_custom_app.btc.receipts.prepare_stock_entry", f"{_cc}.before_validate"],
		"validate": [
			_btc,
			"gdl_custom_app.btc.receipts.validate_receipt",
			"gdl_custom_app.btc.entry_types.validate_entry_type",
			"gdl_custom_app.btc.transfers.validate_transfer",
			"gdl_custom_app.utils.cost_center_transfer.validate_warehouse_cost_centers",
			"gdl_custom_app.btc.partners.validate",
			"gdl_custom_app.utils.transit.validate",
			"gdl_custom_app.utils.stock_access.validate",
			"gdl_custom_app.utils.stock_access.default_row_cost_center",
			"gdl_custom_app.utils.fee.validate_fee",
			"gdl_custom_app.btc.balance.set_row_balances",
			f"{_cc}.validate",
		],
		"before_submit": "gdl_custom_app.btc.transfers.validate_availability",
		"on_submit": [
			"gdl_custom_app.btc.receipts.post_usd_ledger",
			"gdl_custom_app.utils.transit.notify_arrival",
			"gdl_custom_app.btc.transfers.create_restrictions",
			"gdl_custom_app.utils.fee.create_fee_issue",
		],
		"on_cancel": [
			"gdl_custom_app.utils.fee.cancel_fee_issue",
			"gdl_custom_app.btc.transfers.cancel_restrictions",
			"gdl_custom_app.btc.receipts.reverse_usd_ledger",
		],
	},
	"Sales Invoice": {"validate": [_btc, "gdl_custom_app.btc.receipts.validate_sales_invoice"]},
	"Delivery Note": {
		"validate": ["gdl_custom_app.btc.receipts.validate_delivery_note", _btc, "gdl_custom_app.btc.balance.set_row_balances"],
		"before_submit": "gdl_custom_app.btc.receipts.validate_delivery_availability",
		"on_submit": "gdl_custom_app.btc.receipts.post_usd_ledger",
		"on_cancel": "gdl_custom_app.btc.receipts.reverse_usd_ledger",
	},
	"Sales Order": {"validate": "gdl_custom_app.btc.receipts.validate_sales_order"},
	"Asset Movement": {
		"validate": "gdl_custom_app.utils.asset_cost_center.validate",
		"on_submit": "gdl_custom_app.utils.asset_cost_center.on_submit",
		"before_cancel": "gdl_custom_app.utils.asset_cost_center.before_cancel",
		"on_cancel": "gdl_custom_app.utils.asset_cost_center.on_cancel",
	},
	"Payment Entry": {"before_validate": "gdl_custom_app.btc.receipts.set_btc_payment_amounts"},
	"Purchase Receipt": {
		"before_validate": f"{_cc}.before_validate",
		"validate": [
			"gdl_custom_app.btc.receipts.validate_purchase_receipt",
			_btc,
			"gdl_custom_app.gdl_budget.integration.validate_purchase_receipt",
			f"{_boq}.validate",
			f"{_cc}.validate",
		],
		"on_change": f"{_boq}.update_progress",
		"on_submit": [
			"gdl_custom_app.btc.receipts.post_usd_ledger",
			"gdl_custom_app.gdl_budget.integration.submit_purchase_receipt",
		],
		"on_cancel": [
			"gdl_custom_app.btc.receipts.reverse_usd_ledger",
			"gdl_custom_app.gdl_budget.integration.cancel_purchase_receipt",
		],
	},
	"Stock Reconciliation": {"validate": _btc},
	"Employee Separation": {
		"before_validate": "gdl_custom_app.gdl_hr.separation.fill_clearance_checklist",
		"validate": [
			"gdl_custom_app.gdl_hr.separation.refresh_notice_tracker",
			"gdl_custom_app.gdl_hr.separation.track_clearance_ticks",
		],
		"before_submit": "gdl_custom_app.gdl_hr.separation.require_all_cleared",
	},
	"Employee": {
		"before_naming": "gdl_custom_app.gdl_hr.employee_naming.set_employee_number",
		"validate": [
			"gdl_custom_app.gdl_hr.employee_naming.validate_employee_number",
			"gdl_custom_app.gdl_hr.promotion.validate",
		],
	},
	"Employee Promotion": {"on_submit": "gdl_custom_app.gdl_hr.promotion.on_promotion_submit"},
	"Exit Interview": {
		"validate": "gdl_custom_app.gdl_hr.exit_interview.validate_exit_interview",
		"on_update": "gdl_custom_app.gdl_hr.exit_interview.on_exit_interview_update",
	},
	"Task": {
		"validate": [
			"gdl_custom_app.gdl_hr.separation.require_clearance_attachment",
			"gdl_custom_app.gdl_project.tasks.validate",
		],
		"on_update": "gdl_custom_app.gdl_project.tasks.on_update",
		"after_delete": "gdl_custom_app.gdl_project.tasks.after_delete",
	},
	"Full and Final Statement": {
		"before_insert": "gdl_custom_app.gdl_hr.fnf.before_insert",
		"before_validate": "gdl_custom_app.gdl_hr.fnf.before_validate",
		"validate": "gdl_custom_app.gdl_hr.fnf.validate",
		"before_submit": "gdl_custom_app.gdl_hr.fnf.before_submit",
	},
	"Purchase Order": {
		"before_validate": [f"{_boq}.before_validate", f"{_cc}.before_validate"],
		"validate": [
			"gdl_custom_app.utils.warehouse_cost_center.set_row_cost_centers",
			"gdl_custom_app.gdl_budget.integration.validate_purchase_order_limit",
			"gdl_custom_app.overrides.purchase_order.validate",
			"gdl_custom_app.btc.receipts.validate_purchase_order",
			f"{_boq}.validate",
			f"{_cc}.validate",
			_budget_warning,
		],
		"before_submit": ["gdl_custom_app.gdl_budget.integration.check_purchase_order", f"{_boq}.before_submit"],
		"before_update_after_submit": [
			"gdl_custom_app.gdl_budget.integration.check_purchase_order",
			f"{_boq}.before_submit",
		],
		"on_change": f"{_boq}.update_progress",
		"on_submit": "gdl_custom_app.gdl_budget.integration.sync_purchase_order",
		"on_update_after_submit": "gdl_custom_app.gdl_budget.integration.sync_purchase_order",
		"on_cancel": "gdl_custom_app.gdl_budget.integration.sync_purchase_order",
	},
	"Material Request": {
		"before_validate": [f"{_boq}.before_validate", f"{_cc}.before_validate"],
		"validate": [
			"gdl_custom_app.utils.warehouse_cost_center.set_row_cost_centers",
			"gdl_custom_app.gdl_budget.integration.validate_material_request",
			f"{_boq}.validate",
			f"{_cc}.validate",
		],
	},
	"Purchase Invoice": {
		"before_validate": [f"{_boq}.before_validate", f"{_cc}.before_validate"],
		"validate": [f"{_boq}.validate", f"{_cc}.validate", _budget_warning],
		"before_submit": f"{_boq}.before_submit",
		"on_submit": "gdl_custom_app.gdl_budget.integration.submit_purchase_invoice",
		"on_cancel": "gdl_custom_app.gdl_budget.integration.cancel_purchase_invoice",
		"on_change": f"{_boq}.update_progress",
	},
	# GDL Project: Project ID GDL_XX_YY_zzzz and the lifecycle stage rules (gdl_custom_app/gdl_project/project.py)
	"Project": {
		"before_insert": "gdl_custom_app.gdl_project.project.before_insert",
		"autoname": "gdl_custom_app.gdl_project.project.autoname",
		"validate": "gdl_custom_app.gdl_project.project.validate",
		"on_update": [
			"gdl_custom_app.gdl_project.alerts.on_project_update",
			"gdl_custom_app.gdl_project.alerts.notify_approvers",
		],
	},
	**{
		doctype: {"on_update": "gdl_custom_app.gdl_project.alerts.notify_approvers"}
		for doctype in ("Project BOQ", "Project Budget", "Project Budget Revision", "Project Capitalization")
	},
	"Project Type": {"validate": "gdl_custom_app.gdl_project.project.validate_project_type"},
	"Expense Claim": {"before_validate": f"{_cc}.before_validate", "validate": f"{_cc}.validate"},
	"Journal Entry": {"before_validate": f"{_cc}.before_validate", "validate": f"{_cc}.validate"},
}

override_doctype_class = {
	"Asset": "gdl_custom_app.overrides.asset.CustomAsset",
	"Stock Entry": "gdl_custom_app.overrides.stock_entry.CustomStockEntry",
	"Sales Invoice": "gdl_custom_app.overrides.sales_invoice.CustomSalesInvoice",
	"Employee Separation": "gdl_custom_app.overrides.employee_separation.CustomEmployeeSeparation",
}

# Zone / Wallet are Inventory Dimensions (they generate the zone/wallet
# fields on every stock doctype); the other fields are plain Custom Fields.
fixtures = [
	{"dt": "Inventory Dimension", "filters": [["name", "in", ["Zone", "Wallet"]]]},
	{
		"dt": "Custom Field",
		"filters": [
			[
				"name",
				"in",
				[
					"Warehouse-custom_cost_center",
					"Asset Category-custom_category_code",
				],
			]
		],
	},
	{"dt": "Property Setter", "filters": [["doc_type", "=", "Asset Category"]]},
]
