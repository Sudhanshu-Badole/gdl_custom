from gdl_custom_app.gdl_hr.setup import create_notifications


def execute():
	"""The CEO also gets an in-system (bell) notification, so the request is seen even without outgoing email."""
	create_notifications()
