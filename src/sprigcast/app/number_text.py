"""Number boxes that read what they show, in every language (Petal 12-31).

Qt writes and reads a box in the app's language: 2.5 is "2,5" in Spanish and French, where "." groups thousands or
means nothing. A box that wrote "2.5" itself was read back as 25 there. These write the language's own mark and take
either one typed, so a number saved is always the number shown.
"""

from __future__ import annotations

import re

from PySide6.QtGui import QValidator
from PySide6.QtWidgets import QDoubleSpinBox, QSpinBox

GROUPS = ".,'\u2019 \u00a0\u202f"  # what people and languages put between thousands
_WHOLE = re.compile(rf"\d{{1,3}}([{GROUPS}]\d{{3}})+")
_ON_THE_WAY = re.compile(rf"\d{{1,3}}([{GROUPS}]\d{{0,3}})*")


class DecimalBox(QDoubleSpinBox):
    """A decimal: a class made from it gives `plain(value)`, the number's text with a point."""

    def plain(self, value: float) -> str:
        return f"{value:.{self.decimals()}f}"

    def textFromValue(self, value: float) -> str:  # noqa: N802
        return self.plain(value).replace(".", self.locale().decimalPoint())

    def _bare(self, text: str) -> str:
        return text.removeprefix(self.prefix()).removesuffix(self.suffix()).strip().replace(",", ".")

    def valueFromText(self, text: str) -> float:  # noqa: N802
        try:
            return float(self._bare(text))
        except ValueError:
            return self.value()

    def validate(self, text: str, at: int):
        bare = self._bare(text)
        if not re.fullmatch(rf"[-+]?\d*(\.\d{{0,{self.decimals()}}})?" if self.decimals() else r"[-+]?\d*", bare):
            return QValidator.State.Invalid, text, at
        try:
            value = float(bare)
        except ValueError:  # "", "-", "."
            return QValidator.State.Intermediate, text, at
        return _in_range(value, self.minimum(), self.maximum()), text, at


class CountBox(QSpinBox):
    """A whole number: "2000", "2,000", "2.000" and "2 000" typed are all two thousand."""

    def _bare(self, text: str) -> str:
        bare = text.removeprefix(self.prefix()).removesuffix(self.suffix()).strip()
        own = self.locale().groupSeparator()
        return bare.replace(own, "") if self.isGroupSeparatorShown() and own else bare

    def _digits(self, text: str) -> str:
        """Its digits alone when it reads as a whole number, else ""."""
        bare = self._bare(text)
        sign, bare = (bare[0], bare[1:]) if bare[:1] in ("-", "+") else ("", bare)
        if re.fullmatch(r"\d+", bare):
            return sign + bare
        return sign + re.sub(r"\D", "", bare) if _WHOLE.fullmatch(bare) else ""

    def valueFromText(self, text: str) -> int:  # noqa: N802
        digits = self._digits(text)
        return int(digits) if digits else self.value()

    def validate(self, text: str, at: int):
        digits = self._digits(text)
        if digits:
            return _in_range(int(digits), self.minimum(), self.maximum()), text, at
        bare = self._bare(text).lstrip("+") if self.minimum() >= 0 else self._bare(text).lstrip("+-")
        good = not bare or _ON_THE_WAY.fullmatch(bare)
        return (QValidator.State.Intermediate if good else QValidator.State.Invalid), text, at


def _in_range(value: float, least: float, most: float):
    if least <= value <= most:
        return QValidator.State.Acceptable
    # more digits can still bring it in: 1 on the way to 15 (least 10), -1 to -15
    if (0 <= value < least) or (most < value <= 0):
        return QValidator.State.Intermediate
    return QValidator.State.Invalid
