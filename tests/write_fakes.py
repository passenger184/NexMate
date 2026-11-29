"""Shared offline fakes for the Phase 1 business-write suites.

Nothing here touches a real Frappe process, database, model or network. The
classes model only the surface the production modules actually use, so a test
failure means the code asked for something the fake does not implement rather
than silently passing.
"""

import datetime
import importlib.util
import sys
import types
from unittest import mock


class FakeError(Exception):
    pass


class FakePermissionError(FakeError):
    pass


class FakeDoesNotExist(FakeError):
    pass


class FakeValidationError(FakeError):
    pass


def utcnow():
    return datetime.datetime.now(tz=datetime.timezone.utc)


class FakeField:
    def __init__(self, fieldname, fieldtype="Data", label="", read_only=0,
                 set_only_once=0, permlevel=0):
        self.fieldname = fieldname
        self.fieldtype = fieldtype
        self.label = label or fieldname
        self.read_only = read_only
        self.set_only_once = set_only_once
        self.permlevel = permlevel


class FakeMeta:
    def __init__(self, name, fields=(), istable=False, issingle=False):
        self.name = name
        self.istable = istable
        self.issingle = issingle
        self.fields = list(fields)
        self._by_name = {field.fieldname: field for field in self.fields}

    def get_field(self, fieldname):
        return self._by_name.get(fieldname)

    def get_table_fields(self):
        return [f for f in self.fields if f.fieldtype == "Table"]


class FakeDoc:
    def __init__(self, doctype, name="", values=None, docstatus=0,
                 modified=None, meta=None, permlevel_access=None):
        self.doctype = doctype
        self.name = name
        self.docstatus = docstatus
        self.modified = modified or utcnow()
        self.meta = meta or FakeMeta(doctype)
        self._values = dict(values or {})
        self.permlevel_access = permlevel_access or {}
        self.inserted = False
        self.saves = 0
        self.insert_kwargs = None
        self.save_kwargs = None
        self.updated = {}
        self.fail_save_after_apply = False
        self.fail_insert_after_apply = False
        # Set on a failed-but-applied save/insert to simulate read-back.
        self.last_error = None

    def get(self, key, default=None):
        if key == "doctype":
            return self.doctype
        if key == "name":
            return self.name
        if key in ("docstatus", "modified"):
            return getattr(self, key)
        if hasattr(self, key):
            return getattr(self, key)
        return self._values.get(key, default)

    def set(self, key, value):
        setattr(self, key, value)
        self._values[key] = value

    def update(self, values):
        self.updated.update(values)
        for key, value in values.items():
            self.set(key, value)

    def has_permlevel_access_to(self, fieldname, df=None, permission_type="read"):
        level = int(getattr(df, "permlevel", 0) or 0)
        return level == 0 or level in set(self.permlevel_access.get(permission_type, ()))

    def check_permission(self, ptype="read"):
        return True

    def insert(self, *args, **kwargs):
        self.inserted = True
        self.insert_kwargs = kwargs
        self.modified = utcnow()
        if not self.name:
            self.name = f"{self.doctype.replace(' ', '')}-0001"
        owner = getattr(self, "owner_frappe", None)
        if owner is not None:
            owner.documents[(self.doctype, self.name)] = self
        if self.fail_insert_after_apply:
            raise TimeoutError("insert timed out after apply")
        return self

    def save(self, *args, **kwargs):
        self.saves += 1
        self.save_kwargs = kwargs
        self.modified = self.modified + datetime.timedelta(seconds=1)
        if self.fail_save_after_apply:
            raise TimeoutError("save timed out after apply")
        return self


class FakeFieldRule:
    def __init__(self, fieldname, allow_create=0, allow_update=0, enabled=1,
                 target_doctype=None):
        self.fieldname = fieldname
        self.allow_create = allow_create
        self.allow_update = allow_update
        self.enabled = enabled
        self.target_doctype = target_doctype

    def get(self, key, default=None):
        return getattr(self, key, default)


class FakeDocTypeRule:
    def __init__(self, target_doctype, allow_create=0, allow_update=0, enabled=1,
                 write_fields=()):
        self.target_doctype = target_doctype
        self.allow_create = allow_create
        self.allow_update = allow_update
        self.enabled = enabled
        self.write_fields = list(write_fields)

    def get(self, key, default=None):
        return getattr(self, key, default)


