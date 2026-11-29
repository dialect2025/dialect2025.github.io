#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Query MCPDict dialects by pronunciation conditions and draw maps.

The script only reads the MCPDict (漢字音典) cache shipped in
``data/mcpdict``.  It never downloads or opens any other dialect dataset.

This is the SAQUA release build.  It always draws the bundled standard China
map, which includes Taiwan, the South China Sea islands and the ten-dash line,
and the map cannot be replaced or detached from the command line.

Three conditions are supported:

``001``
    Compare three or four groups of characters (``A``, ``B``, ``C`` and
    optionally ``D``).  Each group is a single character or a class of
    characters.  A group is represented by the set of its readings in a
    dialect.  Dialects are classified by their exact equality partition:
    three groups have five cases (``ABC``, ``AB|C``, ``AC|B``, ``BC|A``,
    ``A|B|C``) and four groups have fifteen.  Each partition gets its own
    colour (overridable with ``--color-map``) and is drawn on a map.

``002``
    For a class of characters, compute the proportion of characters (or
    readings) that have a given feature, list the matching dialects and draw
    the proportion on a map.  A feature may name a reference character, for
    example ``S=三`` (same initial as 三 in each dialect), instead of a
    concrete IPA/tone value.

``003``
    Evaluate a boolean expression over character readings.  Comparisons use
    ``=`` and ``≠``, are combined with ``&``, ``|`` and parentheses, and must
    be annotated with ``S:`` (initial), ``Y:`` (final) or ``D:`` (tone)::

        S:[三=山 & 三≠闪]
        S:三=山 & Y:三≠闪
        S:三=山≠闪
        S:三<>山 & S:三{}闪
        S:三=T & S:三 Cm 山

Examples
--------
::

    python scripts/dialect_condition_map.py 001 南 男 兰 蓝
    python scripts/dialect_condition_map.py 001 三 山 闪 --fields initial
    python scripts/dialect_condition_map.py 001 "端,透" 定 泥 --output out/001
    python scripts/dialect_condition_map.py 002 "端,透,定,泥" "tone_category=陰平"
    python scripts/dialect_condition_map.py 002 "三,山,闪,四" "S=三"
    python scripts/dialect_condition_map.py 003 "S:[三=山 & 三≠闪]"

