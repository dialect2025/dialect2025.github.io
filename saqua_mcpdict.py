# -*- coding: utf-8 -*-

"""Read the bundled MCPDict (漢字音典) dialect data.

The release ships a copy of the MCPDict cache under ``data/mcpdict``: the
``*.tsv`` readings, the ``.dialects`` metadata table and ``_詳情.json`` tone
map.  Set ``SAQUA_MCPDICT`` to use a cache stored somewhere else.
"""

__author__ = "SinComp contributors"


import json
import os

import pandas

from saqua_ipa import _TONES, clean_ipa, parse


HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_MCPDICT = os.path.join(HERE, "data", "mcpdict")


def mcpdict_dir():
    """Return the directory of the MCPDict cache used by the release."""

    return os.environ.get("SAQUA_MCPDICT") or DEFAULT_MCPDICT


def load_dialects(root):
    """Load the dialect metadata table cached in ``root``."""

    path = os.path.join(root, ".dialects")
    if not os.path.isfile(path):
        raise FileNotFoundError(
            f"MCPDict metadata not found: {path}. Point SAQUA_MCPDICT at a "
            "complete MCPDict cache."
        )
    return pandas.read_csv(
        path, encoding="utf-8", dtype={"did": str}
    ).set_index("did")


def load_tone_map(root):
    """Load the dialect tone value / tone category table."""

    path = os.path.join(root, "_詳情.json")
    if not os.path.isfile(path):
        raise FileNotFoundError(
            f"MCPDict tone table not found: {path}. Point SAQUA_MCPDICT at a "
            "complete MCPDict cache."
        )

    info = pandas.read_json(path, orient="index", encoding="utf-8")
    parts = []
    for tones in info["聲調"].map(json.loads):
        frame = pandas.DataFrame(
            tones, index=["tone", "", "", "tone_category", ""]
        ).T[["tone", "tone_category"]]
        parts.append(frame)

    tone_map = pandas.concat(parts, axis=0, keys=info.index)
    tone_map["tone"] = tone_map["tone"].str.replace(
        f'[^{"".join(_TONES)}]', "", regex=True
    )
    return tone_map


class MCPDictReadings:
    """Read selected characters from the local MCPDict cache."""

    def __init__(self, convert=True):
        self.root = mcpdict_dir()
        self.metadata = load_dialects(self.root)
        self.tone_map = load_tone_map(self.root)
        self._convert = convert
        self._t2s = None
        self._s2t = None

        if convert:
            import opencc

            self._t2s = opencc.OpenCC("t2s")
            self._s2t = opencc.OpenCC("s2t")

    def variants(self, character):
        """Return simplified/traditional variants of a character."""

        result = [character]
        if self._convert:
            for converter in (self._t2s, self._s2t):
                variant = converter.convert(character)
                if variant not in result:
                    result.append(variant)

        return result

    def canonical_map(self, characters):
        """Map every accepted variant to its canonical input character."""

        mapping = {}
        for character in characters:
            for variant in self.variants(character):
                mapping.setdefault(variant, character)
        for character in characters:
            # An exact input character always wins over a converted variant.
            mapping[character] = character

        return mapping

    def dialect_ids(self, query=None, limit=None):
        """Return dialect IDs after an optional pandas query and limit."""

        metadata = self.metadata
        if query:
            metadata = metadata.query(query)

        dids = metadata.index.tolist()
        if limit is not None:
            dids = dids[:limit]

        if not dids:
            raise ValueError("no dialect selected")

        return dids

    def load(self, characters, dids):
        """Load the readings of ``characters`` in the selected dialects.

        Returns
        -------
        readings : pandas.DataFrame
            One row per reading with columns ``did``, ``character``,
            ``char`` (canonical character), ``ipa``, ``note``, ``initial``,
            ``final``, ``tone`` and ``tone_category``.
        """


        mapping = self.canonical_map(characters)
        wanted = set(mapping)
        rows = []

        for did in dids:
            path = os.path.join(self.root, did + ".tsv")
            if not os.path.exists(path):
                raise FileNotFoundError(
                    f"MCPDict file not found: {path}. Download the MCPDict "
                    'dataset first, for example: python -c "import '
                    "sincomp.datasets as d; d.get('mcpdict').get_dialects()\""
                )

            with open(path, encoding="utf-8") as file:
                for line in file:
                    if line.startswith("#"):
                        continue
                    fields = line.rstrip("\n").split("\t")
                    character = fields[0]
                    if character not in wanted:
                        continue
                    rows.append(
                        (
                            did,
                            character,
                            fields[1] if len(fields) > 1 else "",
                            fields[2] if len(fields) > 2 else "",
                        )
                    )

        if not rows:
            return pandas.DataFrame(
                columns=[
                    "did",
                    "character",
                    "char",
                    "ipa",
                    "note",
                    "initial",
                    "final",
                    "tone",
                    "tone_category",
                ]
            )

        data = pandas.DataFrame(
            rows,
            columns=["did", "character", "ipa", "note"],
        )
        segments = data["ipa"].str.extract(r"([^0-9]*)([0-9][0-9a-z]*)?")
        parsed = parse(
            clean_ipa(segments[0].fillna(""), force=True)
        )

        data["initial"] = parsed["initial"].fillna("∅").replace("", "∅")
        data["final"] = parsed["final"].fillna("∅").replace("", "∅")
        data["tone_num"] = segments[1]

        index = pandas.MultiIndex.from_arrays(
            [
                data["did"],
                data["tone_num"],
            ]
        )
        tones = self.tone_map.reindex(index)
        data["tone"] = tones["tone"].to_numpy()
        data["tone_category"] = tones["tone_category"].to_numpy()

        # 郎溪 gives tone values directly instead of tone numbers.
        langxi = data["did"] == "郎溪"
        data.loc[langxi, "tone"] = data.loc[langxi, "tone_num"]
        data.loc[langxi, "tone_category"] = pandas.NA

        data["char"] = data["character"].map(mapping)
        data["tone"] = data["tone"].replace("", pandas.NA)
        data = data.drop_duplicates(
            subset=["did", "char", "initial", "final", "tone", "tone_category"],
        )

        return data[
            [
                "did",
                "character",
                "char",
                "ipa",
                "note",
                "initial",
                "final",
                "tone",
                "tone_category",
            ]
        ]
