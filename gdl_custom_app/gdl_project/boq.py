"""Project BOQ: line values, copying from BOQ Templates, and the Excel / CSV upload of BOQ lines."""

import os
import re

import frappe
from frappe import _
from frappe.model.naming import make_autoname
from frappe.utils import cint, flt
from frappe.utils.xlsxutils import build_xlsx_response

from gdl_custom_app.gdl_project.project import CLOSED_STAGES, get_stage
from gdl_custom_app.utils.item_code import get_prefix

WHOLE_BOQ = "One asset for the whole BOQ"
ITEM_SERIES = "BOQ-.#####"  # code for an uploaded item whose Item Group has no Group Code


def set_line_values(doc, require_qty=True):
	"""Amounts and the document total; quantities must be positive on a project BOQ."""
	total = 0
	for row in doc.items:
		if flt(row.qty) < 0 or flt(row.rate) < 0:
			frappe.throw(_("Row {0}: Quantity and Unit Rate cannot be negative.").format(row.idx))
		if require_qty and flt(row.qty) <= 0:
			frappe.throw(_("Row {0}: Quantity must be greater than zero.").format(row.idx))
		if not row.get("uom") and row.get("item_code"):
			row.uom = frappe.get_cached_value("Item", row.item_code, "stock_uom")
		row.amount = flt(flt(row.qty) * flt(row.rate), row.precision("amount"))
		total += row.amount
	doc.total_amount = total
	validate_item_groups(doc)


def get_allowed_item_groups(segregation):
	"""The Item Groups a segregation allows, with all their sub-groups; None when it has no restriction."""
	if not segregation:
		return None
	groups = frappe.get_all("BOQ Segregation Item Group", filters={"parent": segregation}, pluck="item_group")
	allowed = set()
	for group in groups:
		lft, rgt = frappe.db.get_value("Item Group", group, ["lft", "rgt"])
		allowed.update(frappe.get_all("Item Group", filters={"lft": [">=", lft], "rgt": ["<=", rgt]}, pluck="name"))
	return sorted(allowed) or None


@frappe.whitelist()
def item_groups_for_segregation(segregation):
	return get_allowed_item_groups(segregation)


def validate_item_groups(doc):
	allowed = get_allowed_item_groups(doc.get("segregation"))
	if not allowed:
		return
	for row in doc.items:
		group = row.get("item_group") or frappe.get_cached_value("Item", row.item_code, "item_group")
		if group not in allowed:
			frappe.throw(
				_("Row {0}: {1} is in Item Group {2}, which {3} does not allow.").format(
					row.idx, frappe.bold(row.item_code), frappe.bold(group), frappe.bold(doc.segregation)
				)
			)


def validate_project(doc):
	stage = get_stage(doc.project)
	if stage and stage.custom_is_gdl_project and stage.custom_project_stage in CLOSED_STAGES:
		frappe.throw(
			_("Project {0} is {1}: it no longer accepts BOQs.").format(
				frappe.bold(doc.project), _(stage.custom_project_stage)
			)
		)


# ---- Templates -------------------------------------------------------------------------------------------------


@frappe.whitelist()
def get_template_items(templates, segregation=None):
	"""Lines of one or more BOQ Templates, in template order."""
	if isinstance(templates, str):
		templates = frappe.parse_json(templates) if templates.startswith("[") else [templates]
	rows = []
	for name in templates:
		tpl = frappe.get_doc("BOQ Template", name)
		tpl.check_permission("read")
		if tpl.disabled:
			frappe.throw(_("BOQ Template {0} is disabled.").format(frappe.bold(name)))
		if segregation and tpl.segregation != segregation:
			frappe.throw(
				_("BOQ Template {0} is a {1} template; this BOQ is {2}.").format(
					frappe.bold(name), tpl.segregation, segregation
				)
			)
		for r in tpl.items:
			rows.append(
				{
					"item_code": r.item_code,
					"item_name": r.item_name,
					"item_group": r.item_group,
					"description": r.description,
					"uom": r.uom,
					"qty": r.qty,
					"rate": r.rate,
				}
			)
	return rows


# ---- Upload ----------------------------------------------------------------------------------------------------

TEMPLATE_HEADER = ["Item Group", "Item Code", "Item Name", "Description", "UOM", "Quantity", "Unit Rate", "Task"]

# normalised header text -> field
COLUMNS = {
	"item group": "item_group",
	"group": "item_group",
	"item code": "item_code",
	"code": "item_code",
	"item name": "item_name",
	"item": "item_name",
	"description": "description",
	"specification": "description",
	"uom": "uom",
	"unit": "uom",
	"quantity": "qty",
	"qty": "qty",
	"unit rate": "rate",
	"rate": "rate",
	"task": "task",
}

