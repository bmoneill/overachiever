"""Tests for :mod:`src.helpers.names`."""

import pytest

from src.helpers.names import normalize_name


class TestNormalizeName:
    """Tests for :func:`normalize_name`."""

    def test_lowercases(self) -> None:
        """Should lowercase the string."""
        assert normalize_name("AbCdE") == "abcde"

    def test_strips_non_alnum(self) -> None:
        """Should strip everything that is not a-z or 0-9."""
        assert normalize_name("Hello, World!") == "helloworld"

    def test_preserves_digits(self) -> None:
        """Digits should be preserved."""
        assert normalize_name("Ach123") == "ach123"

    def test_empty_string(self) -> None:
        """An empty string should return an empty string."""
        assert normalize_name("") == ""

    def test_all_special_characters(self) -> None:
        """A string with only special characters should return empty."""
        assert normalize_name("!@#$%^&*()") == ""

    def test_spaces_removed(self) -> None:
        """Spaces should be stripped."""
        assert normalize_name("First Blood") == "firstblood"

    def test_hyphens_and_underscores_removed(self) -> None:
        """Hyphens and underscores should be stripped."""
        assert normalize_name("well-done_mate") == "welldonemate"

    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("Über Cool™", "ubercool"),
            ("Pokémon®", "pokemon"),
            ("Alan Wake Ⅱ", "alanwakeii"),
            ("原神", "原神"),
        ],
    )
    def test_unicode(self, name: str, expected: str) -> None:
        """Symbols and accents are ignored, but letters of any script count."""
        assert normalize_name(name) == expected

    def test_no_name(self) -> None:
        """A missing name is like an empty one."""
        assert normalize_name(None) == ""
