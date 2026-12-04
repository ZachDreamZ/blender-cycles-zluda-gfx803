"""Blender GPU guard - installed as a core startup script so it runs on EVERY launch.

Why here: `scripts/startup/*.py` is executed at register time by the binary itself, which means it
runs for the GUI, for `blender -b`, and even for `blender -b --factory-startup` (factory startup
disables *user* add-ons and preferences, not the install's own startup scripts).

Handlers are decorated with @persistent because Blender clears the handler lists when it loads a
.blend file - without that, everything registered here would vanish the moment the startup file or
any user file is opened.

What it enforces:
  1. GPU backend is pinned to VULKAN - but only when a Vulkan ICD is actually installed, so this
     can never leave Blender unable to start on a machine without Vulkan.
  2. A brand-new / unsaved scene is switched to EEVEE, which always renders on the GPU.
  3. Cycles uses the CUDA device whenever one is enumerated. With the ZLUDA setup that device is
     the AMD card, e.g. "AMD Radeon RX590 GME [ZLUDA]": nvcuda.dll (ZLUDA) sits next to blender.exe
     and translates the NVRTC-built Cycles PTX for gfx803. If no CUDA device exists, Cycles is set
     back to CPU so it never silently pretends to be on the GPU.
  4. Every launch appends one line to the guard log (version, mode, backend, engine, GPU device).

Set GUARD_VERSION or edit the constants below; nothing else on disk is touched.
"""

GUARD_VERSION = "1.0"
PIN_VULKAN = True
LOG_PATH = None  # None -> ~/.cache/blender-gpu-guard.log

import bpy
import os
import sys
import time


def _log_path():
    if LOG_PATH:
        return os.path.expanduser(LOG_PATH)
    return os.path.join(os.path.expanduser("~"), ".cache", "blender-gpu-guard.log")


LOG_FILE = _log_path()

_cuda = {"checked": False, "ok": False, "names": []}
_vulkan = {"checked": False, "ok": False}


def _log(msg):
    try:
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        # keep the log bounded: rotate once past 256 KB
        try:
            if os.path.getsize(LOG_FILE) > 262144:
                os.replace(LOG_FILE, LOG_FILE + ".1")
        except OSError:
            pass
        with open(LOG_FILE, "a", encoding="utf-8") as fh:
            fh.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


def _vulkan_installed():
    """True when a Vulkan loader is installed. It is the GPU driver that puts vulkan-1.dll there,
    not Windows, so its presence is the signal Blender's own launcher uses as well - and pinning
    VULKAN without one would stop Blender from starting."""
    if _vulkan["checked"]:
        return _vulkan["ok"]
    _vulkan["checked"] = True
    ok = False
    try:
        if sys.platform == "win32":
            root = os.environ.get("SystemRoot", r"C:\Windows")
            ok = os.path.exists(os.path.join(root, "System32", "vulkan-1.dll"))
            if not ok:
                import winreg
                try:
                    key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Khronos\Vulkan\Drivers")
                    try:
                        ok = winreg.QueryInfoKey(key)[1] > 0
                    finally:
                        winreg.CloseKey(key)
                except OSError:
                    ok = False
        else:
            ok = os.path.isdir("/usr/share/vulkan/icd.d") or os.path.isdir("/etc/vulkan/icd.d")
    except Exception:
        ok = False
    _vulkan["ok"] = ok
    return ok


def _gpu_renderer():
    try:
        import gpu
        return "%s / %s / %s" % (gpu.platform.renderer_get(), gpu.platform.backend_type_get(),
                                 gpu.platform.vendor_get())
    except Exception as exc:
        return "gpu-unavailable (%s)" % type(exc).__name__


def _pin_backend():
    try:
        system = bpy.context.preferences.system
        if not PIN_VULKAN:
            return system.gpu_backend
        if not _vulkan_installed():
            # Leave the user's choice alone; never force a backend that may not start.
            _log("no vulkan loader found - backend left at %s" % system.gpu_backend)
            return system.gpu_backend
        if system.gpu_backend != 'VULKAN':
            system.gpu_backend = 'VULKAN'
            _log("backend switched to VULKAN")
        return system.gpu_backend
    except Exception as exc:
        _log("backend pin failed: %r" % (exc,))
        return None


def _cycles_prefs():
    try:
        return bpy.context.preferences.addons["cycles"].preferences
    except Exception:
        return None


