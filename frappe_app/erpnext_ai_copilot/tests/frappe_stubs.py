"""Offline Frappe stand-ins for the knowledge-registry test suites.

Nothing here touches a real Frappe process, database or network. The fakes
model only the surface the production modules actually use, so a test failure
means the code asked for something the fake does not implement rather than
silently passing.
"""

import importlib.util
import sys
import types
from datetime import datetime
from unittest import mock


class FakeError(Exception):
    pass


class FakePermissionError(FakeError):
    pass


class FakeValidationError(FakeError):
    pass


class FakeDoesNotExist(FakeError):
    pass


class FakeDocumentBase:
    """Stand-in for ``frappe.model.document.Document``."""

    def __init__(self):
        self._values = {}
        self._is_new = True
        self._before = None
        self.name = None

    def get(self, key, default=None):
        if key == "name":
            return self.name
        if key == "doctype":
            return getattr(self, "doctype", None)
        return self._values.get(key, default)

    def set(self, key, value):
        self._values[key] = value
        setattr(self, key, value)

    def is_new(self):
        return self._is_new

    def get_doc_before_save(self):
        return self._before


class FakeDoc(FakeDocumentBase):
    """Minimal Frappe document persisted in :class:`FakeFrappe`'s store."""

    def __init__(self, frappe, doctype, values=None, name=None):
        super().__init__()
        self._frappe = frappe
        self.doctype = doctype
        self.name = name
        self.saves = 0
        self.inserted = False
        for key, value in dict(values or {}).items():
            self.set(key, value)

    def update(self, values):
        for key, value in dict(values).items():
            self.set(key, value)

    def insert(self, *args, **kwargs):
        if not self.name:
            self.name = self._frappe.next_name(self.doctype, self._values)
        self._is_new = False
        self.inserted = True
        self._frappe.store[(self.doctype, self.name)] = self
        return self

    def save(self, *args, **kwargs):
        self.saves += 1
        self._is_new = False
        self._frappe.store[(self.doctype, self.name)] = self
        return self


class FakeDB:
    def __init__(self, frappe):
        self._frappe = frappe
        self.commits = 0
        self.rollbacks = 0

    def exists(self, doctype, name=None, filters=None):
        if name is None:
            return bool(self._frappe.get_all(doctype, filters=filters, limit=1))
        return (doctype, name) in self._frappe.store

    def count(self, doctype, filters=None):
        """Aggregate count, like ``frappe.db.count`` (no user permissions)."""
        return len(self._frappe.get_all(doctype, filters=filters))

    def get_value(self, doctype, filters=None, fieldname="name", as_dict=False):
        """Minimal ``frappe.db.get_value`` with the aggregate dict form."""
        if isinstance(fieldname, dict) and len(fieldname) == 1:
            function, column = next(iter(fieldname.items()))
            if str(function).upper() == "SUM":
                rows = self._frappe.get_all(doctype, filters=filters,
                                            fields=[column])
                return sum(row.get(column) or 0 for row in rows)
        if (isinstance(fieldname, str) and fieldname.startswith("sum(")
                and fieldname.endswith(")")):
            column = fieldname[4:-1]
            rows = self._frappe.get_all(doctype, filters=filters,
                                        fields=[column])
            return sum(row.get(column) or 0 for row in rows)
        rows = self._frappe.get_all(doctype, filters=filters, pluck=fieldname,
                                    limit=1)
        return rows[0] if rows else None

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def delete(self, *args, **kwargs):
        return None


