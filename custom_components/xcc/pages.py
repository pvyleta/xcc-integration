"""Which pages a controller has, and which of them are read.

Pure functions over the controller's own XML, no Home Assistant imports.

``main.xml`` is the controller's menu: one ``<F U="tuv1.xml">`` per page, with
the page's enable bit (``INPUTV``), its name (``INPUTN``, or ``J``/``E``
attributes) and an icon (``INPUTI``). A descriptor page names its data pages
itself: ``<block data="TUV12">`` is filled from ``TUV12.XML``. Pages that exist
once per circuit, zone or inverter carry an index in their address
(``okruh.xml?page=2``) and their data pages end in it (``OKRUH12.XML``,
``OKRUH22.XML``). Nothing here is guessed by fetching.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

# Pages main.xml does not list. stavjed.xml is the unit itself and is always
# read; the others are offered when the controller has them.
ALWAYS_PAGES: tuple[str, ...] = ("stavjed.xml",)
UNLISTED_PAGES: dict[str, tuple[str, str]] = {
    "stavjed.xml": ("Stav jednotky", "Unit status"),
    "nast.xml": ("Nastavení TČ", "Heat pump settings"),
    "fveinv.xml?page=0": ("FV měnič", "PV inverter"),
    "fvesoc.xml": ("Křivka SOC baterie", "Battery SOC curve"),
}
# Data pages no descriptor names. STATUS.XML is the main page's summary.
# FVEINV10.XML: older firmware serves fveinv.xml as HTML, without blocks.
EXTRA_DATA_PAGES: dict[str, tuple[str, ...]] = {
    "stavjed.xml": ("STATUS.XML",),
    "fveinv.xml?page=0": ("FVEINV10.XML",),
}

_F_RE = re.compile(r"<F\b([^>]*?)(?:/>|>(.*?)</F>)", re.DOTALL)
_ATTR_RE = re.compile(r'\b([A-Za-z_]+)="([^"]*)"')
_INPUT_RE = re.compile(r"<(INPUT[A-Z]+)\b([^>]*)>")
_BLOCK_RE = re.compile(r"<block\b([^>]*)>")


@dataclass(frozen=True)
class MenuPage:
    """One page of the controller's menu."""

    url: str  # as main.xml gives it: "okruh.xml?page=2", "tuv1.xml"
    name: str  # Czech, or the user's own name for the page
    name_en: str
    in_use: bool  # the controller's own verdict, the default selection

    @property
    def descriptor(self) -> str:
        return self.url.split("?")[0]

    @property
    def index(self) -> str:
        """Instance index of a per-circuit / per-zone page, else ``""``."""
        return self.url.rpartition("=")[2] if "?" in self.url else ""

    def label(self, english: bool) -> str:
        name = (self.name_en if english else self.name) or self.name or self.name_en
        return f"{name} ({self.url})" if name else self.url


def parse_menu(main_xml: str) -> list[MenuPage]:
    """Pages listed by ``main.xml``, in its order.

    In use means: the enable bit where the page has one; otherwise an icon
    (``biv.xml`` has no enable bit and is always there) or, for a room zone,
    a name. ``spot.xml`` has none of them and stays off until chosen.
    """
    pages: list[MenuPage] = []
    seen: set[str] = set()
    for attrs_text, body in _F_RE.findall(main_xml):
        attrs = dict(_ATTR_RE.findall(attrs_text))
        url = attrs.get("U", "").strip()
        if not url or url in seen:
            continue
        seen.add(url)
        inputs = {
            tag: dict(_ATTR_RE.findall(rest)).get("VALUE", "")
            for tag, rest in _INPUT_RE.findall(body or "")
        }
        own_name = inputs.get("INPUTN", "").strip()
        if "INPUTV" in inputs:
            in_use = inputs["INPUTV"] == "1"
        else:
            in_use = inputs.get("INPUTI", "0") not in ("", "0") or bool(own_name)
        pages.append(
            MenuPage(
                url=url,
                name=own_name or attrs.get("J", ""),
                name_en=own_name or attrs.get("E", ""),
                in_use=in_use,
            )
        )
    return pages


def unlisted_pages(menu: list[MenuPage]) -> list[MenuPage]:
    """The pages main.xml does not list, as menu entries."""
    listed = {page.descriptor for page in menu}
    return [
        MenuPage(url=url, name=cs, name_en=en, in_use=True)
        for url, (cs, en) in UNLISTED_PAGES.items()
        if url.split("?")[0] not in listed
    ]


