"""Small Windows Installer *database* writer. Never opens an install session."""
from contextlib import contextmanager
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path

_msi = c.WinDLL("msi.dll")
HANDLE = w.UINT
LPHANDLE = c.POINTER(HANDLE)
LPDWORD = c.POINTER(w.DWORD)
STR = w.LPCWSTR


def api(name, *types):
    func = getattr(_msi, "Msi" + name)
    func.argtypes = types
    func.restype = w.UINT
    return func


_open = api("OpenDatabaseW", STR, c.c_void_p, LPHANDLE)
_commit = api("DatabaseCommit", HANDLE)
_close = api("CloseHandle", HANDLE)
_summary = api("GetSummaryInformationW", HANDLE, STR, w.UINT, LPHANDLE)
_set_property = api("SummaryInfoSetPropertyW", HANDLE, w.UINT, w.UINT, c.c_int, c.c_void_p, STR)
_persist = api("SummaryInfoPersist", HANDLE)
_open_view = api("DatabaseOpenViewW", HANDLE, STR, LPHANDLE)
_execute = api("ViewExecute", HANDLE, HANDLE)
_fetch = api("ViewFetch", HANDLE, LPHANDLE)
_record = api("CreateRecord", w.UINT)
_set_int = api("RecordSetInteger", HANDLE, w.UINT, c.c_int)
_set_string = api("RecordSetStringW", HANDLE, w.UINT, STR)
_set_stream = api("RecordSetStreamW", HANDLE, w.UINT, STR)
_read_stream = api("RecordReadStream", HANDLE, w.UINT, c.c_void_p, LPDWORD)
_get_string = api("RecordGetStringW", HANDLE, w.UINT, w.LPWSTR, LPDWORD)
_fields = api("RecordGetFieldCount", HANDLE)


def check(result, action):
    if result:
        raise RuntimeError(f"{action}: MSI error {result} ({c.FormatError(result).strip()})")


@contextmanager
def handle(value):
    try:
        yield value
    finally:
        if value:
            _close(value)


class Database:
    def __init__(self, path, *, create=False):
        self.create = create
        self.db = HANDLE()
        check(_open(str(path), 3 if create else None, c.byref(self.db)), "open MSI database")

    def __enter__(self):
        return self

    def __exit__(self, error, *args):
        try:
            if not error and self.create:
                check(_commit(self.db), "commit")
        finally:
            _close(self.db)

    def summary(self, properties):
        with handle(HANDLE()) as info:
            check(_summary(self.db, None, len(properties), c.byref(info)), "summary")
            for key, value in properties.items():
                if isinstance(value, int):
                    check(_set_property(info, key, 3, value, None, None), "summary integer")
                else:
                    check(_set_property(info, key, 30, 0, None, value), "summary string")
            check(_persist(info), "persist summary")

    @contextmanager
    def view(self, sql, parameters=()):
        with handle(HANDLE()) as view:
            check(_open_view(self.db, sql, c.byref(view)), sql)
            with handle(_record(len(parameters)) if parameters else 0) as row:
                if parameters and not row:
                    raise MemoryError("MsiCreateRecord")
                for i, value in enumerate(parameters, 1):
                    if value is None:
                        continue
                    if isinstance(value, Path):
                        code = _set_stream(row, i, str(value))
                    elif isinstance(value, int):
                        code = _set_int(row, i, value)
                    else:
                        code = _set_string(row, i, value)
                    check(code, f"column {i} of {sql}")
                check(_execute(view, row), sql)
                yield view

    def create_table(self, name, columns, keys):
        fields = ", ".join(f"`{field}` {kind}" for field, kind in columns)
        primary = ", ".join(f"`{key}`" for key in keys)
        with self.view(f"CREATE TABLE `{name}` ({fields} PRIMARY KEY {primary})"):
            pass

    def insert(self, name, columns, row):
        if len(columns) != len(row):
            raise ValueError(f"{name} needs {len(columns)} fields, got {len(row)}")
        fields = ", ".join(f"`{key}`" for key in columns)
        placeholders = ", ".join("?" for _ in columns)
        sql = f"INSERT INTO `{name}` ({fields}) VALUES ({placeholders})"
        with self.view(sql, row):
            pass

    def rows(self, sql):
        with self.view(sql) as view:
            data = []
            while True:
                with handle(HANDLE()) as row:
                    code = _fetch(view, c.byref(row))
                    if code == 259:  # ERROR_NO_MORE_ITEMS
                        return data
                    check(code, sql)
                    fields = []
                    for field in range(1, _fields(row) + 1):
                        buf = c.create_unicode_buffer(2048)
                        size = w.DWORD(len(buf))
                        check(_get_string(row, field, buf, c.byref(size)), sql)
                        fields.append(buf.value)
                    data.append(tuple(fields))

    def extract_cab(self, target):
        sql = "SELECT `Data` FROM `_Streams` WHERE `Name` = 'Dryless.cab'"
        with self.view(sql) as view, handle(HANDLE()) as row, target.open("wb") as out:
            check(_fetch(view, c.byref(row)), "embedded CAB")
            buf = c.create_string_buffer(1024 * 1024)
            while True:
                size = w.DWORD(len(buf))
                check(_read_stream(row, 1, buf, c.byref(size)), "read CAB")
                if not size.value:
                    return
                out.write(buf.raw[:size.value])
