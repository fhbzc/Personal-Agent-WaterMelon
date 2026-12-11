"""Character system (sections 6, 112).

A character package is a directory of image assets plus a manifest:

    character_name/
        manifest.json
        idle/  talking/  thinking/  notification/  assets/

Packages come from two places:

* **built-in** packages ship inside the application bundle and are read-only at
  runtime (section 112) - the application never writes there;
* **installed** packages live in the internal data directory and can be added
  later without code changes.

No 3D model generation is involved; appearances are image assets.
"""

from __future__ import annotations

import json
import logging
import shutil
import base64
import io
from pathlib import Path
from typing import Any, Dict, List, Optional

log = logging.getLogger(__name__)

STATES = ("idle", "talking", "thinking", "notification")
#: The avatar there is when none was chosen.
DEFAULT_CHARACTER = "watermelon"


def avatar_name(config: Any, characters: Any = None) -> str:
    """What the avatar - and so the agent - is called: the name the user
    gave it, or, where they gave none, the avatar's own name."""
    given = str(config.get("agent_name", "") or "").strip()
    if given:
        return given
    chosen = str(config.get("character", DEFAULT_CHARACTER) or DEFAULT_CHARACTER)
    package = None
    if characters is not None:
        try:
            package = characters.get(chosen)
        except Exception:                      # a name, whatever happens
            package = None
    if package and str(package.get("display_name") or "").strip():
        return str(package["display_name"]).strip()
    if chosen == DEFAULT_CHARACTER:
        from .watermelon import DISPLAY_NAME
        return DISPLAY_NAME
    return chosen.replace("-", " ").replace("_", " ").title()

def drawn_live(package: Any) -> Any:
    """THE MODULE A PACKAGE'S FACE IS DRAWN LIVE WITH (its `Watermelon`, `RIG`, `facing_for`), or
    None for one shown as its pictures. The flat watermelon (the user, 2026-11-10: "把这个新的扁平西瓜
    变成另外一个可选的avatar, 不要改之前的avatar") is drawn by its own module; every other
    watermelon by the first one's."""
    rig = (package or {}).get("rig") or {}
    if rig.get("kind") != "watermelon":
        return None
    if rig.get("variant") == "flat":
        from . import watermelon_flat as art
    else:
        from . import watermelon as art
    return art


try:
    from PIL import Image

    PIL_AVAILABLE = True
except Exception:  # pragma: no cover - optional dependency
    PIL_AVAILABLE = False


