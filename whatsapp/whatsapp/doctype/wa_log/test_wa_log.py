# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and Contributors
# See license.txt

import frappe
from frappe.tests import IntegrationTestCase

from whatsapp.whatsapp.api.utils import log
from whatsapp.whatsapp.doctype.wa_template.wa_template import _ensure_language

SYSTEM_MANAGER = "_test_wa_log_manager@example.com"


class IntegrationTestWALog(IntegrationTestCase):
	def setUp(self):
		self.manager = frappe.db.get_value("User", {"email": SYSTEM_MANAGER}, "name")
		if not self.manager:
			# The role goes in with the insert: a host app's User after_insert hook (Drive's
			# adds a role and saves) re-saves the row, so an insert followed by add_roles()
			# would save a stale copy and raise TimestampMismatchError.
			self.manager = (
				frappe.get_doc(
					doctype="User",
					email=SYSTEM_MANAGER,
					first_name="WA Log Manager",
					send_welcome_email=0,
					roles=[{"role": "System Manager"}],
				)
				.insert()
				.name
			)
			# explicit: a host app's User hook that commits would outlive the class rollback
			self.addCleanup(self._delete_manager, self.manager)

	@staticmethod
	def _delete_manager(name):
		frappe.set_user("Administrator")
		# Drive's User after_insert adds a Drive Settings row named after the user; a forced
		# User delete leaves it, and the next test's User of the same name collides with it.
		if frappe.db.table_exists("Drive Settings"):
			frappe.db.delete("Drive Settings", {"user": name})
		frappe.delete_doc("User", name, force=True, ignore_permissions=True, ignore_missing=True)
		frappe.db.commit()

	def test_no_one_can_create_or_edit_a_log(self):
		name = log("Info", "System", "from code")

		with self.set_user(self.manager):
			self.assertTrue(frappe.has_permission("WA Log", "read", name))
			for ptype in ("create", "write"):
				with self.subTest(ptype=ptype):
					self.assertFalse(frappe.has_permission("WA Log", ptype, name))

			with self.assertRaises(frappe.PermissionError):
				frappe.get_doc(doctype="WA Log", level="Info", message="by hand").insert()

	def test_code_writes_logs_without_permission(self):
		with self.set_user(self.manager):
			name = log("Info", "System", "from code")

		self.assertEqual(frappe.db.get_value("WA Log", name, "message"), "from code")

	def test_even_administrator_cannot_edit_a_log(self):
		doc = frappe.get_doc("WA Log", log("Info", "System", "from code"))
		doc.message = "edited"

		with self.assertRaises(frappe.ValidationError):
			doc.save()

	def test_deleting_a_logged_template_keeps_its_log(self):
		_ensure_language("en_US")
		uid = frappe.generate_hash(length=6)
		account = frappe.get_doc(
			doctype="WA Account",
			app="whatsapp",
			account_name=f"_Test Log Acc {uid}",
			phone_id=uid,
			access_token="test",
		).insert()
		template = frappe.get_doc(
			doctype="WA Template",
			template_label=f"_test_log_template_{uid}",
			template_name=f"_test_log_template_{uid}",
			template_type="Utility",
			language="en_US",
			message="Hello",
			whatsapp_account=account.name,
			whatsapp_template_id=uid,
		)
		template.flags.from_sync = True
		template.insert()
		name = log(
			"Info", "Template", "created", reference_doctype="WA Template", reference_docname=template.name
		)

		frappe.delete_doc("WA Template", template.name)

		self.assertFalse(frappe.db.exists("WA Template", template.name))
		self.assertEqual(frappe.db.get_value("WA Log", name, "reference_docname"), template.name)