class FakeFrappe:
    """The subset of the ``frappe`` module used by the registry and API."""

    def __init__(self):
        self.store = {}
        self._counters = {}
        self.conf = {}
        self.form_dict = {}
        self.session = types.SimpleNamespace(user="tester@example.invalid")
        self.local = types.SimpleNamespace(site="site1.example.invalid")
        self.roles = {}
        #: Names readable through ``get_list``; None means every row.
        self.permitted = None
        self.publish_realtime = mock.Mock()
        self.enqueue = mock.Mock(return_value=types.SimpleNamespace(id="job-1"))
        self.model = types.SimpleNamespace(
            document=types.SimpleNamespace(Document=FakeDocumentBase))
        self.utils = types.SimpleNamespace(
            now_datetime=lambda: datetime(2026, 12, 7, 12, 0, 0))
        self.PermissionError = FakePermissionError
        self.ValidationError = FakeValidationError
        self.DoesNotExistError = FakeDoesNotExist
        self.db = FakeDB(self)

    # -- module surface ---------------------------------------------------

    def throw(self, message, exc=None):
        if isinstance(exc, type) and issubclass(exc, BaseException):
            raise exc(message)
        raise FakeValidationError(message)

    def get_roles(self, user):
        return list(self.roles.get(user, []))

    def whitelist(self, *args, **kwargs):
        if args and callable(args[0]) and not kwargs:
            return args[0]
        return lambda fn: fn

    def get_doc(self, doctype, name=None, *args, **kwargs):
        if isinstance(doctype, dict):
            values = dict(doctype)
            resolved = values.pop("doctype")
            return FakeDoc(self, resolved, values)
        doc = self.store.get((doctype, name))
        if doc is None:
            raise self.DoesNotExistError(f"{doctype} {name!r} not found")
        return doc

    def new_doc(self, doctype):
        return FakeDoc(self, doctype)

    def get_all(self, doctype, filters=None, fields=None, limit=None,
                pluck=None, ignore_permissions=False, limit_start=0, **kwargs):
        return self._select(doctype, filters, fields, limit, pluck,
                            check_permissions=False, limit_start=limit_start)

    def get_list(self, doctype, filters=None, fields=None, limit=None,
                 pluck=None, limit_start=0, **kwargs):
        return self._select(doctype, filters, fields, limit, pluck,
                            check_permissions=True, limit_start=limit_start)

    # -- helpers ----------------------------------------------------------

    def next_name(self, doctype, values):
        if doctype == "Role" and values.get("role_name"):
            return values["role_name"]
        counter = self._counters.get(doctype, 0)
        prefix = {"NexMate Knowledge Document": "NKD"}.get(
            doctype, doctype.replace(" ", ""))
        while True:
            counter += 1
            name = f"{prefix}-{counter:05d}"
            if (doctype, name) not in self.store:
                break
        self._counters[doctype] = counter
        return name

    def _permitted(self, doc):
        return self.permitted is None or doc.name in self.permitted

    def _select(self, doctype, filters, fields, limit, pluck,
                check_permissions, limit_start=0):
        rows = []
        for doc in self.store.values():
            if doc.doctype != doctype:
                continue
            if check_permissions and not self._permitted(doc):
                continue
            if not self._matches(doc, filters):
                continue
            rows.append(doc)
        rows.sort(key=lambda item: item.name or "")
        if pluck:
            rows = [doc.get(pluck) for doc in rows]
        elif fields:
            rows = [{field: doc.get(field) for field in fields}
                    for doc in rows]
        else:
            rows = [{"name": doc.name} for doc in rows]
        if limit_start:
            rows = rows[limit_start:]
        if limit is not None:
            rows = rows[:limit]
        return rows

    @staticmethod
    def _matches(doc, filters):
        if not filters:
            return True
        if isinstance(filters, dict):
            items = list(filters.items())
        else:
            items = []
            for entry in filters:
                if isinstance(entry, dict):
                    items.extend(entry.items())
                elif len(entry) == 3:
                    items.append((entry[0], [entry[1], entry[2]]))
                else:
                    items.append(tuple(entry))
        for field, condition in items:
            actual = doc.get(field)
            if isinstance(condition, (list, tuple)):
                operator, value = condition[0], condition[1]
                if operator == "in" and actual not in value:
                    return False
                if operator == "not in" and actual in value:
                    return False
                if operator == "!=" and actual == value:
                    return False
            elif (isinstance(actual, str) and isinstance(condition, str)
                  and field != "name"):
                # MariaDB's default collation is case-insensitive; the
                # production code compensates by comparing exact values in
                # Python. Model that here so the case-only-variant path is
                # exercised.
                if actual.casefold() != condition.casefold():
                    return False
            elif actual != condition:
                return False
        return True


def load_module(name, path, modules=None):
    """Load one file as a module with optional ``sys.modules`` overrides."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, modules or {}):
        spec.loader.exec_module(module)
    return module