def _ensure_cuda():
    """Probe the CUDA backend once. Returns True when a CUDA device is usable."""
    if _cuda["checked"]:
        return _cuda["ok"]
    _cuda["checked"] = True
    prefs = _cycles_prefs()
    if prefs is None:
        _cuda["checked"] = False
        return False
    old = getattr(prefs, "compute_device_type", "NONE")
    try:
        prefs.compute_device_type = 'CUDA'
        prefs.get_devices()
        cuda = [d for d in prefs.devices if d.type == 'CUDA']
        for d in cuda:
            d.use = True
        _cuda["names"] = [d.name for d in cuda]
        _cuda["ok"] = bool(cuda)
        if cuda:
            _log("cycles CUDA ready: %s" % ", ".join(_cuda["names"]))
        else:
            prefs.compute_device_type = old
            _log("cycles CUDA unavailable (no CUDA/ZLUDA device enumerated)")
    except Exception as exc:
        _log("cycles CUDA probe failed: %r" % (exc,))
        _cuda["ok"] = False
        try:
            prefs.compute_device_type = old
        except Exception:
            pass
    return _cuda["ok"]


def _scene_or_none():
    try:
        return bpy.context.scene
    except Exception:
        scenes = getattr(bpy.data, "scenes", None)
        return scenes[0] if scenes else None


def _gpu_default(scene):
    """Fresh, unsaved scene -> EEVEE (GPU). Saved files keep whatever engine they were saved with."""
    try:
        if bpy.data.filepath == "" and scene.render.engine == 'CYCLES':
            scene.render.engine = 'BLENDER_EEVEE'
            _log("new scene defaulted to EEVEE (GPU)")
    except Exception:
        pass


def _force_cycles_gpu(scene):
    if scene is None or scene.render.engine != 'CYCLES':
        return
    try:
        if _ensure_cuda():
            if scene.cycles.device != 'GPU':
                scene.cycles.device = 'GPU'
                _log("cycles device forced to GPU (%s)" % ", ".join(_cuda["names"]))
        else:
            if scene.cycles.device == 'GPU':
                scene.cycles.device = 'CPU'
                _log("cycles GPU requested but no CUDA device -> CPU")
    except Exception as exc:
        _log("cycles device enforcement failed: %r" % (exc,))


def _announce(tag="launch"):
    try:
        mode = "background" if bpy.app.background else "gui"
        scene = _scene_or_none()
        engine = scene.render.engine if scene else "-"
        _log("%s blender=%s mode=%s backend=%s engine=%s gpu=%s" % (
            tag, bpy.app.version_string, mode, _pin_backend(), engine, _gpu_renderer()))
    except Exception as exc:
        _log("%s error: %r" % (tag, exc))


@bpy.app.handlers.persistent
def _on_load(*_args):
    _pin_backend()
    for scene in bpy.data.scenes:
        _gpu_default(scene)
        _force_cycles_gpu(scene)
    _announce("loaded")


@bpy.app.handlers.persistent
def _on_render_pre(scene, *_args):
    try:
        _force_cycles_gpu(scene)
        _log("render_pre engine=%s device=%s backend=%s" % (
            scene.render.engine,
            getattr(scene.cycles, "device", "-") if scene.render.engine == 'CYCLES' else "-",
            _pin_backend()))
    except Exception as exc:
        _log("render_pre error: %r" % (exc,))


def _register():
    for name, fn in (("load_post", _on_load), ("render_pre", _on_render_pre)):
        lst = getattr(bpy.app.handlers, name)
        if fn not in lst:
            lst.append(fn)


_register()
_pin_backend()
_log("boot guard=%s blender=%s mode=%s pid=%s" % (
    GUARD_VERSION, bpy.app.version_string,
    "background" if bpy.app.background else "gui", os.getpid()))


def register():
    """Blender 5.x requires startup scripts to expose register(); handlers are already live."""
    _register()


def unregister():
    pass


def _gui_announce_once():
    """Runs once, 1.5 s after the GUI window is up. Returning None unregisters the timer.
    (Returning False would be read as a 0.0 interval and re-fire in a tight loop.)"""
    _pin_backend()
    _ensure_cuda()
    _announce("gui-timer")
    return None


if not bpy.app.background:
    try:
        bpy.app.timers.register(_gui_announce_once, first_interval=1.5)
    except Exception:
        pass
