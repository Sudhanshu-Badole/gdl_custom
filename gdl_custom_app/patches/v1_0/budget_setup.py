"""Create roles, budget categories, approval workflows, control settings defaults and GL mappings for
GDL Budget Management. Idempotent."""

from gdl_custom_app.gdl_budget.setup import execute as setup


def execute():
	setup()
