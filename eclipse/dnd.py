"""Native OLE drag & drop of a PNG file as CF_HDROP (Windows)."""

import ctypes
import uuid
from ctypes import wintypes

CF_HDROP = 15
GMEM_MOVEABLE = 0x0002
GMEM_ZEROINIT = 0x0040
S_OK = 0
S_FALSE = 1
E_FAIL = 0x80004005
E_INVALIDARG = 0x80070057
E_NOINTERFACE = 0x80004002
E_NOTIMPL = 0x80004001
DV_E_FORMATETC = 0x80040064
OLE_E_ADVISENOTSUPPORTED = 0x80040003
DRAGDROP_S_DROP = 0x00040100
DRAGDROP_S_CANCEL = 0x00040101
DRAGDROP_S_USEDEFAULTCURSORS = 0x00040102
MK_LBUTTON = 0x0001
TYMED_HGLOBAL = 1
DROPEFFECT_COPY = 1
DROPEFFECT_NONE = 0
DATADIR_GET = 1
DVASPECT_CONTENT = 1

IID_IUNKNOWN = uuid.UUID("00000000-0000-0000-C000-000000000046").bytes_le
IID_IDATAOBJECT = uuid.UUID("0000010E-0000-0000-C000-000000000046").bytes_le
IID_IDROPSOURCE = uuid.UUID("00000121-0000-0000-C000-000000000046").bytes_le
IID_IENUMFORMATETC = uuid.UUID("00000103-0000-0000-C000-000000000046").bytes_le

kernel32 = ctypes.windll.kernel32
ole32 = ctypes.windll.ole32

kernel32.GlobalAlloc.argtypes = (wintypes.UINT, ctypes.c_size_t)
kernel32.GlobalAlloc.restype = ctypes.c_void_p
kernel32.GlobalLock.argtypes = (ctypes.c_void_p,)
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = (ctypes.c_void_p,)
kernel32.GlobalUnlock.restype = wintypes.BOOL
kernel32.GlobalFree.argtypes = (ctypes.c_void_p,)
kernel32.GlobalFree.restype = ctypes.c_void_p
ole32.OleInitialize.argtypes = (ctypes.c_void_p,)
ole32.OleInitialize.restype = ctypes.c_long
ole32.OleUninitialize.argtypes = ()
ole32.OleUninitialize.restype = None
ole32.DoDragDrop.argtypes = (
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
)
ole32.DoDragDrop.restype = ctypes.c_long


class FORMATETC(ctypes.Structure):
    _fields_ = [
        ("cfFormat", wintypes.WORD),
        ("ptd", ctypes.c_void_p),
        ("dwAspect", wintypes.DWORD),
        ("lindex", wintypes.LONG),
        ("tymed", wintypes.DWORD),
    ]


class STGMEDIUM(ctypes.Structure):
    _fields_ = [
        ("tymed", wintypes.DWORD),
        ("hGlobal", ctypes.c_void_p),
        ("pUnkForRelease", ctypes.c_void_p),
    ]


class DROPFILES(ctypes.Structure):
    _fields_ = [
        ("pFiles", wintypes.DWORD),
        ("pt", wintypes.POINT),
        ("fNC", wintypes.BOOL),
        ("fWide", wintypes.BOOL),
    ]


class _ComObject(ctypes.Structure):
    _fields_ = [("lpVtbl", ctypes.c_void_p)]


def hdrop_bytes(paths):
    """DROPFILES header + double-null-terminated UTF-16 path list."""
    text = "".join(str(p) + "\0" for p in paths) + "\0"
    header = DROPFILES(
        pFiles=ctypes.sizeof(DROPFILES),
        pt=wintypes.POINT(0, 0),
        fNC=False,
        fWide=True,
    )
    return bytes(header) + text.encode("utf-16-le")


def alloc_hglobal(data):
    handle = kernel32.GlobalAlloc(GMEM_MOVEABLE | GMEM_ZEROINIT, len(data))
    if not handle:
        raise MemoryError("GlobalAlloc failed")
    ptr = kernel32.GlobalLock(handle)
    if not ptr:
        kernel32.GlobalFree(handle)
        raise MemoryError("GlobalLock failed")
    try:
        ctypes.memmove(ptr, data, len(data))
    finally:
        kernel32.GlobalUnlock(handle)
    return handle