def selected_pages(
    menu: list[MenuPage], options: dict[str, Any] | None
) -> list[MenuPage]:
    """Menu entries to read: the controller's verdict, then the user's choices.

    ``options["enabled_pages"]`` adds pages the controller reports unused,
    ``options["disabled_pages"]`` drops pages it reports in use. Both hold
    menu addresses. Pages in :data:`ALWAYS_PAGES` cannot be dropped.
    """
    options = options or {}
    enabled = set(options.get("enabled_pages") or ())
    disabled = set(options.get("disabled_pages") or ())
    return [
        page
        for page in menu
        if page.url in ALWAYS_PAGES
        or page.url in enabled
        or (page.in_use and page.url not in disabled)
    ]


def selection_overrides(
    menu: list[MenuPage], chosen: list[str] | set[str]
) -> dict[str, list[str]]:
    """Turn the pages ticked in a form into the two option lists."""
    chosen = set(chosen)
    return {
        "enabled_pages": sorted(
            p.url for p in menu if p.url in chosen and not p.in_use
        ),
        "disabled_pages": sorted(
            p.url
            for p in menu
            if p.url not in chosen and p.in_use and p.url not in ALWAYS_PAGES
        ),
    }


@dataclass(frozen=True)
class Block:
    """One ``<block>`` of a descriptor: where its values are, when it shows."""

    data_page: str
    # (prop, value) pairs that must all hold, as the page names the props.
    conditions: tuple[tuple[str, str], ...] = ()


def visibility_conditions(vis_data: str) -> tuple[tuple[str, str], ...]:
    """``"2;TO-KONSTANTNI;0;TO-NATOP-REZIM;0"`` as (prop, value) pairs."""
    parts = (vis_data or "").split(";")
    try:
        count = int(parts[0])
    except ValueError:
        return ()
    pairs = list(zip(parts[1::2], parts[2::2]))[:count]
    return tuple(pairs)


def blocks_of(page: MenuPage, descriptor_xml: str) -> list[Block]:
    """Blocks of ``page`` with the data page each is filled from."""
    blocks = []
    for attrs_text in _BLOCK_RE.findall(descriptor_xml):
        attrs = dict(_ATTR_RE.findall(attrs_text))
        if not attrs.get("data"):
            continue
        blocks.append(
            Block(
                data_page=f"{attrs['data']}{page.index}.XML",
                conditions=visibility_conditions(attrs.get("visData", "")),
            )
        )
    blocks.extend(Block(data_page=name) for name in EXTRA_DATA_PAGES.get(page.url, ()))
    return blocks


def data_pages_of(page: MenuPage, descriptor_xml: str) -> list[str]:
    """Every data page that fills ``page``, shown or not."""
    return list(dict.fromkeys(b.data_page for b in blocks_of(page, descriptor_xml)))


def _same_value(actual: str | None, expected: str) -> bool:
    if actual is None:
        return False
    if actual == expected:
        return True
    try:
        return float(actual) == float(expected)
    except ValueError:
        return False


def pages_to_read(blocks: list[Block], values: dict[str, str]) -> list[str]:
    """Data pages with at least one block the controller would show.

    The controller's own pages hide a block whose ``visData`` does not hold
    (circulation that is not installed, the heating curve of a circuit run at
    constant temperature). A page with nothing to show is not read, so its
    settings do not become entities. A condition on a value not read yet does
    not hold; :func:`pages_to_probe` names the pages worth one read to learn it.
    """
    shown = [
        block.data_page
        for block in blocks
        if all(_same_value(values.get(prop), value) for prop, value in block.conditions)
    ]
    return list(dict.fromkeys(shown))


def pages_to_probe(blocks: list[Block], values: dict[str, str]) -> list[str]:
    """Data pages of blocks that hang on a value nothing has read yet.

    Usually another page of the same menu entry carries the value. Where the
    block's own page is the only one that does (``aku.xml``: one block, shown
    when ``VARIANTAAKUMULACE`` is 1, a prop only ``AKU1.XML`` has), the page
    has to be read once to find out. A block with a known condition that
    fails is hidden whatever the unknown ones say.
    """
    probe = []
    for block in blocks:
        known = [(p, v) for p, v in block.conditions if p in values]
        if len(known) == len(block.conditions):
            continue
        if all(_same_value(values[p], v) for p, v in known):
            probe.append(block.data_page)
    return list(dict.fromkeys(probe))