class CharacterManager:
    def __init__(self, builtin_dir: Path, installed_dir: Path) -> None:
        self.builtin_dir = Path(builtin_dir)
        self.installed_dir = Path(installed_dir)
        self.installed_dir.mkdir(parents=True, exist_ok=True)

    # -- lookup -------------------------------------------------------------
    def _roots(self) -> List[tuple]:
        return [(self.installed_dir, "installed"), (self.builtin_dir, "builtin")]

    def list_characters(self) -> List[Dict[str, Any]]:
        packages: Dict[str, Dict[str, Any]] = {}
        for root, origin in reversed(self._roots()):  # installed overrides builtin
            if not root.exists():
                continue
            for directory in sorted(root.iterdir()):
                manifest_path = directory / "manifest.json"
                if not directory.is_dir() or not manifest_path.exists():
                    continue
                try:
                    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                except ValueError:
                    log.warning("character package %s has an invalid manifest", directory.name)
                    continue
                packages[directory.name] = {
                    **manifest,
                    "name": manifest.get("name", directory.name),
                    "path": str(directory),
                    "origin": origin,
                    "read_only": origin == "builtin",
                }
        return list(packages.values())

    def _locate(self, name: str) -> Optional[Path]:
        for root, _origin in self._roots():
            candidate = root / name
            if (candidate / "manifest.json").exists():
                return candidate
        return None

    def get(self, name: str) -> Optional[Dict[str, Any]]:
        directory = self._locate(name)
        if directory is None:
            return None
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        frames = {}
        for state in STATES:
            state_dir = directory / state
            frames[state] = (
                [str(p) for p in sorted(state_dir.glob("*.png"))] if state_dir.exists() else []
            )
        return {
            **manifest,
            "name": manifest.get("name", directory.name),
            "path": str(directory),
            "origin": "builtin" if directory.parent == self.builtin_dir else "installed",
            "read_only": directory.parent == self.builtin_dir,
            "frames": frames,
        }

    def create_avatar(self, image_data: str, name: str = "custom-avatar",
                      pixel_art: bool = False) -> Dict[str, Any]:
        """Create (or replace) an installed avatar from a browser image data URL.

        A custom avatar is a regular character package.  Reusing its one image
        for each state keeps it usable by the desktop animation code without
        pretending that a still image has state-specific animation.
        """
        if not PIL_AVAILABLE:
            raise ValueError("creating an avatar requires Pillow")
        if not isinstance(image_data, str) or not image_data.startswith("data:image/"):
            raise ValueError("avatar must be an image data URL")
        try:
            encoded = image_data.split(",", 1)[1]
            raw = base64.b64decode(encoded, validate=True)
        except (IndexError, ValueError, UnicodeError) as exc:
            raise ValueError("avatar image data is invalid") from exc
        if not raw or len(raw) > 4 * 1024 * 1024:
            raise ValueError("avatar image must be no larger than 4 MB")
        try:
            with Image.open(io.BytesIO(raw)) as source:
                source.verify()
            with Image.open(io.BytesIO(raw)) as source:
                image = source.convert("RGBA")
        except Exception as exc:
            raise ValueError("avatar image could not be read") from exc

        # Crop to the centre square, then use a predictable asset size for the
        # always-on-top desktop window.
        edge = min(image.width, image.height)
        if edge < 1:
            raise ValueError("avatar image has no visible size")
        left, top = (image.width - edge) // 2, (image.height - edge) // 2
        image = image.crop((left, top, left + edge, top + edge)).resize(
            (128, 128), Image.NEAREST if pixel_art else Image.LANCZOS
        )

        target = self.installed_dir / name
        staging = self.installed_dir / (name + ".new")
        shutil.rmtree(staging, ignore_errors=True)
        try:
            for state in STATES:
                state_dir = staging / state
                state_dir.mkdir(parents=True, exist_ok=True)
                image.save(state_dir / "frame_00.png", format="PNG")
            manifest = {
                "name": name,
                "display_name": "Custom avatar",
                "description": "Made from a picture of your own.",
                "version": "1.0.0",
                "author": "You",
                "states": list(STATES),
                "size": [128, 128],
                "fallback": "image",
            }
            (staging / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            if target.exists():
                shutil.rmtree(target)
            staging.replace(target)
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        return self.get(name) or {}

    def described(self, name: str, layers: bool = False) -> Optional[Dict[str, Any]]:
        """One character as the settings page draws it: its name, a still,
        and - for one with a face drawn live - its rig and, asked for, the
        body and leaves the face is drawn on."""
        package = self.get(name)
        if package is None:
            return None
        out = {"name": package["name"],
               "display_name": package.get("display_name") or package["name"],
               # WHICH ONE, AND WHAT IT IS LIKE (the Overview's avatars; the user, 2026-12-03: "每个avatar有一个description")
               "label": package.get("label") or package.get("display_name") or package["name"],
               "description": str(package.get("description") or ""),
               "preview": self.preview(package["name"])}
        if package.get("rig"):
            out["rig"] = package["rig"]
            if layers:
                from .watermelon import layers_of
                out["layers"] = layers_of(package["path"])
        return out

    def preview(self, name: str) -> str:
        """Return the first idle frame as a small browser-safe data URL."""
        package = self.get(name)
        frames = (package or {}).get("frames", {}).get("idle", [])
        if not frames:
            return ""
        try:
            return "data:image/png;base64," + base64.b64encode(
                Path(frames[0]).read_bytes()).decode("ascii")
        except OSError:
            return ""

    def describe(self) -> Dict[str, Any]:
        return {
            "builtin_dir": str(self.builtin_dir),
            "installed_dir": str(self.installed_dir),
            "packages": [
                {"name": p["name"], "origin": p["origin"], "read_only": p["read_only"]}
                for p in self.list_characters()
            ],
        }


# ---------------------------------------------------------------------------
# Build-time asset generation
# ---------------------------------------------------------------------------
def generate_default_package(target_dir: Path) -> Path:
    """Create the built-in avatar package: Watermelon (watermelon.py).

    Run at build time (see ``build/prepare_assets.py``) so release artifacts
    ship real image assets and the runtime never writes into its own resources.
    """
    if not PIL_AVAILABLE:
        raise RuntimeError("Pillow is required to generate character assets")
    from .watermelon import write_package
    return write_package(Path(target_dir))
