"""Tests for the dropped-item display-slot draw (DIZ-3).

Dropped inventory items live in the ten T13 display slots
(``item_display.slot{0..9}.{x_lo,x_hi,y,aux,record}``) and are drawn by the
``t13_slot_scan`` room-script stream entry (ROM ``$8966``) with the ``$D7DD``
2x2 quad at CHR tile base ``0xD7 + 4*k`` and OAM attr ``0x00``.  Before the
fix the composer only drew the static ``scene.world_objects`` entries, so a
dropped item existed in the world (pickup still worked) but never appeared on
screen.

These tests drive ``compose_playfield_oam`` with a minimal renderer/pres stub
and assert the emitted sprites for a populated display slot.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from game_ir.presentation.oam_composer_v15 import (  # noqa: E402
    T13_DISPLAY_SLOT_SPRITE_ID,
    compose_playfield_oam,
)
from game_ir.systems.render import Renderer  # noqa: E402

SCENE_ID = "room_0"
SPRITE_PALETTE_REF = "palette.room0_sprites"

T13_SLOT_SCAN_STREAM = {
    "entries": [
        {
            "id": "room_0.script.04",
            "kind": "t13_slot_scan",
            "order": 4,
            "parameters": {},
        },
    ],
}


class _PresStub:
    """Presentation stub supplying the frame parity and event lookup."""

    frame_counter = {"ir_var": "frame"}

    def semantic_oam_vars(self, vars_):
        return vars_

    def event_index(self, events):
        return None

    def room_config(self, room_id):
        return {"sprite_palette_ref": SPRITE_PALETTE_REF}


class _RendererStub:
    """Renderer stub exposing only what the composer reads.

    ``_d7dd_quad`` / ``_d85a_quad`` are borrowed from the real ``Renderer`` so
    the tests pin the composer to the shared $D7DD geometry rather than to a
    copy of it.
    """

    _d7dd_quad = staticmethod(Renderer._d7dd_quad)
    _d85a_quad = staticmethod(Renderer._d85a_quad)

    def __init__(self, scene):
        self.scene = scene
        self.sprite_sources = []

    def build_semantic_oam(self, oam_vars, *, events=None, current_tick=None):
        return {"sources": {}}


def _make_scene(world_objects=()):
    return {
        "id": SCENE_ID,
        "room_id": 0,
        "sprite_palette_ref": SPRITE_PALETTE_REF,
        "world_objects": list(world_objects),
        "script_handlers": [],
        "room_script_stream": T13_SLOT_SCAN_STREAM,
    }


def _slot_vars(index, *, x_lo, x_hi, y, aux=0, record=0):
    names = {}
    for key, value in (
        ("x_lo", x_lo),
        ("x_hi", x_hi),
        ("y", y),
        ("aux", aux),
        ("record", record),
    ):
        names["item_display.slot%d.%s" % (index, key)] = value
    return names


def _compose(vars_, scene=None, renderer=None):
    scene = scene or _make_scene()
    renderer = renderer or _RendererStub(scene)
    return compose_playfield_oam(renderer, _PresStub(), scene, vars__or_default(vars_))


def vars__or_default(vars_):
    out = {"frame": 0, "scroll.left_x": 0, "scroll.left_x_hi": 0}
    out.update(vars_)
    return out


class DroppedItemVisibilityTests(unittest.TestCase):
    def test_dropped_item_in_display_slot_three_is_drawn(self):
        """A freshly dropped item uses slot 3 -> CHR tile base 0xE3."""
        vars_ = _slot_vars(3, x_lo=0x40, x_hi=0x00, y=0x50, aux=0x09, record=7)

        composed = _compose(vars_)

        slot_recs = [r for sid, r in composed if sid == T13_DISPLAY_SLOT_SPRITE_ID]
        self.assertEqual(
            slot_recs,
            [
                [0x50, 0xE3, 0x00, 0x40],
                [0x58, 0xE5, 0x00, 0x40],
                [0x50, 0xE4, 0x00, 0x48],
                [0x58, 0xE6, 0x00, 0x48],
            ],
            "the $D7DD quad for slot 3 must use tile base 0xD7 + 4*3 = 0xE3",
        )

    def test_every_display_slot_uses_its_own_tile_base(self):
        for slot in range(10):
            with self.subTest(slot=slot):
                vars_ = _slot_vars(slot, x_lo=0x40, x_hi=0x00, y=0x50)
                composed = _compose(vars_)
                tiles = [r[1] for sid, r in composed if sid == T13_DISPLAY_SLOT_SPRITE_ID]
                base = 0xD7 + 4 * slot
                self.assertEqual(tiles, [base, base + 2, base + 1, base + 3])

    def test_inactive_display_slot_draws_nothing(self):
        """A slot is active iff its y byte is non-zero."""
        vars_ = _slot_vars(3, x_lo=0x40, x_hi=0x00, y=0x00)
        composed = _compose(vars_)
        self.assertEqual(
            [r for sid, r in composed if sid == T13_DISPLAY_SLOT_SPRITE_ID], []
        )

    def test_picked_up_item_is_no_longer_drawn(self):
        """Pickup clears the slot y byte, so the item disappears from OAM."""
        composed = _compose(_slot_vars(3, x_lo=0x40, x_hi=0x00, y=0x00))
        self.assertFalse(
            [r for sid, r in composed if sid == T13_DISPLAY_SLOT_SPRITE_ID]
        )

    def test_display_slot_scrolls_with_the_camera(self):
        vars_ = _slot_vars(3, x_lo=0x40, x_hi=0x00, y=0x50)
        vars_["scroll.left_x"] = 0x10
        composed = _compose(vars_)
        slot_recs = [r for sid, r in composed if sid == T13_DISPLAY_SLOT_SPRITE_ID]
        self.assertEqual([r[3] for r in slot_recs], [0x30, 0x30, 0x38, 0x38])

    def test_off_screen_display_slot_is_clipped(self):
        """$D7DD emits only when the screen x high byte is 0 or wrapped $FF."""
        vars_ = _slot_vars(3, x_lo=0x40, x_hi=0x05, y=0x50)
        composed = _compose(vars_)
        self.assertEqual(
            [r for sid, r in composed if sid == T13_DISPLAY_SLOT_SPRITE_ID], []
        )

    def test_wrapped_display_slot_emits_the_two_right_column_sprites(self):
        vars_ = _slot_vars(3, x_lo=0xFC, x_hi=0xFF, y=0x50)
        composed = _compose(vars_)
        slot_recs = [r for sid, r in composed if sid == T13_DISPLAY_SLOT_SPRITE_ID]
        self.assertEqual(
            slot_recs,
            [
                [0x50, 0xE4, 0x00, 0x04],
                [0x58, 0xE6, 0x00, 0x04],
            ],
        )

    def test_slot_order_is_ascending_on_even_and_descending_on_odd_frames(self):
        vars_ = _slot_vars(2, x_lo=0x40, x_hi=0x00, y=0x50)
        vars_.update(_slot_vars(5, x_lo=0x80, x_hi=0x00, y=0x50))
        vars_["frame"] = 0

        even = [r for sid, r in _compose(vars_) if sid == T13_DISPLAY_SLOT_SPRITE_ID]
        self.assertEqual([r[0] for r in even][:1], [0x50])
        self.assertEqual(
            even[0][1], 0xD7 + 4 * 2,
            "even frames scan display slots 0..9, so slot 2 draws first",
        )

        vars_["frame"] = 1
        odd = [r for sid, r in _compose(vars_) if sid == T13_DISPLAY_SLOT_SPRITE_ID]
        self.assertEqual(
            odd[0][1], 0xD7 + 4 * 5,
            "odd frames scan display slots 9..0, so slot 5 draws first",
        )

    def test_display_slot_sprites_are_appended_after_the_player(self):
        """Section 5 runs after the player, so a dropped item sorts later."""
        scene = _make_scene()
        renderer = _RendererStub(scene)
        renderer.sprite_sources = [
            {"id": "sprite.player", "kind": "metasprite", "scene_ref": SCENE_ID},
        ]

        def build(oam_vars, *, events=None, current_tick=None):
            return {"sources": {"sprite.player": [[0x40, 0x00, 0x00, 0x40]]}}

        renderer.build_semantic_oam = build
        vars_ = _slot_vars(3, x_lo=0x40, x_hi=0x00, y=0x50)

        composed = compose_playfield_oam(renderer, _PresStub(), scene, vars__or_default(vars_))

        ids = [sid for sid, _ in composed]
        self.assertEqual(ids[0], "sprite.player")
        self.assertEqual(
            ids[1:], [T13_DISPLAY_SLOT_SPRITE_ID] * 4,
            "the display-slot quad must follow the player records",
        )

    def test_attributes_palette_and_pattern_table_match_world_objects(self):
        from game_ir.presentation.oam_composer_v15 import display_slot_sprite_source

        scene = _make_scene()
        source = display_slot_sprite_source(scene)
        self.assertEqual(source["pattern_table"], 0)
        self.assertEqual(source["palette_ref"], SPRITE_PALETTE_REF)
        self.assertEqual(source["scene_ref"], SCENE_ID)


class D7ddQuadReuseTests(unittest.TestCase):
    def test_quad_geometry_matches_the_shared_d7dd_helper(self):
        """The composer reuses Renderer._d7dd_quad instead of re-deriving it."""
        expected = Renderer._d7dd_quad(0x40, 0x00, 0x50, 0xE3, 0x00)
        composed = _compose(_slot_vars(3, x_lo=0x40, x_hi=0x00, y=0x50))
        got = [r for sid, r in composed if sid == T13_DISPLAY_SLOT_SPRITE_ID]
        self.assertEqual(got, expected)

    def test_cursor_guard_suppresses_the_quad_at_the_end_of_oam(self):
        """A full OAM (cursor >= $EF) draws no further $D7DD quads."""
        scene = _make_scene()
        renderer = _RendererStub(scene)
        renderer.sprite_sources = [
            {"id": "sprite.player", "kind": "metasprite", "scene_ref": SCENE_ID},
        ]

        # 42 player records advance the cursor from $48 to $F0, past the $EF guard.
        def build(oam_vars, *, events=None, current_tick=None):
            return {"sources": {"sprite.player": [[0x40, 0x00, 0x00, 0x40]] * 42}}

        renderer.build_semantic_oam = build
        vars_ = _slot_vars(3, x_lo=0x40, x_hi=0x00, y=0x50)

        composed = compose_playfield_oam(renderer, _PresStub(), scene, vars__or_default(vars_))

        self.assertEqual(
            [r for sid, r in composed if sid == T13_DISPLAY_SLOT_SPRITE_ID], [],
            "the $D7DD guard must suppress the quad once the cursor reaches $EF",
        )


if __name__ == "__main__":
    unittest.main()