def field_rows_for(rules):
    """Flatten a test rule's convenience ``write_fields`` into Settings rows."""
    rows = []
    for rule in rules or []:
        for field_row in getattr(rule, "write_fields", ()):
            if not getattr(field_row, "target_doctype", None):
                field_row.target_doctype = rule.target_doctype
            rows.append(field_row)
    return rows


class FakeSettings:
    def __init__(self, enabled=0, mode="read_only", doctype_rules=(),
                 field_rules=None, **numeric):
        self.enable_business_writes = enabled
        self.business_write_mode = mode
        self._rules = list(doctype_rules)
        self._field_rules = None if field_rules is None else list(field_rules)
        self.metadata_access_mode = numeric.pop("metadata_access_mode", None)
        self._numeric = numeric
        for key, value in numeric.items():
            setattr(self, key, value)

    def get(self, key, default=None):
        if key == "business_write_doctype_rules":
            return self._rules
        if key == "business_write_field_rules":
            if self._field_rules is not None:
                return self._field_rules
            return field_rows_for(self._rules)
        return getattr(self, key, default)


class FakeDocument:
    """Base class stand-in for ``frappe.model.document.Document``."""

    def get(self, key, default=None):
        return getattr(self, key, default)


def _install_model_modules(frappe_module):
    model = types.ModuleType("frappe.model")
    document = types.ModuleType("frappe.model.document")
    document.Document = FakeDocument
    model.document = document
    frappe_module.model = model
    frappe_module._ = lambda text: text


class FakeFrappe(types.ModuleType):
    def __init__(self):
        super().__init__("frappe")
        _install_model_modules(self)
        self.conf = {}
        self.session = types.SimpleNamespace(user="test-user")
        self.local = types.SimpleNamespace(site="test-site")
        self.form_dict = {}
        self.metas = {}
        self.documents = {}
        self.created = []
        self.deleted = []
        self.settings = None
        self.roles = {"test-user": ["System Manager"]}
        self.permission_defaults = {}
        self.permission_overrides = {}
        self.PermissionError = FakePermissionError
        self.DoesNotExistError = FakeDoesNotExist
        self.ValidationError = FakeValidationError
        self.whitelist = mock.Mock(side_effect=self._whitelist)
        self.throw = mock.Mock(side_effect=self._throw)
        self.db = types.SimpleNamespace(sql=mock.Mock(return_value=[]))
        self.publish_realtime = mock.Mock()
        self.get_site_path = mock.Mock(return_value="/tmp/nexmate-write-tests")
        self.get_app_path = mock.Mock(return_value="/tmp/nexmate-write-tests/app")

    def _whitelist(self, *args, **kwargs):
        def decorate(function):
            function._whitelist_args = args
            function._whitelist_kwargs = kwargs
            return function
        return decorate

    def _throw(self, message, exc=FakeError, **kwargs):
        raise exc(message)

    def add_meta(self, doctype, fields=(), istable=False, issingle=False):
        meta = FakeMeta(doctype, fields, istable=istable, issingle=issingle)
        self.metas[doctype] = meta
        return meta

    def add_document(self, doctype, name, values=None, docstatus=0,
                     modified=None, permlevel_access=None):
        doc = FakeDoc(doctype, name, values, docstatus=docstatus,
                      modified=modified, meta=self.get_meta(doctype),
                      permlevel_access=permlevel_access)
        self.documents[(doctype, name)] = doc
        return doc

    def set_permission(self, doctype, ptype="create", docname=None, allowed=True):
        self.permission_overrides[(doctype, ptype, docname)] = allowed

    def get_meta(self, doctype):
        if doctype not in self.metas:
            raise FakeDoesNotExist(f"no meta for {doctype}")
        return self.metas[doctype]

    def get_doc(self, doctype, name=None, check_permission=None, **kwargs):
        if doctype == "NexMate Settings":
            if self.settings is None:
                raise FakeDoesNotExist("settings not configured")
            return self.settings
        if doctype == "NexMate Write Target Lock":
            return self._get_lock(name)
        key = (doctype, name)
        if key not in self.documents:
            raise FakeDoesNotExist(f"no document {doctype} {name}")
        doc = self.documents[key]
        # Frappe 16 checks document permission only when check_permission is
        # truthy; model the opt-in exactly so a missing check is observable.
        if check_permission and not self.has_permission(doctype, "read", doc=doc):
            raise FakePermissionError(f"read denied for {doctype} {name}")
        return doc

    def new_doc(self, doctype, *args, **kwargs):
        if doctype == "NexMate Write Target Lock":
            return FakeDoc(doctype, meta=FakeMeta(doctype))
        meta = self.get_meta(doctype) if doctype in self.metas else FakeMeta(doctype)
        doc = FakeDoc(doctype, meta=meta)
        doc.owner_frappe = self
        self.created.append(doc)
        return doc

    def has_permission(self, doctype, ptype="read", doc=None, docname=None,
                       **kwargs):
        docname = docname or getattr(doc, "name", None)
        key = (doctype, ptype, docname)
        if key in self.permission_overrides:
            return self.permission_overrides[key]
        broad = (doctype, ptype, None)
        if broad in self.permission_overrides:
            return self.permission_overrides[broad]
        return self.permission_defaults.get((doctype, ptype), True)

    def get_roles(self, user=None):
        return list(self.roles.get(user or self.session.user, []))

    def get_all(self, doctype, filters=None, fields=None, **kwargs):
        return []

    def delete_doc(self, doctype, name, **kwargs):
        self.deleted.append((doctype, name, kwargs))
        if doctype == "NexMate Write Target Lock":
            self._locks.pop(name, None)
        return None

    # Minimal control-plane lock store used by the Frappe branch tests.
    _locks = None

    def _get_lock(self, name):
        if self._locks is None:
            self._locks = {}
        if name not in self._locks:
            raise FakeDoesNotExist("no lock")
        return self._locks[name]

    def insert_lock(self, doc):
        if self._locks is None:
            self._locks = {}
        if doc.name in self._locks:
            raise FakeError("duplicate lock")
        self._locks[doc.name] = doc