# how BOQs usually write units -> ERPNext UOM (used only when that UOM exists)
UOM_ALIASES = {
	"sqm": "Square Meter",
	"sq.m": "Square Meter",
	"sq m": "Square Meter",
	"m2": "Square Meter",
	"cum": "Cubic Meter",
	"cu.m": "Cubic Meter",
	"cu m": "Cubic Meter",
	"m3": "Cubic Meter",
	"mt": "Tonne",
	"m.t": "Tonne",
	"ton": "Tonne",
	"no": "Nos",
	"nos": "Nos",
	"each": "Nos",
	"rm": "Meter",
	"r.m": "Meter",
	"rmt": "Meter",
	"m": "Meter",
	"mtr": "Meter",
}

HEADING_SUFFIX = re.compile(r"\s*\(item group\)\s*$", re.I)
TOTAL_ROW = re.compile(r"^(sub\s*-?\s*total|grand\s+total|total)\b", re.I)


@frappe.whitelist()
def download_upload_template():
	build_xlsx_response(
		[
			TEMPLATE_HEADER,
			["Earth Works", "", "Bush Clearing", "", "Square Meter", 100, 1, ""],
			["", "", "Earthwork in excavation including clearing", "", "Cubic Meter", 100, 2, ""],
			["Structural Steel", "", "Supply, fabrication, erection, transport", "", "Tonne", 100, 5, ""],
		],
		"BOQ Upload Template",
	)


@frappe.whitelist()
def import_boq_items(file_url, segregation):
	"""Read BOQ lines from an uploaded .xlsx / .csv and return them for the BOQ grid.

	Columns are matched by header (see TEMPLATE_HEADER). The Item Group carries down to the following lines, and a
	line with only text in the Item / Item Group column starts a new group, so a BOQ laid out as
	'1 Earth Works (Item Group)' followed by its items can be uploaded as is; 'Total' lines are skipped.
	Lines are matched to Items by Item Code, else by Item Name within the Item Group. Missing items are created as
	non-stock items, but only for segregations capitalized as one asset: on an asset-per-item BOQ every line must be an
	existing (fixed asset) item. Nothing is created if any line has an error."""
	if not (frappe.has_permission("Project BOQ", "create") or frappe.has_permission("Project BOQ", "write")):
		frappe.throw(_("Not permitted to prepare a Project BOQ."), frappe.PermissionError)
	if not segregation:
		frappe.throw(_("Select the Segregation of the BOQ first."))

	rows = _read_file(file_url)
	header_at, columns = _find_header(rows)
	lines, errors = _parse(rows[header_at + 1 :], columns, first_row=header_at + 2)

	missing = [line for line in lines if not line.get("item_code")]
	if missing:
		if frappe.db.get_value("BOQ Segregation", segregation, "capitalization_rule") != WHOLE_BOQ:
			errors += [
				_("Row {0}: no Item named {1} in Item Group {2}. Every line of a {3} BOQ becomes its own asset, so "
				"create the item (as a fixed asset item) first.").format(
					line["row"], frappe.bold(line["item_name"]), line["item_group"], segregation
				)
				for line in missing
			]
		elif not frappe.has_permission("Item", "create"):
			errors += [
				_("Row {0}: no Item named {1} in Item Group {2}, and you are not permitted to create Items.").format(
					line["row"], frappe.bold(line["item_name"]), line["item_group"]
				)
				for line in missing
			]

	if errors:
		shown = errors[:25] + ([_("... and {0} more.").format(len(errors) - 25)] if len(errors) > 25 else [])
		frappe.throw("<br>".join(shown), title=_("BOQ Upload: Nothing Imported"))

	created = []
	for line in missing:
		key = (line["item_group"], line["item_name"].lower())
		existing = next((c for c in created if c[0] == key), None)
		line["item_code"] = existing[1] if existing else _create_item(line)
		if not existing:
			created.append((key, line["item_code"]))

	for line in lines:
		line.pop("row", None)
		item = frappe.get_cached_value("Item", line["item_code"], ["item_name", "item_group", "description"], as_dict=True)
		line["item_name"] = item.item_name
		line["item_group"] = item.item_group
		line["description"] = line.get("description") or item.description
	return {"items": lines, "created": [c[1] for c in created]}


def _read_file(file_url):
	file = frappe.get_doc("File", {"file_url": file_url})
	file.check_permission("read")
	ext = os.path.splitext(file.file_name or file_url)[1].lower()
	content = file.get_content()
	if ext == ".xlsx":
		from frappe.utils.xlsxutils import read_xlsx_file_from_attached_file

		return read_xlsx_file_from_attached_file(fcontent=content)
	if ext == ".xls":
		from frappe.utils.xlsxutils import read_xls_file_from_attached_file

		return read_xls_file_from_attached_file(content)
	if ext == ".csv":
		from frappe.utils.csvutils import read_csv_content

		return read_csv_content(content)
	frappe.throw(_("Upload an Excel (.xlsx) or CSV file."))


