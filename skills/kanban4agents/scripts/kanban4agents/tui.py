"""Interactive viewer. Only the interactive CLI path imports this module."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

from rich.text import Text
from textual import events
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, VerticalScroll
from textual.widgets import DataTable, OptionList, Static
from textual.widgets.option_list import Option

from . import viewer

_MIN_TABLE_WIDTH = 82
_MIN_LANE_WIDTH = 27
_SCROLLBAR_WIDTH = 2
_COLUMN_PADDING = 2


def _column_widths(width: int) -> dict[str, int]:
    """Give the title and blockers the space left by the fixed columns."""
    widths = {"ID": 6, "Rank": 5, "Title": 0, "Stage": 11, "Owner": 13, "Blockers": 0}
    padding = _COLUMN_PADDING * len(widths)
    remaining = width - sum(widths.values()) - padding - _SCROLLBAR_WIDTH
    widths["Blockers"] = remaining * 2 // 5
    widths["Title"] = remaining - widths["Blockers"]
    return widths


def _compact_row(card: viewer.Card) -> Text:
    lines = [
        f"#{card['id']}  {card['priority']}  {card['title']}",
        f"{viewer.stage(card)} · {viewer.owner_label(card)}",
    ]
    if status := viewer.impediments(card):
        lines.append(status)
    return Text("\n".join(map(viewer.literal, lines)))


def _cells(card: viewer.Card) -> Iterator[Text]:
    fields = (
        f"#{card['id']}",
        card["priority"],
        card["title"],
        viewer.stage(card),
        viewer.owner_label(card),
        viewer.impediments(card) or "—",
    )
    for field in fields:
        yield Text(viewer.literal(field), no_wrap=True, overflow="ellipsis")


def _selected_row(cards: list[viewer.Card], selected: int | None) -> int:
    return next((i for i, card in enumerate(cards) if card["id"] == selected), 0)


class CardTable(DataTable):
    """Keep local IDs visible even when the terminal is too narrow for columns."""

    def __init__(self, cards: list[viewer.Card], selected: int | None) -> None:
        super().__init__(cursor_type="row", zebra_stripes=True)
        self.cards = cards
        self.selected = selected

    def on_resize(self, event: events.Resize) -> None:
        row = (
            self.cursor_row
            if self.row_count
            else _selected_row(self.cards, self.selected)
        )
        self.clear(columns=True)
        width = event.size.width
        if width < _MIN_TABLE_WIDTH:
            available = width - _COLUMN_PADDING - _SCROLLBAR_WIDTH
            self.add_column("Cards by priority", width=max(1, available))
            for card in self.cards:
                self.add_row(_compact_row(card), key=str(card["id"]), height=None)
        else:
            for label, size in _column_widths(width).items():
                self.add_column(label, width=size)
            for card in self.cards:
                self.add_row(*_cells(card), key=str(card["id"]))
        self.move_cursor(row=row, animate=False)


class Kanban(Horizontal):
    """Keep the selected column on screen, even on a one-column terminal."""

    def __init__(self, columns: list[OptionList], selected: int | None) -> None:
        super().__init__(*columns)
        self.active = next(
            (lane for lane in columns if lane.highlighted_option.id == str(selected)),
            columns[0],
        )

    def show_lane(self, lane: OptionList) -> None:
        """Show the page of columns that includes the focused lane."""
        self.active = lane
        visible = max(1, self.size.width // _MIN_LANE_WIDTH)
        start = self.children.index(lane) // visible * visible
        for index, column in enumerate(self.children):
            column.display = start <= index < start + visible
        lane.focus()

    def on_resize(self, event: events.Resize) -> None:
        self.show_lane(self.active)

    def on_descendant_focus(self, event: events.DescendantFocus) -> None:
        if isinstance(event.widget, OptionList):
            self.active = event.widget


def _card_option(card: viewer.Card) -> Option:
    text = Text()
    text.append(f"#{card['id']}  {viewer.literal(card['priority'])}", style="bold")
    text.append("\n" + viewer.literal(card["title"]))
    text.append("\n" + viewer.literal(viewer.owner_label(card)), style="italic")
    if blocked := viewer.impediments(card):
        text.append("\n" + viewer.literal(blocked), style="bold")
    return Option(text, id=str(card["id"]))


def _lanes(result: viewer.BoardView, selected: int | None) -> Iterator[OptionList]:
    """Group occupied stages, including stages saved under older workflows."""
    groups: dict[str, list[viewer.Card]] = {
        name: [] for name in result["project"]["stages"]
    }
    for card in result["cards"]:
        groups.setdefault(viewer.stage(card), []).append(card)
    if "Delivered" in groups:
        groups["Delivered"] = groups.pop("Delivered")
    for label, cards in groups.items():
        if not cards:
            continue
        lane = OptionList(*map(_card_option, cards), markup=False)
        lane.border_title = Text(f"{viewer.literal(label)} · {len(cards)}")
        lane.highlighted = _selected_row(cards, selected)
        yield lane


def _details(result: viewer.CardView) -> VerticalScroll:
    content = Text()
    for label, lines in viewer.details(result):
        content.append("\n" + label + "\n", style="bold cyan")
        for line in lines:
            content.append(viewer.literal(line) + "\n")
    return VerticalScroll(Static(content), id="detail")


class Viewer(App[None]):
    """Browse local board snapshots without modifying stored card data."""

    CSS = """
    #title, #keys { height: 1; padding: 0 1; background: $panel; }
    #title { color: $accent; text-style: bold; }
    #keys { color: $text-muted; height: auto; max-height: 2; }
    #body, CardTable, Kanban { height: 1fr; }
    OptionList {
        height: 1fr; width: 1fr; border: round $border;
        border-title-color: $text;
    }
    OptionList:focus { border: round $accent; border-title-style: bold; }
    OptionList > .option-list--option { padding: 0 1 1 1; }
    #detail { padding: 0 2; }
    #empty { margin: 1 2; }
    """
    BINDINGS = [
        Binding("tab", "layout", priority=True),
        Binding("ctrl+c,q", "quit", priority=True),
        ("escape", "back"),
        ("r", "reload"),
        Binding("left", "lane(-1)", priority=True),
        Binding("right", "lane(1)", priority=True),
    ]

    def __init__(
        self,
        root: Path,
        result: viewer.BoardView | viewer.CardView,
        *,
        include_all: bool = False,
    ) -> None:
        super().__init__()
        self.root = root
        self.result = result
        self.include_all = include_all
        self.kanban = False

    def compose(self) -> ComposeResult:
        yield Static(id="title", markup=False)
        yield Container(id="body")
        yield Static(id="keys", markup=False)

    async def on_mount(self) -> None:
        await self._display_result()

    def selection(self) -> int | None:
        """Return the local card ID, independent of its row or stage."""
        if "card" in self.result:
            return self.result["card"]["id"]
        if isinstance(self.focused, OptionList) and self.focused.highlighted_option:
            return int(self.focused.highlighted_option.id)
        if isinstance(self.focused, CardTable):
            return self.focused.cards[self.focused.cursor_row]["id"]
        return None

    async def _display_result(self, selected: int | None = None) -> None:
        body = self.query_one("#body")
        await body.remove_children()
        keys = "r Refresh   q Quit"
        if "card" in self.result:
            heading = f"Card #{self.selection()}   /   Details"
            keys = "Esc Back   ↑↓ Scroll   " + keys
            widget = _details(self.result)
            focus = widget
        else:
            cards = self.result["cards"]
            mode = "Kanban" if self.kanban else "Table"
            project = viewer.literal(self.result["project"]["name"])
            count = f"{len(cards)} {'total' if self.include_all else 'open'}"
            heading = f"{project}   /   {mode}   ·   {count}"
            if not cards:
                widget = Static("No matching cards", id="empty")
                focus = None
            elif self.kanban:
                widget = Kanban(list(_lanes(self.result, selected)), selected)
                focus = widget.active
            else:
                widget = focus = CardTable(cards, selected)
            keys = (
                "Enter Details   Tab Layout   "
                + ("←→ Stage   " if self.kanban else "")
                + keys
            )

        self.query_one("#title", Static).update(Text(heading))
        self.query_one("#keys", Static).update(keys)
        await body.mount(widget)
        if focus is not None:
            focus.focus()

    async def _load_result(self, number: int | None = None) -> None:
        try:
            result = viewer.read(self.root, number, include_all=self.include_all)
        except (ValueError, OSError, sqlite3.Error, OverflowError) as error:
            self.query_one("#keys", Static).update(
                Text("Read failed · " + viewer.literal(error))
            )
            return
        selected = self.selection()
        self.result = result
        await self._display_result(selected)

    async def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        await self._load_result(int(event.row_key.value))

    async def on_option_list_option_selected(
        self, event: OptionList.OptionSelected
    ) -> None:
        await self._load_result(int(event.option_id))

    async def action_layout(self) -> None:
        if "cards" in self.result:
            self.kanban = not self.kanban
            await self._display_result(self.selection())

    def action_lane(self, step: int) -> None:
        if isinstance(self.focused, OptionList):
            columns = list(self.query(OptionList))
            index = columns.index(self.focused) + step
            if 0 <= index < len(columns):
                self.query_one(Kanban).show_lane(columns[index])

    async def action_back(self) -> None:
        if "card" in self.result:
            await self._load_result()

    async def action_reload(self) -> None:
        await self._load_result(self.selection() if "card" in self.result else None)
