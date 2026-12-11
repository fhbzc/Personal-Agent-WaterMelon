"""Which programs are making sound now, from Windows' own audio sessions (Core Audio).

Read only: each output device's sessions, their state and their level meter - what the volume
mixer itself shows. Nothing is recorded or listened to; only the names of the programs whose
level is above silence come back. Used to tell a video being watched from a computer left alone
(base.PlatformActivityProvider.seconds_since_attention; the user, 2026-11-24).
"""

from __future__ import annotations

import logging
import os
import threading
from typing import Any, Optional, Set

log = logging.getLogger(__name__)

#: A level meter above this is sound, below it silence (the meter is 0..1).
SOUND_AT_LEAST = 1e-4
_ACTIVE = 1                 # AudioSessionStateActive
_RENDER, _DEVICE_ACTIVE = 0, 1
_CLSCTX_ALL = 23

_made: dict = {}
_threads = threading.local()


def _interfaces() -> Any:
    """The Core Audio interfaces, declared once: only the methods used, plus every slot before
    them, since a method is found by its place."""
    if "set" in _made:
        return _made["set"]
    from ctypes import HRESULT, POINTER, c_float, c_int, c_uint, c_void_p
    from ctypes.wintypes import DWORD
    from comtypes import COMMETHOD, GUID, IUnknown

    def slots(*names: str) -> list:
        return [COMMETHOD([], HRESULT, name) for name in names]

    class IAudioMeterInformation(IUnknown):
        _iid_ = GUID("{C02216F6-8C67-4B5B-9D00-D008E73E0064}")
        _methods_ = [COMMETHOD([], HRESULT, "GetPeakValue",
                               (["out"], POINTER(c_float), "pfPeak"))]

    class IAudioSessionControl(IUnknown):
        _iid_ = GUID("{F4B1A599-7266-4319-A8CA-E70ACB11E8CD}")
        _methods_ = [COMMETHOD([], HRESULT, "GetState", (["out"], POINTER(c_int), "pRetVal"))] + slots(
            "GetDisplayName", "SetDisplayName", "GetIconPath", "SetIconPath", "GetGroupingParam",
            "SetGroupingParam", "RegisterAudioSessionNotification",
            "UnregisterAudioSessionNotification")

    class IAudioSessionControl2(IAudioSessionControl):
        _iid_ = GUID("{BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D}")
        _methods_ = slots("GetSessionIdentifier", "GetSessionInstanceIdentifier") + [
            COMMETHOD([], HRESULT, "GetProcessId", (["out"], POINTER(DWORD), "pRetVal"))]

    class IAudioSessionEnumerator(IUnknown):
        _iid_ = GUID("{E2F5BB11-0570-40CA-ACDD-3AA01277DEE8}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(c_int), "SessionCount")),
            COMMETHOD([], HRESULT, "GetSession", (["in"], c_int, "SessionCount"),
                      (["out"], POINTER(POINTER(IAudioSessionControl)), "Session"))]

    class IAudioSessionManager2(IUnknown):
        _iid_ = GUID("{77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F}")
        _methods_ = slots("GetAudioSessionControl", "GetSimpleAudioVolume") + [
            COMMETHOD([], HRESULT, "GetSessionEnumerator",
                      (["out"], POINTER(POINTER(IAudioSessionEnumerator)), "SessionEnum"))]

    class IMMDevice(IUnknown):
        _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
        _methods_ = [COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID), "iid"),
                               (["in"], DWORD, "dwClsCtx"), (["in"], c_void_p, "pActivationParams"),
                               (["out"], POINTER(POINTER(IUnknown)), "ppInterface"))]

    class IMMDeviceCollection(IUnknown):
        _iid_ = GUID("{0BD7A1BE-7A1A-44DB-8397-CC5392387B5E}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(c_uint), "pcDevices")),
            COMMETHOD([], HRESULT, "Item", (["in"], c_uint, "nDevice"),
                      (["out"], POINTER(POINTER(IMMDevice)), "ppDevice"))]

    class IMMDeviceEnumerator(IUnknown):
        _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        _methods_ = [COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], c_int, "dataFlow"),
                               (["in"], DWORD, "dwStateMask"),
                               (["out"], POINTER(POINTER(IMMDeviceCollection)), "ppDevices"))]

    found = {
        "enumerator": IMMDeviceEnumerator,
        "manager": IAudioSessionManager2,
        "control2": IAudioSessionControl2,
        "meter": IAudioMeterInformation,
        "clsid": GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"),
    }
    _made["set"] = found
    return found


def _com_ready() -> None:
    """COM on this thread, once. A thread already in the other mode is still usable."""
    if getattr(_threads, "ready", False):
        return
    import comtypes
    try:
        comtypes.CoInitialize()
    except OSError:
        pass
    _threads.ready = True


def _name_of(pid: int) -> str:
    try:
        import psutil
        return os.path.basename(psutil.Process(pid).name()).lower()
    except Exception:
        return ""


def programs_making_sound() -> Optional[Set[str]]:
    """The executable names (lower case, e.g. "firefox.exe") making sound now; None where
    Windows' audio sessions cannot be read."""
    try:
        import comtypes
        ifaces = _interfaces()
        _com_ready()
        enumerator = comtypes.CoCreateInstance(ifaces["clsid"], ifaces["enumerator"],
                                               comtypes.CLSCTX_INPROC_SERVER)
        devices = enumerator.EnumAudioEndpoints(_RENDER, _DEVICE_ACTIVE)
        found: Set[str] = set()
        for n in range(devices.GetCount()):
            device = devices.Item(n)
            manager = device.Activate(ifaces["manager"]._iid_, _CLSCTX_ALL, None
                                      ).QueryInterface(ifaces["manager"])
            sessions = manager.GetSessionEnumerator()
            for k in range(sessions.GetCount()):
                control = sessions.GetSession(k)
                try:
                    if control.GetState() != _ACTIVE:
                        continue
                    pid = int(control.QueryInterface(ifaces["control2"]).GetProcessId())
                    if pid <= 0:
                        continue            # the system's own sounds
                    peak = float(control.QueryInterface(ifaces["meter"]).GetPeakValue())
                except Exception:
                    continue
                if peak > SOUND_AT_LEAST:
                    name = _name_of(pid)
                    if name:
                        found.add(name)
        return found
    except Exception:
        log.debug("could not read the audio sessions", exc_info=True)
        return None


def front_is_making_sound(executable: Optional[str]) -> Optional[bool]:
    """Whether the program behind the front window is among those making sound."""
    name = os.path.basename(str(executable or "")).lower()
    if not name:
        return None
    playing = programs_making_sound()
    if playing is None:
        return None
    return name in playing
