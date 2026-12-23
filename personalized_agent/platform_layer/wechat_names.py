"""WHO SAID IT IN A WECHAT GROUP (the user, 2026-12-22: "好的", to four things - the name above each bubble read,
people told apart by their avatars where it cannot be read, the names matched to contacts later, and a chat with
several people in it taken for a group).

WeChat on Windows gives its messages' words to UI Automation but not who sent them; in a group the sender's name is
drawn above the bubble, inside the message's item (`wechat_items.py` finds where: `name_box`). That line is read here
by RapidOCR (`rapid_ocr.py`, its own process) - only for an avatar not named before: a name once read is kept with
its avatar, and the next message under that avatar is named without reading anything. The lines to read in one
picture are put one under another and read at once. Nothing is written but that picture, for the recognizer to open,
and it is deleted as soon as it is read.

Where a name cannot be read, the messages are told apart by their avatars: "群成员1", "群成员2" in the order they
come in the picture (`sender_mark`).
"""

from __future__ import annotations

import logging
import os
import re
import tempfile
import threading
from typing import Any, Callable, Dict, List, Optional, Tuple

log = logging.getLogger(__name__)

#: Avatars named, the most recent last - so many kept.
KEPT = 400
#: A line to read is made at least this tall for the recognizer (measured 2026-12-22: a 25 px line read as nothing).
TALL_ENOUGH = 48
#: Between two lines in the picture read at once.
GAP = 24

_lock = threading.Lock()
_known: List[Tuple[Optional[str], Optional[str], str]] = []


def avatar_matches(a: Optional[str], b: Optional[str]) -> bool:
    """Two of `wechat_layout._avatar`'s fingerprints of one avatar - the rule `wechat_store._avatar_matches` keeps a
    conversation by."""
    if not a or not b:
        return False
    if a == b:
        return True
    try:
        ah, ac = a.split(":")
        bh, bc = b.split(":")
        colors_a, colors_b = list(map(int, ac.split(","))), list(map(int, bc.split(",")))
        return ((int(ah, 16) ^ int(bh, 16)).bit_count() <= 5 and len(colors_a) == len(colors_b) == 3
                and max(abs(x - y) for x, y in zip(colors_a, colors_b)) <= 1)
    except (ValueError, TypeError):
        return False


def _same(one: Tuple[Optional[str], Optional[str], str], avatar: Optional[str], steady: Optional[str]) -> bool:
    return bool((steady and one[1] and steady == one[1]) or (avatar and avatar_matches(one[0], avatar)))


def known_name(avatar: Optional[str], steady: Optional[str]) -> Optional[str]:
    """The name read before under this avatar, or None."""
    if not avatar and not steady:
        return None
    with _lock:
        for one in reversed(_known):
            if _same(one, avatar, steady):
                return one[2]
    return None


def remember(avatar: Optional[str], steady: Optional[str], name: str) -> None:
    if not name or (not avatar and not steady):
        return
    with _lock:
        _known[:] = [one for one in _known if not _same(one, avatar, steady)]
        _known.append((avatar, steady, name))
        del _known[:-KEPT]


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()[:120]


def to_read(capture: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The messages whose sender's name is still to be read from the picture."""
    out = []
    for message in capture.get("messages") or []:
        if message.get("sender_role") != "other" or message.get("sender_name"):
            continue
        name = known_name(message.get("sender_avatar"), message.get("sender_avatar_steady"))
        if name:
            message.update(sender_name=name, sender_name_basis="avatar_named_before")
        elif message.get("name_box"):
            out.append(message)
    return out


def _stacked(image: Any, boxes: List[List[int]]) -> Tuple[Any, List[Tuple[int, int]]]:
    """The lines one under another, each made tall enough, on the window's own background: the picture and the
    rows each takes in it."""
    from PIL import Image
    crops = []
    for x, y, w, h in boxes:
        crop = image.crop((x, y, x + w, y + h))
        if crop.height < TALL_ENOUGH:
            times = TALL_ENOUGH / max(1, crop.height)
            crop = crop.resize((round(crop.width * times), TALL_ENOUGH), Image.Resampling.BICUBIC)
        crops.append(crop)
    corner = image.getpixel((max(0, boxes[0][0]), max(0, boxes[0][1])))
    width = max(one.width for one in crops)
    height = sum(one.height for one in crops) + GAP * (len(crops) + 1)
    sheet = Image.new("RGB", (width, height), corner)
    rows, at = [], GAP
    for crop in crops:
        sheet.paste(crop, (0, at))
        rows.append((at, at + crop.height))
        at += crop.height + GAP
    return sheet, rows


def read_names(image: Any, capture: Dict[str, Any],
               read: Optional[Callable[[str], Optional[List[Dict[str, Any]]]]] = None) -> int:
    """The senders' names read from the window's picture into `capture`'s messages (`sender_name`), then each
    message without one marked by its avatar (`sender_mark`), and the chat taken for a group when several people
    are in it. How many names were read from the picture."""
    waiting = to_read(capture)
    got = 0
    if waiting:
        if read is None:
            from .rapid_ocr import process
            read = process().read
        picture = image.convert("RGB")
        sheet, rows = _stacked(picture, [m["name_box"] for m in waiting])
        handle, path = tempfile.mkstemp(suffix=".png", prefix="wx-names-")
        os.close(handle)
        try:
            sheet.save(path, format="PNG")
            lines = read(path) or []
        except Exception:
            log.debug("WeChat's senders could not be read", exc_info=True)
            lines = []
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
        for message, (upper, lower) in zip(waiting, rows):
            said = [one for one in lines if upper - 4 <= one["y"] + one["h"] / 2 <= lower + 4]
            name = _clean(" ".join(one["text"] for one in sorted(said, key=lambda one: one["x"])))
            if name:
                got += 1
                message.update(sender_name=name, sender_name_basis="read_above_bubble")
                remember(message.get("sender_avatar"), message.get("sender_avatar_steady"), name)
    mark_and_kind(capture)
    return got


def mark_and_kind(capture: Dict[str, Any]) -> None:
    """Each other person's message without a name marked by its avatar ("群成员1", "群成员2"), and the chat a
    group when two or more people other than the user are in it - by their names or their avatars."""
    seen: List[Optional[str]] = []
    names = set()
    for message in capture.get("messages") or []:
        if message.get("sender_role") != "other":
            continue
        avatar = message.get("sender_avatar")
        if message.get("sender_name"):
            names.add(message["sender_name"])
        if not avatar:
            continue
        index = next((i for i, one in enumerate(seen) if avatar_matches(one, avatar)), None)
        if index is None:
            seen.append(avatar)
            index = len(seen) - 1
        if not message.get("sender_name"):
            message["sender_mark"] = f"群成员{index + 1}"
    if capture.get("conversation_type") != "group" and (len(names) >= 2 or len(seen) >= 2):
        capture["conversation_type"] = "group"
        capture["conversation_type_basis"] = "several_senders"


__all__ = ["avatar_matches", "known_name", "remember", "to_read", "read_names", "mark_and_kind"]