Use ``--help`` for the full option list.
"""

__author__ = "SinComp contributors"


import argparse
import collections
import os
import re
import sys

import numpy
import pandas

from saqua_mcpdict import MCPDictReadings

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_BOUNDARY = os.path.join(HERE, "data", "china_provinces.geojson")
DASH_LINE_ADCODE = "100000_JD"
SOUTH_CHINA_SEA_EXTENT = (105.0, 123.0, 2.0, 24.0)
MAP_SOURCE_NOTE = "底图：DataV.GeoAtlas"

TYPE_ORDER = [
    "all_equal",
    "A=B≠C",
    "A=C≠B",
    "A≠B=C",
    "A=B=C≠D",
    "A=B=D≠C",
    "A=C=D≠B",
    "B=C=D≠A",
    "A=B≠C=D",
    "A=C≠B=D",
    "A=D≠B=C",
    "AB|C|D",
    "AC|B|D",
    "AD|B|C",
    "BC|A|D",
    "BD|A|C",
    "CD|A|B",
    "all_different",
    "missing",
]

TYPE_LABELS = {
    "all_equal": "全等",
    "A=B≠C": "A=B≠C",
    "A=C≠B": "A=C≠B",
    "A≠B=C": "B=C≠A",
    "A=B=C≠D": "A=B=C≠D",
    "A=B=D≠C": "A=B=D≠C",
    "A=C=D≠B": "A=C=D≠B",
    "B=C=D≠A": "B=C=D≠A",
    "A=B≠C=D": "A=B≠C=D",
    "A=C≠B=D": "A=C≠B=D",
    "A=D≠B=C": "A=D≠B=C",
    "AB|C|D": "A=B；C；D",
    "AC|B|D": "A=C；B；D",
    "AD|B|C": "A=D；B；C",
    "BC|A|D": "B=C；A；D",
    "BD|A|C": "B=D；A；C",
    "CD|A|B": "C=D；A；B",
    "all_different": "全不等",
    "missing": "缺数据",
}

TYPE_COLORS = {
    "all_equal": "#1f77b4",
    "A=B≠C": "#d62728",
    "A=C≠B": "#ff7f0e",
    "A≠B=C": "#2ca02c",
    "A=B=C≠D": "#9467bd",
    "A=B=D≠C": "#8c564b",
    "A=C=D≠B": "#e377c2",
    "B=C=D≠A": "#17becf",
    "A=B≠C=D": "#bcbd22",
    "A=C≠B=D": "#7f7f7f",
    "A=D≠B=C": "#aec7e8",
    "AB|C|D": "#ffbb78",
    "AC|B|D": "#98df8a",
    "AD|B|C": "#ff9896",
    "BC|A|D": "#c5b0d5",
    "BD|A|C": "#c49c94",
    "CD|A|B": "#f7b6d2",
    "all_different": "#6c6c6c",
    "missing": "#d9d9d9",
}

# Exact equality partitions, in the order used for legends and colours.
PARTITION_ORDER = [
    "ABC",
    "AB|C",
    "AC|B",
    "BC|A",
    "A|B|C",
    "ABCD",
    "ABC|D",
    "ABD|C",
    "ACD|B",
    "BCD|A",
    "AB|CD",
    "AC|BD",
    "AD|BC",
    "AB|C|D",
    "AC|B|D",
    "AD|B|C",
    "BC|A|D",
    "BD|A|C",
    "CD|A|B",
    "A|B|C|D",
]

PARTITION_COLORS = {
    "ABC": "#1f77b4",
    "AB|C": "#d62728",
    "AC|B": "#ff7f0e",
    "BC|A": "#2ca02c",
    "A|B|C": "#6c6c6c",
    "ABCD": "#1f77b4",
    "ABC|D": "#9467bd",
    "ABD|C": "#8c564b",
    "ACD|B": "#e377c2",
    "BCD|A": "#17becf",
    "AB|CD": "#bcbd22",
    "AC|BD": "#7f7f7f",
    "AD|BC": "#aec7e8",
    "AB|C|D": "#ffbb78",
    "AC|B|D": "#98df8a",
    "AD|B|C": "#ff9896",
    "BC|A|D": "#c5b0d5",
    "BD|A|C": "#c49c94",
    "CD|A|B": "#f7b6d2",
    "A|B|C|D": "#6c6c6c",
}


def configure_console():
    """Avoid crashes when the Windows console codepage cannot show IPA."""

    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass


def parse_group(text):
    """Parse a character group.

    Parameters
    ----------
    text : str
        Characters separated by comma, Chinese comma, enumeration comma or
        whitespace.  A leading ``@`` reads the characters from a UTF-8 file.

    Returns
    -------
    characters : list of str
        Characters in input order, without duplicates.
    """

    if text.startswith("@"):
        path = text[1:]
        with open(path, encoding="utf-8") as file:
            content = file.read()
        content = "\n".join(line.split("#", 1)[0] for line in content.splitlines())
        tokens = re.split(r"[,，、\s]+", content.strip())
    else:
        tokens = re.split(r"[,，、\s]+", text.strip())

    characters = []
    for token in tokens:
        for character in token:
            if character and character not in characters:
                characters.append(character)

    if not characters:
        raise ValueError(f"empty character group: {text!r}")

    return characters


Feature = collections.namedtuple("Feature", "fields values regex negate target")


FIELD_ALIASES = {
    "s": "initial",
    "y": "final",
    "d": "tone",
    "声母": "initial",
    "韵母": "final",
    "声调": "tone",
}


def parse_feature_fields(raw):
    """Parse one or more S/Y/D field names into canonical field names."""

    fields = []
    for token in re.split(r"[+,，、/\s]+", raw.strip()):
        if not token:
            continue
        key = token.lower()
        if key in FIELD_ALIASES:
            candidates = [FIELD_ALIASES[key]]
        elif len(token) > 1 and all(letter in "SYD" for letter in token.upper()):
            candidates = [FIELD_ALIASES[letter.lower()] for letter in token.upper()]
        else:
            candidates = [token]

        for field in candidates:
            if field not in {"initial", "final", "tone", "tone_category"}:
                raise ValueError(
                    f"unknown feature field {token!r}; choose from initial, final, "
                    "tone, tone_category, or use S/Y/D"
                )
            if field not in fields:
                fields.append(field)

    if not fields:
        raise ValueError("empty feature field")
    return tuple(fields)


def parse_feature(text):
    """Parse a feature expression.

    Supported forms include ``tone_category=陰平``, ``final~=^i``,
    ``initial!=p`` and character-reference forms such as ``S=三``,
    ``声母=三``, ``initial=三`` or ``S,Y=三``.  Multiple S/Y/D fields
    require a character target and are combined with logical AND.
    """

    match = re.match(
        r"^\s*([A-Za-z_\u4e00-\u9fff+,，、/\s]+?)\s*(~=|!=|=)\s*(.+?)\s*$",
        text,
    )
    if match is None:
        raise ValueError(
            f"invalid feature {text!r}; expected FIELD=VALUE, FIELD~=REGEX "
            "or FIELD!=VALUE"
        )

    raw_fields, operator, value = match.groups()
    fields = parse_feature_fields(raw_fields)

    if len(fields) > 1:
        if operator != "=":
            raise ValueError("multiple fields only support =CHARACTER")
        if "tone_category" in fields:
            raise ValueError("tone_category cannot be combined with other fields")

    target = None
    if operator == "=" and all(field in {"initial", "final", "tone"} for field in fields):
        candidate = value.strip()
        if len(candidate) == 1 and re.match(
            r"^[\u3400-\u9fff\U00020000-\U0002ffff]$", candidate
        ):
            target = candidate
            values = set()
        else:
            if len(fields) > 1:
                raise ValueError("multiple fields need a single character target")
            values = {item.strip() for item in value.split(",") if item.strip()}
    elif operator == "~=":
        values = value
    else:
        values = {item.strip() for item in value.split(",") if item.strip()}

    if not values and target is None:
        raise ValueError(f"empty feature value in {text!r}")

    if operator == "~=":
        return Feature(fields, values, True, False, target)

    return Feature(fields, values, False, operator == "!=", target)


def format_feature(feature):
    """Return a compact human-readable feature description."""

    letters = "+".join(FEATURE_LETTERS.get(field, field) for field in feature.fields)
    labels = "、".join(
        FEATURE_LABELS.get(FEATURE_LETTERS.get(field, ""), field)
        for field in feature.fields
    )
    if feature.target is not None:
        return f"{letters}={feature.target}（与{feature.target}同{labels}）"
    operator = "~=" if feature.regex else ("!=" if feature.negate else "=")
    shown = (
        feature.values
        if isinstance(feature.values, str)
        else ",".join(sorted(feature.values))
    )
    field = feature.fields[0]
    return f"{field}{operator}{shown}"


FEATURE_NAMES = {
    "S": "initial",
    "Y": "final",
    "D": "tone",
}

FEATURE_LABELS = {
    "S": "声母",
    "Y": "韵母",
    "D": "声调",
}

FEATURE_LETTERS = {value: key for key, value in FEATURE_NAMES.items()}

STATUS_LABELS = {
    "match": "满足",
    "no_match": "不满足",
    "missing": "缺数据",
}

STATUS_ORDER = ["match", "no_match", "missing"]

STATUS_COLORS = {
    "match": "#2ca02c",
    "no_match": "#b0b0b0",
    "missing": "#e2e2e2",
}

QUANT_LABELS = {
    "set": "",
    "all": "<>",
    "any": "{}",
    "partial": "~",
}

# Initial classes used on the right-hand side of ``S:字=CODE``.
INITIAL_CLASS_LABELS = {
    "P": "双唇音",
    "T": "舌尖音",
    "TS": "塞擦音",
    "K": "舌根音",
    "N": "鼻音",
    "R": "流音",
    "TSR": "卷舌音",
    "TSY": "舌叶音",
    "Ch": "送气音",
    "Cvd": "浊音",
    "Cvs": "清不送气音",
}

INITIAL_CLASS_ALIASES = {code.lower(): code for code in INITIAL_CLASS_LABELS}
INITIAL_CLASS_ALIASES["cm"] = "Cm"

INITIAL_BILABIAL = set("pbmɓɸβʘɱ")
INITIAL_LABIODENTAL = set("fvʋ")
INITIAL_ALVEOLAR = set("tdnlrszɾɹɬɮθð")
INITIAL_RETROFLEX = set("ʈɖɳʂʐɻɭ")
INITIAL_PALATAL = set("cɟɲçʝjɕʑ")
INITIAL_VELAR = set("kgŋxɣɰ")
INITIAL_GLOTTAL = set("ʔhɦ")
INITIAL_NASAL = set("mnŋɲɳɴȵɱ")
INITIAL_LIQUID = set("lrɾɹɻɭʎɺ")
INITIAL_VOICED = set("bdgɖɟɡɢɓɗʄʘ")
INITIAL_VOICELESS = set("ptkcqʔ")
INITIAL_AFFRICATE_PREFIXES = ("ts", "tʂ", "tɕ", "tʃ", "ʈʂ", "pf", "bv")
INITIAL_RETROFLEX_PREFIXES = ("tʂ", "dʐ", "ʈʂ")
INITIAL_LAMINAL_PREFIXES = ("tʃ", "dʒ")


def starts_with_any(value, prefixes):
    """Return whether ``value`` starts with one of ``prefixes``."""

    return any(value.startswith(prefix) for prefix in prefixes)


def initial_class(initial, code):
    """Return whether an IPA initial belongs to a named initial class."""

    value = str(initial)
    if not value or value in {"∅", "?", "nan"}:
        return False

    first = value[0]
    if code == "P":
        return first in INITIAL_BILABIAL
    if code == "T":
        return first in INITIAL_ALVEOLAR or starts_with_any(
            value, INITIAL_RETROFLEX_PREFIXES
        )
    if code == "TS":
        return starts_with_any(value, INITIAL_AFFRICATE_PREFIXES)
    if code == "K":
        return first in INITIAL_VELAR
    if code == "N":
        return first in INITIAL_NASAL
    if code == "R":
        return first in INITIAL_LIQUID
    if code == "TSR":
        return first in INITIAL_RETROFLEX or starts_with_any(
            value, INITIAL_RETROFLEX_PREFIXES
        )
    if code == "TSY":
        return starts_with_any(value, INITIAL_LAMINAL_PREFIXES)
    if code == "Ch":
        return "ʰ" in value or value.endswith("h")
    if code == "Cvd":
        return (
            first in INITIAL_VOICED
            or first in INITIAL_NASAL
            or first in INITIAL_LIQUID
            or first in {"v", "z", "ʐ", "ʑ", "ʒ", "ɣ", "ɦ", "w"}
        )
    if code == "Cvs":
        return first in INITIAL_VOICELESS and "ʰ" not in value
    return False


def initial_place(initial):
    """Return a broad place-of-articulation label for an initial."""

    value = str(initial)
    if not value or value in {"∅", "?", "nan"}:
        return None

    first = value[0]
    if first in INITIAL_RETROFLEX or starts_with_any(value, INITIAL_RETROFLEX_PREFIXES):
        return "retroflex"
    if starts_with_any(value, INITIAL_LAMINAL_PREFIXES):
        return "postalveolar"
    if starts_with_any(value, ("tɕ", "dʑ")):
        return "palatal"
    if starts_with_any(value, ("ts", "dz")):
        return "alveolar"
    if starts_with_any(value, ("pf", "bv")):
        return "labiodental"
    if first in INITIAL_BILABIAL:
        return "bilabial"
    if first in INITIAL_LABIODENTAL:
        return "labiodental"
    if first in INITIAL_ALVEOLAR:
        return "alveolar"
    if first in INITIAL_PALATAL:
        return "palatal"
    if first in INITIAL_VELAR:
        return "velar"
    if first in INITIAL_GLOTTAL:
        return "glottal"
    if first == "w":
        return "labiovelar"
    return None


class ExpressionParser:
    """Parse a boolean expression over character pronunciations.

    Grammar (informally)::

        expr    := or
        or      := and (('|' | '/') and)*
        and     := not ('&' not)*
        not     := ('no' | 'not' | '!') not | factor
        factor  := 'S:' factor | 'Y:' factor | 'D:' factor
                 | '<' expr '>' | '{' expr '}'
                 | '(' expr ')' | '[' expr ']'
                 | comparison
        compare := char (('<>' | '{}')? ('=' | '≠' | '~') rhs)*
        rhs     := char | 'P' | 'T' | 'TS' | 'K' | 'N' | 'R'
                 | 'TSR' | 'TSY' | 'Ch' | 'Cvd' | 'Cvs'
        cm      := char 'Cm' char

    A comparison must be inside an ``S:``, ``Y:`` or ``D:`` scope.  The
    feature prefix applies to the following factor, so ``S:[A=B & A≠C]``
    annotates both comparisons, while ``S:A=B & Y:A≠C`` uses a different
    feature for each one.  A chain such as ``三=山≠闪`` is expanded to
    ``(三=山) & (山≠闪)``.

    ``{}``/``<>`` before a comparison (or around it) select multi-reading
    semantics: ``{}`` means "some reading matches" and ``<>`` means "every
    reading matches" (for ``=``) or "no reading matches" (for ``≠``).
    ``~`` means partial equality: some readings match and some do not.
    """

    def __init__(self, text):
        self.text = text
        self.pos = 0

    def error(self, message):
        """Raise a parse error with a short context string."""

        start = max(0, self.pos - 12)
        end = min(len(self.text), self.pos + 12)
        context = self.text[start:end]
        raise ValueError(f"{message} at position {self.pos}: ...{context}...")

    def skip_space(self):
        """Skip whitespace."""

        while self.pos < len(self.text) and self.text[self.pos].isspace():
            self.pos += 1

    def peek(self):
        """Return the current character without consuming it."""

        self.skip_space()
        if self.pos >= len(self.text):
            return ""
        return self.text[self.pos]

    def next_non_space(self, index):
        """Return the first non-space character at or after ``index``."""

        while index < len(self.text) and self.text[index].isspace():
            index += 1
        return self.text[index] if index < len(self.text) else ""

    def match_word(self, word):
        """Consume a case-insensitive word if it is followed by a boundary."""

        self.skip_space()
        end = self.pos + len(word)
        if self.text[self.pos : end].lower() != word.lower():
            return False
        if end < len(self.text) and (self.text[end].isalnum() or self.text[end] == "_"):
            return False
        self.pos = end
        return True

    def parse(self):
        """Parse the complete expression and return its AST."""

        self.skip_space()
        if self.pos >= len(self.text):
            raise ValueError("empty expression")

        node = self.parse_or(None)
        self.skip_space()
        if self.pos != len(self.text):
            self.error("unexpected character")
        return node

    def parse_or(self, feature):
        """Parse a chain of ``|`` or ``/`` operations."""

        node = self.parse_and(feature)
        while True:
            self.skip_space()
            operator = self.peek()
            if operator not in {"|", "/"}:
                break
            self.pos += 1
            if operator == "|" and self.peek() == "|":
                self.pos += 1
            right = self.parse_and(feature)
            node = ("or", node, right)
        return node

    def parse_and(self, feature):
        """Parse a chain of ``&`` operations."""

        node = self.parse_not(feature)
        while True:
            self.skip_space()
            if self.peek() != "&":
                break
            self.pos += 1
            if self.peek() == "&":
                self.pos += 1
            right = self.parse_not(feature)
            node = ("and", node, right)
        return node

    def parse_not(self, feature):
        """Parse ``no`` / ``not`` / ``!`` negation."""

        self.skip_space()
        if self.peek() == "!":
            self.pos += 1
            return ("not", self.parse_not(feature))
        if self.match_word("not") or self.match_word("no"):
            return ("not", self.parse_not(feature))
        return self.parse_factor(feature)

    def parse_factor(self, feature):
        """Parse a feature prefix, a group, a quantifier, or a comparison."""

        character = self.peek()
        if not character:
            self.error("unexpected end of expression")

        if (
            character.upper() in FEATURE_NAMES
            and self.next_non_space(self.pos + 1) == ":"
        ):
            letter = character.upper()
            self.pos += 1
            self.skip_space()
            self.pos += 1
            return self.parse_not(FEATURE_NAMES[letter])

        if character == "<":
            self.pos += 1
            node = self.parse_or(feature)
            self.skip_space()
            if self.peek() != ">":
                self.error("expected '>'")
            self.pos += 1
            return ("quant", "all", node)

        if character == "{":
            self.pos += 1
            node = self.parse_or(feature)
            self.skip_space()
            if self.peek() != "}":
                self.error("expected '}'")
            self.pos += 1
            return ("quant", "any", node)

        if character in "([":
            closing = ")" if character == "(" else "]"
            self.pos += 1
            node = self.parse_or(feature)
            self.skip_space()
            if self.peek() != closing:
                self.error(f"expected {closing!r}")
            self.pos += 1
            return node

        return self.parse_comparison(feature)

    def parse_comparison(self, feature):
        """Parse one comparison, a chain, or a same-place ``Cm`` test."""

        if feature is None:
            self.error("a comparison must be inside S:, Y: or D:")

        left = self.parse_operand()
        self.skip_space()
        if self.match_word("Cm"):
            if feature != "initial":
                self.error("Cm compares initials; use it inside S:")
            right = self.parse_operand()
            return ("cm", feature, left, right)

        pairs = []
        while True:
            self.skip_space()
            quantifier = "set"
            if self.text.startswith("<>", self.pos):
                self.pos += 2
                quantifier = "all"
            elif self.text.startswith("{}", self.pos):
                self.pos += 2
                quantifier = "any"

            self.skip_space()
            operator = self.parse_operator()
            if operator is None:
                if quantifier != "set":
                    # ``S:三{}山`` is shorthand for ``S:三{}=山``.
                    operator = "="
                else:
                    break

            right = self.parse_rhs(feature)
            if isinstance(right, tuple) and right[0] == "class":
                comparison = ("class", feature, left, right[2])
                if operator == "~":
                    quantifier = "partial"
                elif operator == "≠":
                    comparison = ("not", comparison)
                if quantifier != "set":
                    comparison = ("quant", quantifier, comparison)
                return comparison

            comparison = ("cmp", feature, left, operator, right)
            if quantifier != "set":
                comparison = ("quant", quantifier, comparison)
            pairs.append(comparison)
            left = right

        if not pairs:
            self.error("expected =, ≠ or ~ after a character")

        node = None
        for comparison in pairs:
            node = comparison if node is None else ("and", node, comparison)
        return node

    def parse_operator(self):
        """Parse ``=``, ``≠``, ``!=`` or ``~``; return None if absent."""

        rest = self.text[self.pos :]
        if rest.startswith("!=") or rest.startswith("≠"):
            self.pos += 2 if rest.startswith("!=") else 1
            return "≠"
        if rest.startswith("~"):
            self.pos += 1
            return "~"
        if rest.startswith("="):
            self.pos += 1
            return "="
        return None

    def parse_rhs(self, feature):
        """Parse a character or a named initial class on the right side."""

        character = self.peek()
        if not character:
            self.error("expected a character or initial class")

        match = re.match(r"[A-Za-z]+", self.text[self.pos :])
        if match:
            token = match.group(0)
            code = INITIAL_CLASS_ALIASES.get(token.lower())
            if code == "Cm":
                self.error("Cm is a binary operator, e.g. S:三 Cm 山")
            if code is not None:
                if feature != "initial":
                    self.error("initial classes can only be used inside S:")
                self.pos += len(token)
                return ("class", feature, code)

            if len(token) == 1:
                self.pos += 1
                return token

            self.error(f"unknown initial class {token!r}")

        return self.parse_operand()

    def parse_operand(self):
        """Parse one character operand."""

        character = self.peek()
        if not character:
            self.error("expected a character")
        if character in "&|/()[]{}<>:=≠~" or character == "!":
            self.error(f"unexpected character {character!r}")
        self.pos += 1
        return character


def expression_characters(node):
    """Return the set of characters referenced by an expression AST."""

    kind = node[0]
    if kind == "cmp":
        return {node[2], node[4]}
    if kind == "class":
        return {node[2]}
    if kind == "cm":
        return {node[2], node[3]}
    if kind == "quant" or kind == "not":
        return expression_characters(node[-1])
    if kind == "and" or kind == "or":
        return expression_characters(node[1]) | expression_characters(node[2])
    raise ValueError(f"unknown expression node: {kind}")


def expression_features(node):
    """Return the set of feature names referenced by an expression AST."""

    kind = node[0]
    if kind in {"cmp", "class", "cm"}:
        return {node[1]}
    if kind == "quant" or kind == "not":
        return expression_features(node[-1])
    if kind == "and" or kind == "or":
        return expression_features(node[1]) | expression_features(node[2])
    raise ValueError(f"unknown expression node: {kind}")


def format_feature_values(values):
    """Format a set of feature values for a CSV cell or summary line."""

    if not values:
        return "?"
    return ",".join(sorted(str(value) for value in values))


def _apply_quantifier(left_values, right_values, operator, quantifier):
    """Apply reading multiplicity to two feature-value sets.

    ``all`` requires every left value to match the right set (subset for
    equality, no overlap for inequality); ``any`` requires at least one;
    ``partial`` requires some overlap without full equality.
    """

    intersection = left_values & right_values
    equal = left_values == right_values

    if operator == "~" or quantifier == "partial":
        return bool(intersection) and not equal
    if quantifier == "any":
        if operator == "=":
            return bool(intersection)
        return not left_values <= right_values
    if quantifier == "all":
        if operator == "=":
            return left_values <= right_values
        return not intersection
    return equal if operator == "=" else not equal


def evaluate_comparison(node, values, quantifier="set"):
    """Evaluate one comparison with three-valued logic."""

    _, feature, left, operator, right = node
    left_values = values.get(feature, {}).get(left, set())
    right_values = values.get(feature, {}).get(right, set())
    if not left_values or not right_values:
        return None, left_values, right_values

    result = _apply_quantifier(left_values, right_values, operator, quantifier)
    return result, left_values, right_values


def evaluate_class(node, values, quantifier="set"):
    """Evaluate a named initial-class predicate."""

    _, _, character, code = node
    initials = values.get("initial", {}).get(character, set())
    if not initials:
        return None

    hits = [initial_class(initial, code) for initial in initials]
    if quantifier == "all":
        return all(hits)
    if quantifier == "partial":
        return any(hits) and not all(hits)
    return any(hits)


def evaluate_cm(node, values, quantifier="set"):
    """Evaluate whether two characters have same-place initials."""

    _, _, left, right = node
    left_values = values.get("initial", {}).get(left, set())
    right_values = values.get("initial", {}).get(right, set())
    if not left_values or not right_values:
        return None

    left_places = {initial_place(value) for value in left_values}
    right_places = {initial_place(value) for value in right_values}
    left_places.discard(None)
    right_places.discard(None)
    if not left_places or not right_places:
        return None

    intersection = left_places & right_places
    equal = left_places == right_places
    if quantifier == "all":
        return equal
    if quantifier == "partial":
        return bool(intersection) and not equal
    return bool(intersection)


def evaluate_expression(node, values, quantifier="set"):
    """Evaluate an expression AST; return True, False or None."""

    kind = node[0]

    if kind == "quant":
        return evaluate_expression(node[2], values, node[1])
    if kind == "cmp":
        result, _, _ = evaluate_comparison(node, values, quantifier)
        return result
    if kind == "class":
        return evaluate_class(node, values, quantifier)
    if kind == "cm":
        return evaluate_cm(node, values, quantifier)

    if kind == "not":
        result = evaluate_expression(node[1], values, quantifier)
        if result is None:
            return None
        return not result

    left = evaluate_expression(node[1], values, quantifier)
    if kind == "and":
        if left is False:
            return False
        right = evaluate_expression(node[2], values, quantifier)
        if right is False:
            return False
        if left is None or right is None:
            return None
        return True

    if kind == "or":
        if left is True:
            return True
        right = evaluate_expression(node[2], values, quantifier)
        if right is True:
            return True
        if left is None or right is None:
            return None
        return False

    raise ValueError(f"unknown expression node: {kind}")


def comparison_details(node, values, quantifier="set"):
    """Describe every comparison in an expression for the CSV output."""

    descriptions = []

    def mark(result):
        return {True: "✓", False: "✗", None: "?"}[result]

    def walk(current, current_quantifier):
        kind = current[0]
        letter = FEATURE_LETTERS.get(current[1], current[1]) if len(current) > 1 else ""

        if kind == "quant":
            walk(current[2], current[1])
            return
        if kind == "cmp":
            _, feature, left, operator, right = current
            result, left_values, right_values = evaluate_comparison(
                current, values, current_quantifier
            )
            prefix = QUANT_LABELS.get(current_quantifier, "")
            descriptions.append(
                f"{prefix}{letter}:{left}{{{format_feature_values(left_values)}}}"
                f"{operator}{right}{{{format_feature_values(right_values)}}} "
                f"{mark(result)}"
            )
        elif kind == "class":
            _, _, character, code = current
            initials = values.get("initial", {}).get(character, set())
            result = evaluate_class(current, values, current_quantifier)
            prefix = QUANT_LABELS.get(current_quantifier, "")
            descriptions.append(
                f"{prefix}{letter}:{character}{{{format_feature_values(initials)}}}"
                f"={code}({INITIAL_CLASS_LABELS[code]}) {mark(result)}"
            )
        elif kind == "cm":
            _, _, left, right = current
            left_values = values.get("initial", {}).get(left, set())
            right_values = values.get("initial", {}).get(right, set())
            result = evaluate_cm(current, values, current_quantifier)
            prefix = QUANT_LABELS.get(current_quantifier, "")
            descriptions.append(
                f"{prefix}{letter}:{left}{{{format_feature_values(left_values)}}}"
                f"Cm{right}{{{format_feature_values(right_values)}}} {mark(result)}"
            )
        elif kind == "not":
            descriptions.append("no(...)")
            walk(current[1], current_quantifier)
        elif kind in {"and", "or"}:
            walk(current[1], current_quantifier)
            walk(current[2], current_quantifier)

    walk(node, quantifier)
    return " ; ".join(descriptions)


def build_feature_values(readings, features):
    """Build ``{feature: {character: {values}}}`` from loaded readings."""

    values = {}
    for feature in features:
        frame = readings[["char", feature]].dropna()
        values[feature] = {
            character: set(group[feature].astype(str))
            for character, group in frame.groupby("char", sort=False)
        }
    return values


def select_readings(data, field, values, regex, negate):
    """Return a boolean mask selecting readings that match a feature."""

    series = data[field].astype("string")
    if regex:
        hit = series.str.contains(values, regex=True, na=False)
    else:
        hit = series.isin(values)

    if negate:
        return ~hit & series.notna()

    return hit


def group_profile(data, characters, fields, mode):
    """Return the reading profile of a character group.

    A profile is a set of tuples.  ``mode='union'`` uses every reading of
    every character in the group; ``mode='intersection'`` keeps only readings
    shared by all characters and returns ``None`` when a character is absent.
    """

    if data.empty:
        return None

    data = data.dropna(subset=fields)
    if data.empty:
        return None

    profile = set(map(tuple, data[fields].to_numpy()))
    if not profile:
        return None

    if mode == "union":
        return profile

    sets = []
    for character in characters:
        part = data[data["char"] == character]
        if part.empty:
            return None
        reading_set = set(map(tuple, part[fields].to_numpy()))
        if not reading_set:
            return None
        sets.append(reading_set)

    if not sets:
        return None

    return set.intersection(*sets)


def partition_label(keys, profiles):
    """Return a compact partition label such as ``AB|C|D``."""

    if any(profiles[key] is None for key in keys):
        return "missing"

    parent = {key: key for key in keys}

    def find(key):
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    def union(left, right):
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            parent[right_root] = left_root

    for i, left in enumerate(keys):
        for right in keys[i + 1 :]:
            if profiles[left] is not None and profiles[left] == profiles[right]:
                union(left, right)

    blocks = collections.defaultdict(list)
    for key in keys:
        blocks[find(key)].append(key)

    ordered = sorted(
        blocks.values(), key=lambda block: (-len(block), keys.index(block[0]))
    )
    return "|".join("".join(block) for block in ordered)


def classify(keys, profiles):
    """Classify the equality pattern of three or four groups.

    Three groups have five possibilities (all equal, three ways for exactly
    two groups to be equal, and all different).  Four groups have fifteen
    partitions, following the Bell number B4.  ``type`` keeps the readable
    historical names where they exist; otherwise the exact partition label is
    used as the type.
    """

    if len(keys) not in {3, 4}:
        raise ValueError("classify expects three or four groups")

    if any(profiles[key] is None for key in keys):
        return "missing"

    partition = partition_label(keys, profiles)

    if len(keys) == 3:
        return {
            "ABC": "all_equal",
            "AB|C": "A=B≠C",
            "AC|B": "A=C≠B",
            "BC|A": "A≠B=C",
            "A|B|C": "all_different",
        }[partition]

    return {
        "ABCD": "all_equal",
        "ABC|D": "A=B=C≠D",
        "ABD|C": "A=B=D≠C",
        "ACD|B": "A=C=D≠B",
        "BCD|A": "B=C=D≠A",
        "AB|CD": "A=B≠C=D",
        "AC|BD": "A=C≠B=D",
        "AD|BC": "A=D≠B=C",
        "A|B|C|D": "all_different",
    }.get(partition, partition)


def format_profile(profile):
    """Format a reading profile for CSV and console output."""

    if profile is None:
        return ""

    readings = ["".join(reading) for reading in sorted(profile)]
    return " / ".join(readings)


def build_group_profiles(readings, groups, fields, mode):
    """Build group profiles for every dialect in one grouped pass.

    This is equivalent to calling :func:`group_profile` per dialect but avoids
    thousands of small DataFrame filters on the full 3,000-dialect table.
    """

    data = readings.dropna(subset=fields)
    by_dialect = {}
    for row in data[["did", "char", *fields]].itertuples(index=False, name=None):
        did, character, *reading = row
        by_dialect.setdefault(did, {}).setdefault(character, set()).add(tuple(reading))

    profiles = {}
    for did, character_sets in by_dialect.items():
        row = {}
        for key, characters in groups.items():
            sets = [
                character_sets[character]
                for character in characters
                if character in character_sets
            ]
            if not sets:
                row[key] = None
            elif mode == "union":
                row[key] = set.union(*sets)
            elif len(sets) != len(characters):
                row[key] = None
            else:
                row[key] = set.intersection(*sets)
        profiles[did] = row

    return profiles


def parse_color_map(text):
    """Parse ``PATTERN=COLOR`` pairs separated by commas."""

    if not text:
        return {}

    result = {}
    for item in text.split(","):
        key, separator, color = item.partition("=")
        key = key.strip()
        color = color.strip()
        if not separator or not key or not color:
            raise ValueError(f"invalid color map item {item!r}; expected PATTERN=COLOR")
        result[key] = color
    return result


def partition_color(partition, type_name, overrides):
    """Resolve the colour for one exact equality partition."""

    if partition in overrides:
        return overrides[partition]
    if type_name in overrides:
        return overrides[type_name]
    if partition in PARTITION_COLORS:
        return PARTITION_COLORS[partition]
    if type_name in TYPE_COLORS:
        return TYPE_COLORS[type_name]
    return "#bdbdbd"


def run_001(args):
    """Run condition 001 and return the result table."""

    if args.profile not in {"union", "intersection"}:
        raise ValueError("--profile must be union or intersection")

    groups = collections.OrderedDict()
    for key, text in zip("ABCD", args.groups):
        groups[key] = parse_group(text)

    fields = [field.strip() for field in args.fields.split(",") if field.strip()]
    invalid = set(fields) - {"initial", "final", "tone", "tone_category"}
    if invalid:
        raise ValueError(f"unknown fields: {sorted(invalid)}")

    color_map = parse_color_map(getattr(args, "color_map", None))
    reader = MCPDictReadings(convert=not args.no_convert)
    dids = reader.dialect_ids(args.dialect_filter, args.limit)
    all_characters = [
        character for characters in groups.values() for character in characters
    ]
    readings = reader.load(all_characters, dids)
    built = build_group_profiles(readings, groups, fields, args.profile)

    result = []
    for did in dids:
        profiles = built.get(did, {key: None for key in groups})
        pattern = classify(list(groups), profiles)
        partition = partition_label(list(groups), profiles)
        row = {
            "did": did,
            "partition": partition,
            "type": pattern,
            "type_label": TYPE_LABELS.get(pattern, pattern),
            "color": partition_color(partition, pattern, color_map),
        }
        for key, characters in groups.items():
            row[f"profile_{key}"] = format_profile(profiles[key])
            row[f"n_{key}"] = len(profiles[key]) if profiles[key] is not None else 0
        result.append(row)

    result = pandas.DataFrame(result)

    metadata = reader.metadata.loc[dids].reset_index()
    keep = [
        "did",
        "name",
        "province",
        "city",
        "county",
        "group",
        "subgroup",
        "latitude",
        "longitude",
    ]
    result = metadata[keep].merge(result, on="did", how="left")
    result["type"] = result["type"].fillna("missing")
    result["type_label"] = result["type"].map(TYPE_LABELS)
    result["color"] = result["color"].fillna(
        result.apply(
            lambda row: partition_color(row["partition"], row["type"], color_map),
            axis=1,
        )
    )

    args._reader = reader
    args._groups = groups
    args._fields = fields
    args._color_map = color_map

    return result


def run_002(args):
    """Run condition 002 and return the result table.

    Besides literal features such as ``initial=s``, the feature may name a
    reference character, for example ``S=三`` or ``S,Y=三``.  A reading
    matches when every selected feature equals the reference character's
    feature in the same dialect.  Polyphonic characters are scored with
    ``--polyphone``: ``all`` requires every reading to match, ``any`` requires
    one match, and ``half`` gives 0.5 when only some readings match.
    """

    characters = parse_group(args.characters)
    feature = parse_feature(args.feature)
    fields = list(feature.fields)
    target = feature.target

    reader = MCPDictReadings(convert=not args.no_convert)
    dids = reader.dialect_ids(args.dialect_filter, args.limit)
    load_characters = list(characters)
    if target is not None and target not in load_characters:
        load_characters.append(target)
    readings = reader.load(load_characters, dids)
    candidate = readings[readings["char"].isin(characters)].copy()

    target_map = {}
    if target is not None:
        target_rows = readings[readings["char"] == target]
        for did, group in target_rows.groupby("did", sort=False):
            values = {}
            for field in fields:
                field_values = set(group[field].dropna())
                if field_values:
                    values[field] = field_values
            if len(values) == len(fields):
                target_map[did] = values

        hit = pandas.Series(False, index=candidate.index)
        for did, allowed in target_map.items():
            mask = candidate["did"] == did
            subset = candidate.loc[mask]
            matched = pandas.Series(True, index=subset.index)
            for field in fields:
                matched &= subset[field].notna() & subset[field].isin(
                    allowed[field]
                )
            hit.loc[mask] = matched
    else:
        hit = select_readings(
            candidate, fields[0], feature.values, feature.regex, feature.negate
        )

    valid = candidate[fields].notna().all(axis=1)
    valid_candidate = candidate[valid].copy()
    valid_hit = hit.reindex(valid_candidate.index).fillna(False).astype(bool)

    if args.unit == "reading":
        total = valid_candidate.groupby("did", sort=False).size()
        count = valid_candidate[valid_hit].groupby("did", sort=False).size()
        present = candidate.groupby("did", sort=False)["char"].nunique()
    else:
        stats = (
            valid_candidate.assign(_hit=valid_hit.astype(int))
            .groupby(["did", "char"], sort=False)["_hit"]
            .agg(["sum", "count"])
        )
        if args.polyphone == "all":
            scores = (stats["sum"] == stats["count"]).astype(float)
        elif args.polyphone == "any":
            scores = (stats["sum"] > 0).astype(float)
        else:
            scores = numpy.where(
                stats["sum"] == 0,
                0.0,
                numpy.where(stats["sum"] == stats["count"], 1.0, 0.5),
            )
            scores = pandas.Series(scores, index=stats.index, dtype=float)
        present = valid_candidate.groupby("did", sort=False)["char"].nunique()
        total = present
        count = scores.groupby(level=0, sort=False).sum()

    details_by_did = {}
    detail_sets = {}
    columns = ["did", "char", "initial", "final", "tone"]
    detail_rows = valid_candidate[valid_hit][columns].dropna(
        subset=["initial", "final", "tone"]
    )
    for did, character, initial, final, tone in detail_rows.itertuples(
        index=False, name=None
    ):
        detail_sets.setdefault(did, {}).setdefault(character, set()).add(
            (initial, final, tone)
        )

    for did, character_sets in detail_sets.items():
        details = []
        for character in sorted(character_sets):
            detail = format_profile(character_sets[character])
            details.append(f"{character}={detail}" if detail else character)
        details_by_did[did] = " ".join(details)

    result = []
    for did in dids:
        n_present = int(present.get(did, 0))
        n_total = n_present if args.unit == "character" else int(total.get(did, 0))
        n_match = float(count.get(did, 0))
        allowed = target_map.get(did, {}) if target is not None else {}
        target_ok = target is None or len(allowed) == len(fields)
        if target is not None:
            target_values = "; ".join(
                f"{FEATURE_LETTERS.get(field, field)}:"
                f"{','.join(sorted(allowed.get(field, set())))}"
                for field in fields
            )
        else:
            target_values = ""
        result.append(
            {
                "did": did,
                "n_characters": len(characters),
                "n_present": n_present,
                "n_match": n_match,
                "n_total": n_total,
                "proportion": (
                    n_match / n_total if n_total and target_ok else numpy.nan
                ),
                "target": target or "",
                "target_values": target_values,
                "polyphone": args.polyphone,
                "matched": details_by_did.get(did, ""),
            }
        )

    result = pandas.DataFrame(result)
    metadata = reader.metadata.loc[dids].reset_index()
    keep = [
        "did",
        "name",
        "province",
        "city",
        "county",
        "group",
        "subgroup",
        "latitude",
        "longitude",
    ]
    result = metadata[keep].merge(result, on="did", how="left")
    result["proportion"] = result["proportion"].fillna(numpy.nan)

    args._reader = reader
    args._characters = characters
    args._feature = feature

    return result


def run_003(args):
    """Run an expression query and return the result table."""

    expression = args.expression.strip()
    tree = ExpressionParser(expression).parse()
    characters = sorted(expression_characters(tree))
    features = sorted(expression_features(tree))

    reader = MCPDictReadings(convert=not args.no_convert)
    dids = reader.dialect_ids(args.dialect_filter, args.limit)
    readings = reader.load(characters, dids)
    grouped = {did: frame for did, frame in readings.groupby("did", sort=False)}

    result = []
    for did in dids:
        frame = grouped.get(did)
        if frame is None:
            frame = readings.iloc[0:0]
        values = build_feature_values(frame, features)
        value = evaluate_expression(tree, values)
        if value is True:
            status = "match"
        elif value is False:
            status = "no_match"
        else:
            status = "missing"
        result.append(
            {
                "did": did,
                "expression": expression,
                "status": status,
                "details": comparison_details(tree, values),
            }
        )

    result = pandas.DataFrame(result)
    metadata = reader.metadata.loc[dids].reset_index()
    keep = [
        "did",
        "name",
        "province",
        "city",
        "county",
        "group",
        "subgroup",
        "latitude",
        "longitude",
    ]
    result = metadata[keep].merge(result, on="did", how="left")
    result["status"] = result["status"].fillna("missing")
    result["details"] = result["details"].fillna("")
    result["color"] = result["status"].map(STATUS_COLORS)

    args._reader = reader
    args._expression = expression
    args._tree = tree
    args._characters = characters

    return result


def setup_matplotlib():
    """Configure matplotlib for a headless Chinese map."""

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot

    matplotlib.pyplot.rcParams["font.sans-serif"] = [
        "Microsoft YaHei",
        "SimHei",
        "Noto Sans CJK SC",
        "DejaVu Sans",
    ]
    matplotlib.pyplot.rcParams["axes.unicode_minus"] = False

    return matplotlib.pyplot


def default_boundary():
    """Return the bundled standard China boundary."""

    if not os.path.exists(DEFAULT_BOUNDARY):
        raise FileNotFoundError(f"bundled boundary not found: {DEFAULT_BOUNDARY}")
    return DEFAULT_BOUNDARY


def load_boundary(path=None):
    """Read the bundled China boundary."""

    import geopandas

    boundary = geopandas.read_file(path or DEFAULT_BOUNDARY)
    if boundary.crs is not None and boundary.crs.to_epsg() != 4326:
        boundary = boundary.to_crs(4326)

    return boundary


def split_dash_line(boundary):
    """Split a China boundary layer into land polygons and the dash line.

    The bundled layer stores the South China Sea dash line as a separate
    feature whose ``adcode`` is ``100000_JD``.  Other layers have no such
    feature, in which case an empty frame is returned for the dash line.

    Parameters
    ----------
    boundary : geopandas.GeoDataFrame
        Boundary layer read by :func:`load_boundary`.

    Returns
    -------
    land : geopandas.GeoDataFrame
        Province polygons, including Taiwan and the South China Sea islands.
    dash : geopandas.GeoDataFrame
        Thin polygons that make up the South China Sea dash line.
    """

    if "adcode" not in boundary.columns:
        return boundary, boundary.iloc[0:0]

    codes = boundary["adcode"].astype(str)
    return boundary[codes != DASH_LINE_ADCODE], boundary[codes == DASH_LINE_ADCODE]


def add_boundary(ax, boundary=None, zorder=1):
    """Draw the bundled standard China boundary.

    The South China Sea dash line is stored as separate thin polygons and is
    filled so that the dashes keep their usual weight.
    """

    if boundary is None:
        boundary = load_boundary()

    land, dash = split_dash_line(boundary)
    land.boundary.plot(
        ax=ax,
        color="#9a9a9a",
        linewidth=0.5,
        zorder=zorder,
    )
    if not dash.empty:
        dash.plot(
            ax=ax,
            color="#555555",
            edgecolor="none",
            zorder=zorder + 0.1,
        )


def clip_grid_to_boundary(grid_x, grid_y, grid_z):
    """Mask interpolated grid cells outside the boundary polygons."""

    from shapely import contains_xy

    boundary = load_boundary()
    land, _ = split_dash_line(boundary)
    geometry = land.geometry.make_valid().union_all()
    if geometry.is_empty:
        return grid_z

    mask = contains_xy(geometry, grid_x.ravel(), grid_y.ravel())
    clipped = grid_z.copy()
    clipped[~mask.reshape(grid_z.shape)] = numpy.nan
    return clipped


def needs_south_china_sea_inset(extent):
    """Return whether ``extent`` should carry the South China Sea inset.

    Country-scale maps must show the South China Sea islands in a separate
    inset; maps zoomed into a small region do not need one.
    """

    lon0, lon1, lat0, lat1 = extent
    return lat0 > 5.0 and lat1 >= 20.0 and (lon1 - lon0) >= 15.0


def add_south_china_sea_inset(ax, extent):
    """Add the South China Sea islands inset required on maps of China."""

    boundary = load_boundary()
    land, dash = split_dash_line(boundary)
    if dash.empty or not needs_south_china_sea_inset(extent):
        return None

    lon0, lon1, lat0, lat1 = SOUTH_CHINA_SEA_EXTENT

    fig = ax.figure
    fig_width, fig_height = fig.get_size_inches()
    position = ax.get_position()
    width = 0.17
    aspect = (lat1 - lat0) / (lon1 - lon0) / numpy.cos(
        numpy.deg2rad((lat0 + lat1) / 2)
    )
    height = width * (position.width * fig_width) / (position.height * fig_height)
    inset = ax.inset_axes([0.97 - width, 0.04, width, height * aspect])
    inset.set_facecolor("white")
    inset.set_zorder(5)

    # The layer is small, so plot it whole and let the inset axes clip it;
    # geometric clipping would fail on the self-intersecting source polygons.
    land.plot(
        ax=inset,
        facecolor="#f2f2f2",
        edgecolor="#9a9a9a",
        linewidth=0.4,
        zorder=2,
    )
    dash.plot(ax=inset, color="#4d4d4d", edgecolor="none", zorder=3)

    inset.set_xlim(lon0, lon1)
    inset.set_ylim(lat0, lat1)
    inset.set_aspect(1 / numpy.cos(numpy.deg2rad((lat0 + lat1) / 2)))
    inset.set_xticks([])
    inset.set_yticks([])
    inset.set_xlabel("")
    inset.set_ylabel("")
    inset.set_title("南海诸岛", fontsize=7, pad=2)
    for spine in inset.spines.values():
        spine.set_linewidth(0.6)

    return inset


def add_map_note(fig, args):
    """Print the basemap source and, when supplied, the map approval number."""

    note = MAP_SOURCE_NOTE
    approval = (getattr(args, "map_approval", "") or "").strip()
    if approval:
        note = f"审图号：{approval}　{note}"
    fig.text(
        0.995,
        0.005,
        note,
        ha="right",
        va="bottom",
        fontsize=6,
        color="#777777",
    )


def map_extent(result, extent):
    """Return ``(lon0, lon1, lat0, lat1)`` for the map."""

    if extent:
        values = [float(value) for value in extent.split(",")]
        if len(values) != 4:
            raise ValueError("--extent needs lon0,lon1,lat0,lat1")
        return tuple(values)

    data = result.dropna(subset=["latitude", "longitude"])
    if data.empty:
        raise ValueError("no point with latitude/longitude to plot")

    lon0, lon1 = data["longitude"].min(), data["longitude"].max()
    lat0, lat1 = data["latitude"].min(), data["latitude"].max()
    margin = 2.0

    return lon0 - margin, lon1 + margin, lat0 - margin, lat1 + margin


def finish_map(fig, ax, extent, args):
    """Apply common map decorations and save the figure."""

    ax.set_xlim(extent[0], extent[1])
    ax.set_ylim(extent[2], extent[3])
    ax.set_xlabel("经度")
    ax.set_ylabel("纬度")
    ax.grid(True, linestyle=":", linewidth=0.5, color="#cccccc", zorder=0)
    ax.set_axisbelow(True)
    mean_latitude = (extent[2] + extent[3]) / 2
    ax.set_aspect(1 / numpy.cos(numpy.deg2rad(mean_latitude)))

    add_south_china_sea_inset(ax, extent)
    add_map_note(fig, args)

    path = os.path.join(args.output, "map.png")
    fig.savefig(path, dpi=args.dpi, bbox_inches="tight")
    return path


def interpolate_proportion(data, extent, method="idw", grid_size=250, radius=3.0):
    """Interpolate dialect proportions onto a regular longitude/latitude grid.

    Parameters
    ----------
    data : pandas.DataFrame
        Must contain ``longitude``, ``latitude`` and ``proportion`` columns.
    extent : tuple of float
        ``(lon0, lon1, lat0, lat1)`` grid bounds.
    method : {"idw", "linear", "cubic"}
        Interpolation method.  ``idw`` uses inverse-distance weighting over
        nearby points and masks cells far from every observation, which is
        more robust than triangulation when the stations are unevenly spaced.
    grid_size : int
        Number of grid cells along each axis.
    radius : float
        For ``idw``, maximum distance in degrees from an observation; cells
        farther away are left empty.

    Returns
    -------
    grid_x, grid_y, grid_z : numpy.ndarray
        Meshgrid coordinates and interpolated proportions.  Cells with no
        nearby observation are ``nan``.
    """

    from scipy.interpolate import griddata

    data = data.dropna(subset=["longitude", "latitude", "proportion"])
    if len(data) < 4:
        raise ValueError("need at least four points for interpolation")

    # Several dialect points can share one coordinate; average them first.
    points = data.groupby(["longitude", "latitude"], as_index=False)[
        "proportion"
    ].mean()
    if len(points) < 4:
        raise ValueError("need at least four distinct coordinates for interpolation")

    grid_x, grid_y = numpy.meshgrid(
        numpy.linspace(extent[0], extent[1], grid_size),
        numpy.linspace(extent[2], extent[3], grid_size),
    )
    coordinates = points[["longitude", "latitude"]].to_numpy()
    values = points["proportion"].to_numpy()

    if method == "idw":
        from scipy.spatial import cKDTree

        tree = cKDTree(coordinates)
        neighbors = min(12, len(points))
        distances, indices = tree.query(
            numpy.column_stack([grid_x.ravel(), grid_y.ravel()]),
            k=neighbors,
            distance_upper_bound=radius,
        )
        if neighbors == 1:
            distances = distances[:, None]
            indices = indices[:, None]

        valid = numpy.isfinite(distances)
        safe_indices = numpy.where(valid, indices, 0)
        weights = numpy.where(valid, 1.0 / numpy.maximum(distances, 1e-6) ** 2, 0.0)
        denominator = weights.sum(axis=1)
        grid_z = (weights * values[safe_indices]).sum(axis=1)
        grid_z = numpy.divide(
            grid_z,
            denominator,
            out=numpy.full_like(grid_z, numpy.nan),
            where=denominator > 0,
        )
        grid_z = grid_z.reshape(grid_x.shape)
    else:
        try:
            grid_z = griddata(
                coordinates,
                values,
                (grid_x, grid_y),
                method=method,
            )
        except Exception as error:
            raise ValueError(f"interpolation failed: {error}") from error

    if numpy.isnan(grid_z).all():
        raise ValueError("interpolation produced no valid grid")

    return grid_x, grid_y, grid_z


def plot_001(result, args):
    """Draw the exact-partition map for condition 001."""

    pyplot = setup_matplotlib()
    fig, ax = pyplot.subplots(figsize=args.figsize)

    add_boundary(ax)

    data = result.dropna(subset=["latitude", "longitude"])
    present = [key for key in PARTITION_ORDER if key in set(data["partition"])]
    for key in present:
        subset = data[data["partition"] == key]
        if subset.empty:
            continue
        row = subset.iloc[0]
        ax.scatter(
            subset["longitude"],
            subset["latitude"],
            s=args.point_size,
            c=row["color"],
            edgecolors="white",
            linewidths=0.4,
            label=f"{TYPE_LABELS.get(row['type'], row['type'])} ({len(subset)})",
            zorder=3,
        )

    missing = data[data["type"] == "missing"]
    if not missing.empty:
        ax.scatter(
            missing["longitude"],
            missing["latitude"],
            s=args.point_size,
            c=TYPE_COLORS["missing"],
            edgecolors="white",
            linewidths=0.4,
            label=f"缺数据 ({len(missing)})",
            zorder=2,
        )

    if args.label:
        for _, row in data.iterrows():
            ax.annotate(
                str(row["did"]),
                (row["longitude"], row["latitude"]),
                fontsize=4.5,
                xytext=(2, 2),
                textcoords="offset points",
            )

    title = "  ".join(
        f"{key}={''.join(characters)}" for key, characters in args._groups.items()
    )
    ax.set_title(f"001  {title}\nfields: {'+'.join(args._fields)}")
    ax.legend(loc="lower left", fontsize=8, framealpha=0.9)

    extent = map_extent(data, args.extent)
    path = finish_map(fig, ax, extent, args)
    pyplot.close(fig)

    return path


def proportion_colormap(args):
    """Return the colormap used by the 002 proportion map.

    In black-and-white mode the scale is a pure grayscale from ``#ffffff``
    at 0 to ``#000000`` at 1, independent of ``--cmap``.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed 002 arguments; ``bw`` selects the black-and-white scale.

    Returns
    -------
    cmap : str or matplotlib.colors.Colormap
        A matplotlib colormap name or object.
    """

    if getattr(args, "bw", False):
        from matplotlib.colors import LinearSegmentedColormap

        return LinearSegmentedColormap.from_list(
            "proportion_bw", ["#ffffff", "#000000"]
        )
    return args.cmap


def plot_002(result, args):
    """Draw the proportion map for condition 002."""

    pyplot = setup_matplotlib()
    fig, ax = pyplot.subplots(figsize=args.figsize)
    cmap = proportion_colormap(args)
    if getattr(args, "bw", False):
        contour_color = "#808080"
        edge_color = "#000000"
        colorbar_label = "比例（0 纯白，1 纯黑）"
    else:
        contour_color = "white"
        edge_color = "white"
        colorbar_label = "比例"

    data = result.dropna(subset=["latitude", "longitude", "proportion"])
    if data.empty:
        located = result.dropna(subset=["latitude", "longitude"])
        extent = map_extent(located, args.extent)
        add_boundary(ax)
        ax.text(
            0.5,
            0.5,
            "没有可绘制的比例\n（参照字在这些方言中缺失）",
            ha="center",
            va="center",
            transform=ax.transAxes,
            fontsize=14,
            color="#666666",
        )
        ax.set_title(
            f"002  feature: {format_feature(args._feature)}\n没有可绘制的比例"
        )
        path = finish_map(fig, ax, extent, args)
        pyplot.close(fig)
        return path

    extent = map_extent(data, args.extent)

    if args.interpolate:
        grid_x, grid_y, grid_z = interpolate_proportion(
            data,
            extent,
            method=args.interpolate,
            grid_size=args.grid_size,
            radius=args.interpolate_radius,
        )
        if args.clip_boundary:
            grid_z = clip_grid_to_boundary(grid_x, grid_y, grid_z)

        filled = ax.contourf(
            grid_x,
            grid_y,
            grid_z,
            levels=numpy.linspace(0, 1, 101),
            cmap=cmap,
            zorder=2,
        )
        colorbar = fig.colorbar(filled, ax=ax, shrink=0.7)
        colorbar.set_label(colorbar_label)

        if args.contour:
            lines = ax.contour(
                grid_x,
                grid_y,
                grid_z,
                levels=numpy.arange(0.1, 1.0, 0.1),
                colors=contour_color,
                linewidths=0.5,
                alpha=0.7,
                zorder=2.5,
            )
            ax.clabel(lines, fmt="%.1f", fontsize=6)

        # Keep the observations visible as small translucent dots.
        if args.point_size > 0:
            ax.scatter(
                data["longitude"],
                data["latitude"],
                s=args.point_size * 0.4,
                c=data["proportion"],
                cmap=cmap,
                vmin=0,
                vmax=1,
                alpha=0.6,
                edgecolors=edge_color if args.bw else "none",
                linewidths=0.4,
                zorder=3,
            )
    else:
        scatter = ax.scatter(
            data["longitude"],
            data["latitude"],
            s=args.point_size,
            c=data["proportion"],
            cmap=cmap,
            vmin=0,
            vmax=1,
            edgecolors=edge_color,
            linewidths=0.4,
            zorder=3,
        )
        colorbar = fig.colorbar(scatter, ax=ax, shrink=0.7)
        colorbar.set_label(colorbar_label)

    feature_text = format_feature(args._feature)
    characters = args._characters
    if len(characters) > 10:
        shown_characters = "、".join(characters[:8]) + f" 等{len(characters)}字"
    else:
        shown_characters = "、".join(characters)
    title = f"002  类字 {shown_characters}\n" f"feature: {feature_text}"
    if args.interpolate:
        title += (
            f"\ninterpolated: {args.interpolate} ({args.grid_size}x{args.grid_size})"
        )
    ax.set_title(title)

    add_boundary(ax, zorder=4)

    path = finish_map(fig, ax, extent, args)
    pyplot.close(fig)

    return path


def plot_003(result, args):
    """Draw the match / no-match / missing map for condition 003."""

    pyplot = setup_matplotlib()
    fig, ax = pyplot.subplots(figsize=args.figsize)

    add_boundary(ax)

    data = result.dropna(subset=["latitude", "longitude"])
    counts = result["status"].value_counts()
    for status in STATUS_ORDER:
        subset = data[data["status"] == status]
        if subset.empty:
            continue
        ax.scatter(
            subset["longitude"],
            subset["latitude"],
            s=args.point_size,
            c=STATUS_COLORS[status],
            edgecolors="white",
            linewidths=0.4,
            label=f"{STATUS_LABELS[status]} ({int(counts.get(status, 0))})",
            zorder=3,
        )

    if args.label:
        for _, row in data.iterrows():
            ax.annotate(
                str(row["did"]),
                (row["longitude"], row["latitude"]),
                fontsize=4.5,
                xytext=(2, 2),
                textcoords="offset points",
            )

    expression = args._expression
    if len(expression) > 70:
        expression = expression[:67] + "..."
    ax.set_title(f"003  {expression}")
    ax.legend(loc="lower left", fontsize=8, framealpha=0.9)

    extent = map_extent(data, args.extent)
    path = finish_map(fig, ax, extent, args)
    pyplot.close(fig)

    return path


def write_summary_001(result, args):
    """Write a human-readable summary and return its lines."""

    lines = [
        "condition 001",
        "groups: "
        + "  ".join(
            f"{key}={''.join(characters)}" for key, characters in args._groups.items()
        ),
        f"fields: {','.join(args._fields)}",
        f"profile: {args.profile}",
        f"dialects: {len(result)}",
        "",
    ]

    for key in TYPE_ORDER:
        subset = result[result["type"] == key]
        lines.append(f"[{TYPE_LABELS[key]}] {len(subset)}")
        for _, row in subset.iterrows():
            profiles = "  ".join(
                f"{name}={row[f'profile_{name}']}" for name in args._groups
            )
            lines.append(
                f"  {row['did']}\t{row['name']}\t{row['province']}\t"
                f"{row['group']}\t{profiles}"
            )
        lines.append("")

    lines.append("[colors]")
    seen = set()
    for _, row in result.iterrows():
        partition = row["partition"]
        if partition in seen:
            continue
        seen.add(partition)
        lines.append(
            f"  {partition}\t{TYPE_LABELS.get(row['type'], row['type'])}\t{row['color']}"
        )

    text = "\n".join(lines)
    with open(
        os.path.join(args.output, "summary.txt"),
        "w",
        encoding="utf-8",
        newline="\n",
    ) as file:
        file.write(text + "\n")

    return lines


def write_summary_002(result, args):
    """Write a human-readable summary and return its lines."""

    feature_text = format_feature(args._feature)

    lines = [
        "condition 002",
        f"characters: {''.join(args._characters)}",
        f"feature: {feature_text}",
        f"unit: {args.unit}",
        f"polyphone: {args.polyphone}",
        f"dialects: {len(result)}",
        "",
    ]

    ranked = result.dropna(subset=["proportion"]).sort_values(
        "proportion", ascending=False
    )
    for _, row in ranked.iterrows():
        lines.append(
            f"{row['did']}\t{row['name']}\t{row['province']}\t"
            f"{row['group']}\t{row['n_match']:g}/{row['n_total']}\t"
            f"{row['proportion']:.4f}\t{row['matched']}"
        )

    if args.threshold is not None:
        selected = ranked[ranked["proportion"] >= args.threshold]
        lines.extend(
            [
                "",
                f"[proportion >= {args.threshold}] {len(selected)}",
            ]
        )
        lines.extend(
            f"  {row['did']}\t{row['proportion']:.4f}" for _, row in selected.iterrows()
        )

    text = "\n".join(lines)
    with open(
        os.path.join(args.output, "summary.txt"),
        "w",
        encoding="utf-8",
        newline="\n",
    ) as file:
        file.write(text + "\n")

    return lines


def write_summary_003(result, args):
    """Write a human-readable summary for an expression query."""

    lines = [
        "condition 003",
        f"expression: {args._expression}",
        f"characters: {''.join(args._characters)}",
        f"dialects: {len(result)}",
    ]
    for status in STATUS_ORDER:
        lines.append(
            f"[{STATUS_LABELS[status]}] {int((result['status'] == status).sum())}"
        )

    for status in STATUS_ORDER:
        subset = result[result["status"] == status]
        lines.append("")
        lines.append(f"[{STATUS_LABELS[status]}]")
        for _, row in subset.iterrows():
            lines.append(
                f"  {row['did']}\t{row['name']}\t{row['province']}\t"
                f"{row['group']}\t{row['details']}"
            )

    lines.append("")
    lines.append("[colors]")
    for status in STATUS_ORDER:
        lines.append(f"  {STATUS_LABELS[status]}\t{STATUS_COLORS[status]}")

    text = "\n".join(lines)
    with open(
        os.path.join(args.output, "summary.txt"),
        "w",
        encoding="utf-8",
        newline="\n",
    ) as file:
        file.write(text + "\n")

    return lines


def build_parser():
    """Build the command line parser."""

    parser = argparse.ArgumentParser(
        description="Query MCPDict dialects by pronunciation conditions.",
    )
    subparsers = parser.add_subparsers(dest="mode", required=True)

    def add_common(subparser):
        subparser.add_argument(
            "--output",
            default=None,
            help="output directory (default: output/dialect_conditions/<mode>)",
        )
        subparser.add_argument(
            "--map-approval",
            default="",
            help="map approval number printed on the map, e.g. GS(20xx)xxxx号",
        )
        subparser.add_argument(
            "--extent",
            default=None,
            help="map extent lon0,lon1,lat0,lat1",
        )
        subparser.add_argument(
            "--dialect-filter",
            default=None,
            help="pandas query on dialect metadata, e.g. \"group == '官话'\"",
        )
        subparser.add_argument(
            "--limit",
            type=int,
            default=None,
            help="only use the first N dialects (for quick tests)",
        )
        subparser.add_argument(
            "--no-convert",
            action="store_true",
            help="do not add simplified/traditional variants of characters",
        )
        subparser.add_argument(
            "--label",
            action="store_true",
            help="annotate dialect names on the map",
        )
        subparser.add_argument(
            "--point-size",
            type=float,
            default=30.0,
            help="scatter marker area in points squared (0 hides points; "
            "useful with --interpolate)",
        )
        subparser.add_argument("--dpi", type=int, default=300)
        subparser.add_argument("--figsize", type=float, nargs=2, default=(10, 8))

    parser_001 = subparsers.add_parser(
        "001",
        help="classify the exact equality partition (5 cases for 3 groups, 15 for 4)",
    )
    parser_001.add_argument(
        "groups",
        nargs="+",
        metavar="GROUP",
        help="three or four groups; each group is characters separated by "
        'comma or whitespace, e.g. 端 or "端,透" (three groups: 5 partitions; '
        "four groups: 15 partitions)",
    )
    parser_001.add_argument(
        "--fields",
        default="initial,final,tone",
        help="reading fields, comma separated (initial, final, tone, " "tone_category)",
    )
    parser_001.add_argument(
        "--profile",
        choices=["union", "intersection"],
        default="union",
        help="how to build a multi-character group profile",
    )
    parser_001.add_argument(
        "--color-map",
        default=None,
        help="assign colours, e.g. 'AB|C=#d62728,AC|B=#ff7f0e'; "
        "keys are exact partitions such as AB|C or type names",
    )
    add_common(parser_001)

    parser_002 = subparsers.add_parser(
        "002",
        help="compute the proportion of a character class with a feature",
    )
    parser_002.add_argument(
        "characters",
        metavar="CHARACTERS",
        help='character class, e.g. "端,透,定,泥" or @class.txt',
    )
    parser_002.add_argument(
        "feature",
        metavar="FEATURE",
        help="e.g. tone_category=陰平, final~=^i, initial!=p, or S=三 "
        "(same initial as the reference character 三)",
    )
    parser_002.add_argument(
        "--unit",
        choices=["character", "reading"],
        default="character",
        help="proportion over characters (default) or readings",
    )
    parser_002.add_argument(
        "--polyphone",
        choices=["all", "any", "half"],
        default="all",
        help="multi-reading characters: all readings must match (all), "
        "one match is enough (any), or a mixed character counts 0.5 (half)",
    )
    parser_002.add_argument(
        "--threshold",
        type=float,
        default=None,
        help="list dialects with proportion at least this value",
    )
    parser_002.add_argument(
        "--cmap",
        default="viridis",
        help="matplotlib colormap name, e.g. viridis or magma (default: viridis)",
    )
    parser_002.add_argument(
        "--bw",
        action="store_true",
        help="black-and-white scale: 0 = pure white, 1 = pure black "
        "(overrides --cmap)",
    )
    parser_002.add_argument(
        "--interpolate",
        choices=["idw", "linear", "cubic"],
        default=None,
        help="draw a continuous surface: idw (robust), linear or cubic",
    )
    parser_002.add_argument(
        "--grid-size",
        type=int,
        default=250,
        help="interpolation grid size along each axis (default: 250)",
    )
    parser_002.add_argument(
        "--interpolate-radius",
        type=float,
        default=3.0,
        help="IDW search radius in degrees; distant cells stay empty " "(default: 3.0)",
    )
    parser_002.add_argument(
        "--contour",
        action="store_true",
        help="overlay contour lines on the interpolated surface",
    )
    parser_002.add_argument(
        "--clip-boundary",
        action="store_true",
        help="clip the interpolated surface to the boundary polygons",
    )
    add_common(parser_002)

    parser_003 = subparsers.add_parser(
        "003",
        help="evaluate a boolean expression over character readings",
    )
    parser_003.add_argument(
        "expression",
        metavar="EXPRESSION",
        help="e.g. 'S:[三=山 & 三≠闪]', 'S:三<>山 & S:三{}闪', "
        "'S:三=T & S:三 Cm 山'; supports &, /, no, <> and {}",
    )
    add_common(parser_003)

    return parser


def main(argv=None):
    """Run the command line interface."""

    configure_console()
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.mode == "001":
        if len(args.groups) not in {3, 4}:
            parser.error("001 needs three or four groups")

    if args.point_size < 0:
        parser.error("--point-size cannot be negative")
    if args.mode == "002":
        if args.grid_size < 20:
            parser.error("--grid-size must be at least 20")
        if args.interpolate_radius <= 0:
            parser.error("--interpolate-radius must be positive")
        if args.contour and not args.interpolate:
            parser.error("--contour requires --interpolate")
        if args.clip_boundary and not args.interpolate:
            parser.error("--clip-boundary requires --interpolate")

    if args.output is None:
        args.output = os.path.join("output", "dialect_conditions", args.mode)
    os.makedirs(args.output, exist_ok=True)

    if args.mode == "001":
        result = run_001(args)
        result.to_csv(
            os.path.join(args.output, "result.csv"),
            index=False,
            encoding="utf-8-sig",
            lineterminator="\n",
        )
        map_path = plot_001(result, args)
        lines = write_summary_001(result, args)
        print(f"MCPDict dialects: {len(result)}")
        for key in TYPE_ORDER:
            print(f"  {TYPE_LABELS[key]}: {int((result['type'] == key).sum())}")
        print(f"CSV: {os.path.join(args.output, 'result.csv')}")
        print(f"map: {map_path}")
        print(f"summary: {os.path.join(args.output, 'summary.txt')}")

    elif args.mode == "002":
        result = run_002(args)
        result.to_csv(
            os.path.join(args.output, "result.csv"),
            index=False,
            encoding="utf-8-sig",
            lineterminator="\n",
        )
        map_path = plot_002(result, args)
        write_summary_002(result, args)
        ranked = result.dropna(subset=["proportion"]).sort_values(
            "proportion", ascending=False
        )
        print(f"MCPDict dialects: {len(result)}")
        print(
            f"proportion range: {ranked['proportion'].min():.3f} - "
            f"{ranked['proportion'].max():.3f}"
        )
        if args.threshold is not None:
            print(
                f"proportion >= {args.threshold}: "
                f"{int((ranked['proportion'] >= args.threshold).sum())}"
            )
        print(f"CSV: {os.path.join(args.output, 'result.csv')}")
        print(f"map: {map_path}")
        print(f"summary: {os.path.join(args.output, 'summary.txt')}")

    else:
        result = run_003(args)
        result.to_csv(
            os.path.join(args.output, "result.csv"),
            index=False,
            encoding="utf-8-sig",
            lineterminator="\n",
        )
        map_path = plot_003(result, args)
        write_summary_003(result, args)
        print(f"MCPDict dialects: {len(result)}")
        for status in STATUS_ORDER:
            print(
                f"  {STATUS_LABELS[status]}: "
                f"{int((result['status'] == status).sum())}"
            )
        print(f"CSV: {os.path.join(args.output, 'result.csv')}")
        print(f"map: {map_path}")
        print(f"summary: {os.path.join(args.output, 'summary.txt')}")

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ValueError as error:
        sys.stderr.write(f"error: {error}\n")
        sys.exit(2)
