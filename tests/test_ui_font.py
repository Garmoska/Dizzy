"""Tests for the readable in-game message font resolution (DIZ-2).

The game previously drew every in-game message with ``pygame.font.Font(None,
size)``, i.e. the platform default face, which is unreadable at the 8-12 px
sizes used on the 256x224 logical canvas.  These tests pin down the replacement
behaviour without requiring pygame or a display: the pygame module is stubbed
and the font files are real temporary files.
"""
from __future__ import annotations

import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from game_ir.presentation import ui_font  # noqa: E402
from game_ir.presentation.ui_font import (  # noqa: E402
    MESSAGE_FONT_FAMILIES,
    message_font_path,
)


class _FakeFontModule:
    """Minimal stand-in for ``pygame.font`` with a scripted font index."""

    def __init__(self, index, *, raise_on=(), initialized=True):
        self.index = dict(index)
        self.raise_on = set(raise_on)
        self.initialized = initialized
        self.match_calls = []
        self.init_calls = 0

    def init(self):
        self.init_calls += 1
        self.initialized = True

    def get_init(self):
        return self.initialized

    def match_font(self, family, *args, **kwargs):
        self.match_calls.append(family)
        if family in self.raise_on:
            raise RuntimeError("font index unavailable")
        return self.index.get(family)


