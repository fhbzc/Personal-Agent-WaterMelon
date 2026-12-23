"""Personal Agent WaterMelon - cross-platform desktop AI agent."""
import sys as _sys

# NO WMI FOR `platform` (the user, 2026-12-23: "好"): Python's own _wmi module (3.12) gives a query up after 100 ms -
# easily, while the app starts - and returns while its query's thread still holds the query's handles on the stack it
# left; that thread then closes whatever value it finds there. Caught closing the process's \KnownDlls handle, after which
# every DLL load failed and the input method ended the process (common/knowndlls_watch.py; CPython gh-163380). Without
# _wmi, `platform` asks sys.getwindowsversion() and `ver`, as it does when the query fails. First thing, before anything
# can ask `platform`; and if it was asked already, its query is the one that says "not supported".
if _sys.platform == "win32":
    _sys.modules.setdefault("_wmi", None)
    _platform = _sys.modules.get("platform")
    if _platform is not None and getattr(_platform, "_wmi", None) is not None:
        def _no_wmi(*_keys):
            raise OSError("not supported")
        _platform._wmi_query = _no_wmi