_QI = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
)
_ADVREF = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)
_GETDATA = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p
)
_QUERYGET = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)
_SETDATA = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.BOOL
)
_ENUMFMT = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)
)
_ENUMADVISE = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
)
_DADVISE = ctypes.WINFUNCTYPE(
    ctypes.c_long,
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.c_void_p,
    ctypes.POINTER(wintypes.DWORD),
)
_DUNADVISE = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.DWORD)
_QUERYCONTINUE = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, wintypes.BOOL, wintypes.DWORD
)
_GIVEFEEDBACK = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.DWORD)
_NEXT = ctypes.WINFUNCTYPE(
    ctypes.c_long,
    ctypes.c_void_p,
    ctypes.c_ulong,
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_ulong),
)
_SKIP = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_ulong)
_RESET = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)
_CLONE = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
)


def _query_interface(inst, iid):
    def query(_this, riid, ppv):
        try:
            if ppv:
                ppv[0] = None
            if riid and ctypes.string_at(riid, 16) in (IID_IUNKNOWN, iid):
                inst._refs += 1
                ppv[0] = inst.ptr
                return S_OK
            return E_NOINTERFACE
        except Exception:
            return E_FAIL

    return _QI(query)


def _add_ref(inst):
    def add(_this):
        inst._refs += 1
        return inst._refs

    return _ADVREF(add)


def _release(inst):
    def release(_this):
        if inst._refs > 0:
            inst._refs -= 1
        return inst._refs

    return _ADVREF(release)


class FormatEnum:
    """IEnumFORMATETC yielding the single CF_HDROP format."""

    IID = IID_IENUMFORMATETC

    def __init__(self):
        self._refs = 1
        self._com = _ComObject()
        self.ptr = ctypes.addressof(self._com)
        self._index = 0
        self._formats = [
            FORMATETC(
                cfFormat=CF_HDROP,
                ptd=None,
                dwAspect=DVASPECT_CONTENT,
                lindex=-1,
                tymed=TYMED_HGLOBAL,
            )
        ]
        cbs = [
            _query_interface(self, self.IID),
            _add_ref(self),
            _release(self),
            _NEXT(self._next),
            _SKIP(self._skip),
            _RESET(self._reset),
            _CLONE(self._clone),
        ]
        self._cbs = cbs
        self._vtbl = (ctypes.c_void_p * len(cbs))(
            *(ctypes.cast(cb, ctypes.c_void_p) for cb in cbs)
        )
        self._com.lpVtbl = ctypes.cast(self._vtbl, ctypes.c_void_p)

    def _next(self, _this, celt, rgelt, fetched):
        try:
            celt = int(celt)
            count = 0
            if rgelt:
                arr = ctypes.cast(rgelt, ctypes.POINTER(FORMATETC))
                while count < celt and self._index < len(self._formats):
                    arr[count] = self._formats[self._index]
                    self._index += 1
                    count += 1
            if fetched:
                fetched[0] = count
            return S_OK if count == celt else S_FALSE
        except Exception:
            return E_FAIL

    def _skip(self, _this, celt):
        remaining = len(self._formats) - self._index
        step = min(int(celt), remaining)
        self._index += step
        return S_OK if step == int(celt) else S_FALSE

    def _reset(self, _this):
        self._index = 0
        return S_OK

    def _clone(self, _this, _ppenum):
        return E_NOTIMPL


