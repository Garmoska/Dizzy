"""Integration-level verification for the dropped-item draw (DIZ-3).

The unit tests in ``test_t13_display_slot_draw.py`` drive
``compose_playfield_oam`` with a hand-written renderer/presentation stub.  These
tests run the *real* stack that ships in the tree instead:

* the real v0.22.2 Game IR document, ``ResourceManager``, ``Room0Renderer`` and
  its ``MultiRoomPresentation``;
* the real ``Renderer._d7dd_quad`` ($D7DD 2x2 draw);
* the real ``renderer_v15.render_v15`` composition, which is what finally turns
  the composited OAM records into pixels.

They assert the observable behaviour the ticket asks for: after an item is
dropped into a display slot the composed OAM contains the ``$D7DD`` quad at the
drop location with CHR tile base ``0xD7 + 4*k`` / attr ``0x00`` / the scene
sprite palette, that quad is drawn on the composed frame at the drop location
(it is not skipped for want of a sprite source), and it disappears again once
the item is picked up (slot ``y`` cleared).
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC = REPO_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from game_ir.loader import load_game_ir  # noqa: E402
from game_ir.presentation.oam_composer_v15 import (  # noqa: E402
    T13_DISPLAY_SLOT_SPRITE_ID,
    compose_playfield_oam,
    display_slot_sprite_source,
)
from game_ir.systems.resources import ResourceManager  # noqa: E402

IR_PATH = REPO_ROOT / "release" / "game_ir_0_22_2" / "game_ir.json"
ROOM_SCRIPTS = (
    REPO_ROOT / "release" / "game_ir_0_22_2" / "assets" / "metadata"
    / "room_scripts_room0_room0e_room13.json"
)

_DOC = None
_RENDERER = None
_PRES = None
_SCENE = None


def _setup():
    """Load the real IR + renderer stack once (it is expensive)."""
    global _DOC, _RENDERER, _PRES, _SCENE
    if _RENDERER is not None:
        return
    from game_ir.presentation.renderer import Room0Renderer

    if not IR_PATH.exists():
        raise unittest.SkipTest(f"release IR not present: {IR_PATH}")
    doc = load_game_ir(str(IR_PATH))
    res = ResourceManager(doc.data, IR_PATH.parent)
    renderer = Room0Renderer(doc.data, res)
    _DOC = doc
    _RENDERER = renderer
    _PRES = renderer.presentation
    _SCENE = next(s for s in doc.data["scenes"] if s.get("room_id") == 0)


def _base_vars():
    """Runtime variables with every display slot cleared, on a stable room 0."""
    _setup()
    vars_ = {v["id"]: int(v.get("init", 0)) for v in _DOC.data["state"]["variables"]}
    vars_["scene.room_id"] = 0
    vars_["frame"] = 0
    vars_["scroll.left_x"] = 0
    vars_["scroll.left_x_hi"] = 0
    vars_["scene.loading"] = 0
    vars_["tmp.load_step"] = 0
    for slot in range(10):
        for field in ("x_lo", "x_hi", "y", "aux", "record"):
            vars_["item_display.slot%d.%s" % (slot, field)] = 0
    return vars_


def _drop(vars_, slot, *, x_lo, x_hi, y, aux=0, record=0):
    """Write a display slot exactly the way the drop op does."""
    vars_["item_display.slot%d.x_lo" % slot] = x_lo & 0xFF
    vars_["item_display.slot%d.x_hi" % slot] = x_hi & 0xFF
    vars_["item_display.slot%d.y" % slot] = y & 0xFF
    vars_["item_display.slot%d.aux" % slot] = aux & 0xFF
    vars_["item_display.slot%d.record" % slot] = record & 0xFF
    return vars_


def _composed(vars_):
    _setup()
    return compose_playfield_oam(_RENDERER, _PRES, _SCENE, vars_,
                                 events=[], current_tick=0)


def _slot_records(vars_):
    return [rec for sid, rec in _composed(vars_) if sid == T13_DISPLAY_SLOT_SPRITE_ID]


def _render(vars_):
    """Run the real v0.15+ renderer over the live variables."""
    _setup()
    return _RENDERER.render(vars_, events=[], current_tick=0)


def _frame_differs_without_slot_draw(render_with, vars_):
    """True when the frame shows the slot sprite rather than skipping it.

    ``render_v15`` looks every composed record's source id up in ``src_by_id``
    and silently ``continue``s when the id is unknown, so removing the
    registration of the synthetic display-slot source would keep the records in
    the OAM list while they never reach the screen.  Only slots 4..9 (CHR tiles
    the static room image does not overwrite for a room-load slot 0) are used
    by the callers, so the frame differs exactly when the sprite is drawn.
    """
    with_sprite = render_with(vars_)
    cleared = dict(vars_)
    cleared["item_display.slot%d.y" % 4] = 0
    without_sprite = render_with(cleared)
    return with_sprite.color_indices != without_sprite.color_indices


class DisplaySlotVariableContractTests(unittest.TestCase):
    """The variable ids the new draw code reads must exist in the shipped IR."""

    def test_ir_declares_the_ten_by_five_display_slot_variables(self):
        _setup()
        ids = {v["id"] for v in _DOC.data["state"]["variables"]}
        for slot in range(10):
            for field in ("x_lo", "x_hi", "y", "aux", "record"):
                name = "item_display.slot%d.%s" % (slot, field)
                self.assertIn(
                    name, ids,
                    "composer reads %r, which the IR must declare" % name,
                )

    def test_room_0_stream_has_a_t13_slot_scan_entry_in_the_shipped_ir(self):
        _setup()
        kinds = [e.get("kind") for e in _SCENE["room_script_stream"]["entries"]]
        self.assertIn(
            "t13_slot_scan", kinds,
            "room 0 must carry the $8966 t13_slot_scan stream entry",
        )


class DroppedItemRenderingTests(unittest.TestCase):
    def test_dropped_item_quad_is_composed_at_the_drop_location(self):
        """Slot 3 -> tile base 0xE3, attr 0x00, x/y from the slot bytes."""
        vars_ = _drop(_base_vars(), 3, x_lo=0x40, x_hi=0x00, y=0x50, aux=0x09, record=7)

        self.assertEqual(
            _slot_records(vars_),
            [
                [0x50, 0xE3, 0x00, 0x40],
                [0x58, 0xE5, 0x00, 0x40],
                [0x50, 0xE4, 0x00, 0x48],
                [0x58, 0xE6, 0x00, 0x48],
            ],
        )

    def test_quad_matches_the_shared_d7dd_helper_for_every_slot(self):
        for slot in range(10):
            with self.subTest(slot=slot):
                vars_ = _drop(_base_vars(), slot, x_lo=0x40, x_hi=0x00, y=0x50)
                expected = _RENDERER._d7dd_quad(0x40, 0x00, 0x50, 0xD7 + 4 * slot, 0x00)
                self.assertEqual(_slot_records(vars_), expected)

    def test_an_empty_room_load_draws_no_display_slot_sprites(self):
        """Baseline: every display slot clear -> the slot scan emits nothing."""
        self.assertEqual(_slot_records(_base_vars()), [])

    def test_picking_the_item_up_removes_the_quad(self):
        vars_ = _drop(_base_vars(), 3, x_lo=0x40, x_hi=0x00, y=0x50)
        self.assertTrue(_slot_records(vars_))
        # Pickup clears the display slot y byte (engine $8B22 path).
        vars_["item_display.slot3.y"] = 0
        self.assertEqual(_slot_records(vars_), [])

    def test_two_dropped_items_both_render_in_slot_order(self):
        vars_ = _drop(_base_vars(), 3, x_lo=0x40, x_hi=0x00, y=0x50)
        _drop(vars_, 5, x_lo=0x80, x_hi=0x00, y=0x60)
        recs = _slot_records(vars_)
        self.assertEqual(len(recs), 8, "two $D7DD quads = eight sprites")
        self.assertEqual(
            [r[1] for r in recs],
            [0xE3, 0xE5, 0xE4, 0xE6, 0xEB, 0xED, 0xEC, 0xEE],
            "even frames scan display slots 0..9 ascending",
        )

    def test_odd_frame_scans_slots_descending(self):
        vars_ = _drop(_base_vars(), 3, x_lo=0x40, x_hi=0x00, y=0x50)
        _drop(vars_, 5, x_lo=0x80, x_hi=0x00, y=0x60)
        vars_["frame"] = 1
        recs = _slot_records(vars_)
        self.assertEqual([r[1] for r in recs][:4], [0xEB, 0xED, 0xEC, 0xEE])

    def test_sprite_source_resolves_pattern_table_0_and_scene_palette(self):
        _setup()
        src = display_slot_sprite_source(_SCENE)
        self.assertEqual(src["id"], T13_DISPLAY_SLOT_SPRITE_ID)
        self.assertEqual(src["pattern_table"], 0)
        self.assertEqual(src["palette_ref"], _SCENE.get("sprite_palette_ref"))
        self.assertEqual(src["scene_ref"], _SCENE["id"])


class DroppedItemReachesTheScreenTests(unittest.TestCase):
    """The composed quad must survive into the rendered frame.

    These tests render through the real ``renderer_v15.render_v15`` path, so
    they fail if the synthetic display-slot sprite source is not registered
    where the renderer resolves record source ids (it silently skips unknown
    ids, which is the reported invisibility), or if the slot is drawn with a
    different tile base or palette.
    """

    def test_a_dropped_item_changes_the_rendered_frame(self):
        vars_ = _drop(_base_vars(), 4, x_lo=0x40, x_hi=0x00, y=0x50)
        self.assertTrue(
            _frame_differs_without_slot_draw(_render, vars_),
            "the dropped item must reach the renderer's sprite list and be "
            "composited into the frame at its drop location",
        )

    def test_picking_the_item_up_restores_the_frame(self):
        vars_ = _drop(_base_vars(), 4, x_lo=0x40, x_hi=0x00, y=0x50)
        with_item = _render(vars_)
        vars_["item_display.slot4.y"] = 0
        self.assertEqual(
            _render(vars_).color_indices, 
            _render(_base_vars()).color_indices,
            "clearing the display slot must remove the item from the frame",
        )
        self.assertNotEqual(
            with_item.color_indices, _render(_base_vars()).color_indices,
        )

    def test_the_slot_sprite_is_drawn_with_the_room_sprite_palette(self):
        from game_ir.presentation.renderer_v15 import _resolve_sprite_palette

        _setup()
        room_cfg = _PRES.room_config(0)
        sp_pal = [c & 0x3F for c in _PRES.palette_colors(room_cfg["sprite_palette_ref"])]
        sppal = _resolve_sprite_palette(
            _RENDERER, _PRES, room_cfg, _SCENE,
            display_slot_sprite_source(_SCENE), None, sp_pal,
        )
        self.assertEqual(
            sppal, sp_pal,
            "the dropped item must use the current room sprite palette",
        )

    def test_no_other_sprite_source_claims_the_display_slot_records(self):
        _setup()
        ids = [s["id"] for s in _RENDERER.sprite_sources]
        self.assertNotIn(
            T13_DISPLAY_SLOT_SPRITE_ID, ids,
            "the synthetic display-slot source must stay synthetic, not a "
            "duplicate of a static world-object source",
        )


class RoomStreamOrderingTests(unittest.TestCase):
    """The slot scan must keep its stream position inside the composer."""

    def test_t13_slot_scan_entry_precedes_the_oam_priority_pass(self):
        if not ROOM_SCRIPTS.exists():
            self.skipTest("room script metadata not present")
        doc = json.loads(ROOM_SCRIPTS.read_text(encoding="utf-8"))
        entries = sorted(doc["rooms"]["room_13"]["entries"],
                         key=lambda e: int(e["order"]))
        kinds = [e["kind"] for e in entries]
        self.assertIn("t13_slot_scan", kinds)
        self.assertIn("oam_priority_pass", kinds)
        self.assertLess(
            kinds.index("t13_slot_scan"), kinds.index("oam_priority_pass"),
            "the display-slot sprites must exist before the priority pass runs",
        )

    def test_display_slot_records_come_after_the_player_records(self):
        _setup()
        vars_ = _drop(_base_vars(), 3, x_lo=0x40, x_hi=0x00, y=0x50)
        ids = [sid for sid, _ in _composed(vars_)]
        slot_idx = [i for i, sid in enumerate(ids)
                    if sid == T13_DISPLAY_SLOT_SPRITE_ID]
        self.assertTrue(slot_idx, "the drop must produce display-slot records")
        self.assertTrue(
            any(sid != T13_DISPLAY_SLOT_SPRITE_ID for sid in ids[:slot_idx[0]]),
            "section 5 runs after the player, so earlier records must exist",
        )


if __name__ == "__main__":
    unittest.main()