def _norm(value):
	return re.sub(r"\s+", " ", str(value or "")).strip()


def _find_header(rows):
	for i, row in enumerate(rows[:20]):
		columns = {}
		for j, cell in enumerate(row):
			field = COLUMNS.get(_norm(cell).lower().rstrip(":"))
			if field and field not in columns:
				columns[field] = j
		if "qty" in columns and ("item_name" in columns or "item_code" in columns):
			if "uom" not in columns:
				frappe.throw(_("The header row has no UOM / Unit column."))
			return i, columns
	frappe.throw(
		_("No header row found. The first rows must hold the column names: {0}.").format(", ".join(TEMPLATE_HEADER))
	)


def _parse(rows, columns, first_row):
	lines, errors = [], []
	group = None
	for offset, row in enumerate(rows):
		n = first_row + offset

		def cell(field, row=row):
			j = columns.get(field)
			return row[j] if j is not None and j < len(row) else None

		item_code, item_name = _norm(cell("item_code")), _norm(cell("item_name"))
		group_text, qty, uom = _norm(cell("item_group")), cell("qty"), _norm(cell("uom"))
		has_qty = _norm(qty) != ""

		if not (item_code or item_name or has_qty):
			if group_text:  # a heading in the Item Group column
				group, err = _resolve_group(group_text, n)
				errors += err
			continue
		if not item_code and not has_qty and not uom:
			if TOTAL_ROW.match(item_name):
				continue
			# a heading in the Item column, e.g. "Earth Works (Item Group)"
			group, err = _resolve_group(group_text or HEADING_SUFFIX.sub("", item_name), n)
			errors += err
			continue
		if group_text:
			group, err = _resolve_group(group_text, n)
			if err:
				errors += err
				continue

		line = {
			"row": n,
			"item_name": item_name,
			"description": _norm(cell("description")) or None,
			"qty": flt(qty),  # text that is not a number reads as 0
			"rate": flt(cell("rate")),
		}
		if line["qty"] <= 0 or line["rate"] < 0:
			errors.append(_("Row {0}: Quantity must be a number above zero and Unit Rate not negative.").format(n))
			continue

		line["uom"] = _resolve_uom(uom)
		if not line["uom"]:
			errors.append(_("Row {0}: UOM {1} does not exist.").format(n, frappe.bold(uom or "-")))
			continue

		task = _norm(cell("task"))
		if task:
			if not frappe.db.exists("Task", task):
				errors.append(_("Row {0}: Task {1} does not exist.").format(n, frappe.bold(task)))
				continue
			line["task"] = task

		if item_code:
			if not frappe.db.exists("Item", item_code):
				errors.append(_("Row {0}: Item Code {1} does not exist.").format(n, frappe.bold(item_code)))
				continue
			line["item_code"] = frappe.db.get_value("Item", item_code, "name")
		else:
			if not group:
				errors.append(_("Row {0}: give the Item Code or the Item Group of {1}.").format(n, item_name))
				continue
			line["item_group"] = group
			line["item_code"] = frappe.db.get_value(
				"Item", {"item_name": item_name[:140], "item_group": group, "disabled": 0}, "name"
			)
		lines.append(line)
	if not lines and not errors:
		errors.append(_("The file has no BOQ lines."))
	return lines, errors


def _resolve_group(text, n):
	name = frappe.db.get_value("Item Group", text, "name") if text else None
	if not name:
		return None, [_("Row {0}: Item Group {1} does not exist.").format(n, frappe.bold(text))]
	if cint(frappe.db.get_value("Item Group", name, "is_group")):
		return None, [_("Row {0}: {1} is a group Item Group; use one of its sub-groups.").format(n, frappe.bold(name))]
	return name, []


def _resolve_uom(text):
	if not text:
		return None
	exact = frappe.db.get_value("UOM", text, "name")  # names compare case-insensitively
	if exact:
		return exact
	alias = UOM_ALIASES.get(text.lower().rstrip("."))
	return frappe.db.get_value("UOM", alias, "name") if alias else None


def _create_item(line):
	item = frappe.new_doc("Item")
	item.item_name = line["item_name"][:140]
	item.item_group = line["item_group"]
	item.stock_uom = line["uom"]
	item.is_stock_item = 0
	item.include_item_in_manufacturing = 0
	item.description = line.get("description") or line["item_name"]
	if not get_prefix(item.item_group):
		# groups with a Group Code get their code from utils.item_code on insert
		item.item_code = make_autoname(ITEM_SERIES, "Item")
	item.insert()
	return item.name