class FakeSettingsPackage:
    """Convenience staging configuration for a Customer-like DocType."""

    @staticmethod
    def staging(doctype="Customer", create_fields=("customer_name", "customer_type"),
                update_fields=("customer_name", "customer_type"),
                allow_create=True, allow_update=True, environment="staging",
                enabled=1, mode="ask", extra_fields=(), **numeric):
        field_rules = [
            FakeFieldRule(
                name,
                allow_create=1 if name in create_fields else 0,
                allow_update=1 if name in update_fields else 0,
            )
            for name in sorted(set(create_fields) | set(update_fields) | set(extra_fields))
        ]
        rule = FakeDocTypeRule(
            doctype,
            allow_create=1 if allow_create else 0,
            allow_update=1 if allow_update else 0,
            write_fields=field_rules,
        )
        return FakeSettings(enabled=enabled, mode=mode, doctype_rules=[rule], **numeric)

    @staticmethod
    def configure_frappe(frappe, settings=None, doctype="Customer",
                         environment="staging", **permissions):
        frappe.settings = settings or FakeSettingsPackage.staging(doctype=doctype)
        frappe.conf = {}
        if environment is not None:
            frappe.conf["nexmate_write_environment"] = environment
        for key, value in permissions.items():
            frappe.permission_defaults[(doctype, key)] = value
        return frappe


def load_module(name, path, frappe_module, package=None, siblings=None):
    """Load an app module whose relative imports resolve inside a fake package.

    Pass the same ``package`` object for every module of one fixture so a
    lazily imported sibling (``from . import erpnext_write``) resolves to the
    module the test configured.
    """
    package_name = name.rsplit(".", 1)[0] if "." in name else ""
    if package is None:
        package = types.ModuleType(package_name)
    for child_name, module in (siblings or {}).items():
        setattr(package, child_name, module)
        sys.modules[f"{package_name}.{child_name}"] = module
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    modules = {
        "frappe": frappe_module,
        "frappe.model": getattr(frappe_module, "model", None),
        "frappe.model.document": getattr(
            getattr(frappe_module, "model", None), "document", None),
        package_name: package,
    }
    modules.update({f"{package_name}.{child_name}": child
                    for child_name, child in (siblings or {}).items()})
    sys.modules[name] = module
    with mock.patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
    return module