class FileDataObject:
    """Minimal IDataObject exposing one file path as CF_HDROP."""

    IID = IID_IDATAOBJECT

    def __init__(self, path):
        self.path = str(path)
        self._refs = 1
        self._enums = []
        self._com = _ComObject()
        self.ptr = ctypes.addressof(self._com)
        cbs = [
            _query_interface(self, self.IID),
            _add_ref(self),
            _release(self),
            _GETDATA(self._get_data),
            _GETDATA(self._get_data_here),
            _QUERYGET(self._query_get_data),
            _GETDATA(self._get_canonical),
            _SETDATA(self._set_data),
            _ENUMFMT(self._enum_format),
            _DADVISE(self._d_advise),
            _DUNADVISE(self._d_unadvise),
            _ENUMADVISE(self._enum_d_advise),
        ]
        self._cbs = cbs
        self._vtbl = (ctypes.c_void_p * len(cbs))(
            *(ctypes.cast(cb, ctypes.c_void_p) for cb in cbs)
        )
        self._com.lpVtbl = ctypes.cast(self._vtbl, ctypes.c_void_p)

    def _get_data(self, _this, pfmt, pmed):
        try:
            fmt = ctypes.cast(pfmt, ctypes.POINTER(FORMATETC)).contents
            if fmt.cfFormat not in (0, CF_HDROP) or (
                fmt.tymed and not (fmt.tymed & TYMED_HGLOBAL)
            ):
                return DV_E_FORMATETC
            if not pmed:
                return E_INVALIDARG
            handle = alloc_hglobal(hdrop_bytes([self.path]))
            med = ctypes.cast(pmed, ctypes.POINTER(STGMEDIUM))
            med.contents.tymed = TYMED_HGLOBAL
            med.contents.hGlobal = handle
            med.contents.pUnkForRelease = None
            return S_OK
        except Exception:
            return E_FAIL

    def _get_data_here(self, _this, _pfmt, _pmed):
        return E_NOTIMPL

    def _query_get_data(self, _this, pfmt):
        try:
            fmt = ctypes.cast(pfmt, ctypes.POINTER(FORMATETC)).contents
            if fmt.cfFormat in (0, CF_HDROP) and (
                not fmt.tymed or (fmt.tymed & TYMED_HGLOBAL)
            ):
                return S_OK
            return DV_E_FORMATETC
        except Exception:
            return E_FAIL

    def _get_canonical(self, _this, _in, _out):
        return E_NOTIMPL

    def _set_data(self, _this, _fmt, _med, _release):
        return E_NOTIMPL

    def _enum_format(self, _this, direction, ppenum):
        try:
            if direction != DATADIR_GET:
                return E_NOTIMPL
            if not ppenum:
                return E_INVALIDARG
            enum = FormatEnum()
            self._enums.append(enum)
            ppenum[0] = enum.ptr
            return S_OK
        except Exception:
            return E_FAIL

    def _d_advise(self, _this, _fmt, _advf, _sink, _conn):
        return OLE_E_ADVISENOTSUPPORTED

    def _d_unadvise(self, _this, _conn):
        return OLE_E_ADVISENOTSUPPORTED

    def _enum_d_advise(self, _this, _ppenum):
        return OLE_E_ADVISENOTSUPPORTED


class DropSource:
    """Minimal IDropSource for a left-button file drag."""

    IID = IID_IDROPSOURCE

    def __init__(self):
        self._refs = 1
        self._com = _ComObject()
        self.ptr = ctypes.addressof(self._com)
        cbs = [
            _query_interface(self, self.IID),
            _add_ref(self),
            _release(self),
            _QUERYCONTINUE(self._query_continue_drag),
            _GIVEFEEDBACK(self._give_feedback),
        ]
        self._cbs = cbs
        self._vtbl = (ctypes.c_void_p * len(cbs))(
            *(ctypes.cast(cb, ctypes.c_void_p) for cb in cbs)
        )
        self._com.lpVtbl = ctypes.cast(self._vtbl, ctypes.c_void_p)

    def _query_continue_drag(self, _this, escape, key_state):
        if escape:
            return DRAGDROP_S_CANCEL
        if not (key_state & MK_LBUTTON):
            return DRAGDROP_S_DROP
        return S_OK

    def _give_feedback(self, _this, _effect):
        return DRAGDROP_S_USEDEFAULTCURSORS


def drag_file(path):
    """Run OLE DoDragDrop for a file; returns True when it was dropped."""
    data = FileDataObject(path)
    source = DropSource()
    init = ole32.OleInitialize(None)
    effect = wintypes.DWORD(DROPEFFECT_COPY)
    try:
        hr = ole32.DoDragDrop(
            ctypes.c_void_p(data.ptr),
            ctypes.c_void_p(source.ptr),
            DROPEFFECT_COPY,
            ctypes.byref(effect),
        )
    finally:
        if init in (S_OK, S_FALSE):
            ole32.OleUninitialize()
    return hr == S_OK and effect.value != DROPEFFECT_NONE