class _FakeFont:
    def __init__(self, path, size):
        self.path = path
        self.size = size

    def render(self, text, antialias, color):
        return _FakeSurface(text)

    def get_height(self):
        return self.size

    def get_linesize(self):
        return self.size + 2

    def size(self, text):
        return (len(text) * self.size // 2, self.size)


class _FakeSurface:
    def __init__(self, text):
        self.text = text

    def get_width(self):
        return len(self.text)

    def get_height(self):
        return 8

    def get_rect(self):
        raise NotImplementedError


class MessageFontPathTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmpdir = Path(self._tmp.name)
        self._windir = os.environ.pop("WINDIR", None)
        self.addCleanup(self._restore_windir)

    def _restore_windir(self):
        if self._windir is None:
            os.environ.pop("WINDIR", None)
        else:
            os.environ["WINDIR"] = self._windir

    def _touch(self, name):
        path = self.tmpdir / name
        path.write_bytes(b"\x00")
        return str(path)

    def _pg(self, index, **kwargs):
        font = _FakeFontModule(index, **kwargs)
        return types.SimpleNamespace(font=font), font

    def test_returns_none_when_no_candidate_is_installed(self):
        pg, _ = self._pg({})
        self.assertIsNone(message_font_path(pg))

    def test_returns_path_of_the_first_installed_preferred_family(self):
        arial = self._touch("arial.ttf")
        segoe = self._touch("segoeui.ttf")
        # 'segoeui' is preferred over 'arial' in MESSAGE_FONT_FAMILIES.
        self.assertLess(
            MESSAGE_FONT_FAMILIES.index("segoeui"),
            MESSAGE_FONT_FAMILIES.index("arial"),
        )
        pg, _ = self._pg({"segoeui": segoe, "arial": arial})
        self.assertEqual(message_font_path(pg), segoe)

    def test_skips_matches_that_are_not_real_files(self):
        missing = str(self.tmpdir / "not-installed.ttf")
        arial = self._touch("arial.ttf")
        pg, _ = self._pg({"segoeui": missing, "arial": arial})
        self.assertEqual(message_font_path(pg), arial)

    def test_skips_family_that_raises_from_the_font_index(self):
        arial = self._touch("arial.ttf")
        pg, _ = self._pg({"arial": arial}, raise_on={"carlito"})
        self.assertEqual(message_font_path(pg), arial)

    def test_windows_font_directory_fallback_when_index_is_empty(self):
        fonts_dir = self.tmpdir / "Fonts"
        fonts_dir.mkdir()
        segoe = fonts_dir / "segoeui.ttf"
        segoe.write_bytes(b"\x00")
        os.environ["WINDIR"] = str(self.tmpdir)
        pg, _ = self._pg({})
        self.assertEqual(message_font_path(pg), str(segoe))

    def test_returns_none_when_windows_font_directory_has_no_known_file(self):
        (self.tmpdir / "Fonts").mkdir()
        os.environ["WINDIR"] = str(self.tmpdir)
        pg, _ = self._pg({})
        self.assertIsNone(message_font_path(pg))

    def test_no_windows_fallback_without_windir(self):
        fonts_dir = self.tmpdir / "Fonts"
        fonts_dir.mkdir()
        (fonts_dir / "segoeui.ttf").write_bytes(b"\x00")
        pg, _ = self._pg({})
        self.assertIsNone(message_font_path(pg))

    def test_preference_list_contains_only_standard_sans_serif_families(self):
        self.assertTrue(MESSAGE_FONT_FAMILIES)
        self.assertEqual(len(set(MESSAGE_FONT_FAMILIES)), len(MESSAGE_FONT_FAMILIES))
        for family in MESSAGE_FONT_FAMILIES:
            self.assertEqual(family, family.lower().strip())


class _GameApplicationFontHarness:
    """Build just enough of GameApplication to exercise ``_font``."""

    def __init__(self, pg):
        from game_ir.presentation.game_app import GameApplication

        self.app = object.__new__(GameApplication)
        self.app._pg = pg
        self.app._fonts = {}

    def _font(self, size):
        from game_ir.presentation.game_app import GameApplication

        return GameApplication._font(self.app, size)

    def _draw_text(self, surface, text, size, color, x, y, **kwargs):
        from game_ir.presentation.game_app import GameApplication

        return GameApplication._draw_text(self.app, surface, text, size, color, x, y, **kwargs)


class _FakePygame:
    SRCALPHA = 0

    def __init__(self, path, font_factory=None):
        factory = font_factory or (lambda p, size: _FakeFont(p, size))
        self.constructed = []

        def _font(path_or_none, size):
            self.constructed.append((path_or_none, size))
            return factory(path_or_none, size)

        self.font = types.SimpleNamespace(
            get_init=lambda: True,
            init=lambda: None,
            Font=_font,
        )
        self._path = path
        self._orig = ui_font.message_font_path

    def install(self, testcase):
        import game_ir.presentation.game_app as game_app

        orig = game_app.message_font_path
        game_app.message_font_path = lambda pg: self._path
        testcase.addCleanup(setattr, game_app, "message_font_path", orig)


class _FalsyFont:
    """A font face whose truthiness is False, like an unset pygame Font.

    ``pygame.font.Font.__bool__`` reports whether a face is set, so a cached
    face can legitimately be falsy.  A cache that tests ``value is None``
    instead of key membership will rebuild the face on every lookup.
    """

    def __init__(self, path, size):
        self.path = path
        self.size = size

    def __bool__(self):
        return False

    def render(self, text, antialias, color):
        return _FakeSurface(text)

    def get_height(self):
        return self.size

    def get_linesize(self):
        return self.size + 2

    def size(self, text):
        return (len(text) * self.size // 2, self.size)


class GameApplicationFontTests(unittest.TestCase):
    def _pg(self, path, font_factory=None):
        fake = _FakePygame(path, font_factory=font_factory)
        fake.install(self)
        return fake

    def test_font_uses_resolved_family_path(self):
        pg = self._pg("/usr/share/fonts/truetype/arial.ttf")
        harness = _GameApplicationFontHarness(pg)
        font = harness._font(8)
        self.assertEqual(font.path, "/usr/share/fonts/truetype/arial.ttf")
        self.assertEqual(font.size, 8)

    def test_font_is_never_pygame_default_when_a_family_resolves(self):
        pg = self._pg("/usr/share/fonts/truetype/arial.ttf")
        harness = _GameApplicationFontHarness(pg)
        for size in (8, 10, 12, 14, 15, 24, 46):
            self.assertIsNotNone(harness._font(size).path, f"size {size} used the default face")

    def test_font_is_cached_per_size_and_family(self):
        pg = self._pg("/usr/share/fonts/truetype/arial.ttf")
        harness = _GameApplicationFontHarness(pg)
        first = harness._font(8)
        self.assertIs(harness._font(8), first)
        self.assertNotEqual(harness._font(12).size, first.size)
        self.assertEqual(len(harness.app._fonts), 2)

    def test_cache_key_includes_font_identity(self):
        pg = self._pg("/usr/share/fonts/truetype/arial.ttf")
        harness = _GameApplicationFontHarness(pg)
        harness._font(8)
        key = next(iter(harness.app._fonts))
        self.assertEqual(key, (8, "/usr/share/fonts/truetype/arial.ttf"))
        self.assertEqual(len(key), 2)

    def test_changed_font_identity_does_not_return_a_stale_cached_face(self):
        import game_ir.presentation.game_app as game_app

        pg = self._pg("/usr/share/fonts/truetype/arial.ttf")
        game_app.message_font_path = lambda _pg: "/usr/share/fonts/truetype/arial.ttf"
        harness = _GameApplicationFontHarness(pg)
        first = harness._font(8)
        game_app.message_font_path = lambda _pg: "/usr/share/fonts/truetype/segoeui.ttf"
        second = harness._font(8)
        self.assertEqual(first.path, "/usr/share/fonts/truetype/arial.ttf")
        self.assertEqual(second.path, "/usr/share/fonts/truetype/segoeui.ttf")
        self.assertIsNot(first, second)

    def test_default_face_remains_a_last_resort_fallback(self):
        pg = self._pg(None)
        harness = _GameApplicationFontHarness(pg)
        font = harness._font(8)
        self.assertIsNone(font.path)
        self.assertEqual(font.size, 8)
        self.assertIs(harness._font(8), font)
        self.assertIn((8, None), harness.app._fonts)

    def test_cached_falsy_face_is_reused_and_not_reconstructed(self):
        # Regression for the DIZ-2 cache guard: a pygame Font can be falsy, so
        # the cache hit must be decided by key membership, not by the face.
        pg = self._pg(None, font_factory=lambda p, size: _FalsyFont(p, size))
        harness = _GameApplicationFontHarness(pg)

        first = harness._font(8)
        second = harness._font(8)

        self.assertFalse(bool(first), "the stub face must be falsy to exercise the guard")
        self.assertIs(second, first)
        self.assertEqual(
            pg.constructed, [(None, 8)],
            "the default face was reconstructed on a cache hit",
        )

    def test_cached_falsy_face_is_constructed_once_per_size(self):
        pg = self._pg(None, font_factory=lambda p, size: _FalsyFont(p, size))
        harness = _GameApplicationFontHarness(pg)

        for size in (8, 9, 10, 11, 12, 13, 14, 15, 22, 24, 46):
            for _ in range(3):
                harness._font(size)

        self.assertEqual(
            [size for _, size in pg.constructed],
            [8, 9, 10, 11, 12, 13, 14, 15, 22, 24, 46],
            "each message size must build at most one default face",
        )

    def test_missing_font_never_raises_for_any_message_size(self):
        pg = self._pg(None)
        harness = _GameApplicationFontHarness(pg)
        for size in (8, 9, 10, 11, 12, 13, 14, 15, 22, 24, 46):
            self.assertEqual(harness._font(size).size, size)

    def test_font_initialises_pygame_font_module_when_needed(self):
        fake = _FakePygame(None)
        fake.install(self)
        fake.font.get_init = lambda: False
        calls = []
        fake.font.init = lambda: calls.append(1)
        harness = _GameApplicationFontHarness(fake)
        harness._font(8)
        self.assertEqual(len(calls), 1)

    def test_draw_text_renders_messages_with_the_message_font(self):
        pg = self._pg("/usr/share/fonts/truetype/arial.ttf")
        harness = _GameApplicationFontHarness(pg)
        blits = []

        class Surface:
            def blit(self, image, pos):
                blits.append((image.text, pos))

        harness._draw_text(Surface(), "PAUSED", 13, (255, 255, 255), 128, 60, center=True)
        self.assertEqual([text for text, _ in blits], ["PAUSED", "PAUSED"])
        used = {font.path for font in harness.app._fonts.values()}
        self.assertEqual(used, {"/usr/share/fonts/truetype/arial.ttf"})


if __name__ == "__main__":
    unittest.main()
