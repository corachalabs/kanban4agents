"""Interactive viewer. Only the interactive CLI path imports this module."""

import sqlite3

from rich.text import Text
from textual.app import App
from textual.binding import Binding
from textual.containers import Container, Horizontal, VerticalScroll
from textual.widgets import DataTable, OptionList, Static
from textual.widgets.option_list import Option

from .viewer import details, impediments, literal, read, stage


class CardTable(DataTable):
    """Keep local IDs visible even when the terminal is too narrow for columns."""

    def __init__(self, cards, selected):
        super().__init__(cursor_type="row", zebra_stripes=True)
        self.cards = cards
        self.selected = selected

    def on_resize(self, event):
        row = self.cursor_row
        if not self.row_count:
            row = next(
                (i for i, card in enumerate(self.cards) if card["id"] == self.selected),
                0,
            )
        self.clear(columns=True)
        width = event.size.width
        if width < 82:
            self.add_column("Cards by priority", width=max(1, width - 4))
        else:
            # Reserve space for column padding and the vertical scrollbar.
            remaining = width - 49
            blockers = remaining * 2 // 5
            for label, size in [
                ("ID", 6),
                ("Rank", 5),
                ("Title", remaining - blockers),
                ("Stage", 11),
                ("Owner", 13),
                ("Blockers", blockers),
            ]:
                self.add_column(label, width=size)
        for card in self.cards:
            number = f"#{card['id']}"
            owner = card["owner"] or "Unassigned"
            status = impediments(card)
            rank = card["priority"]
            title = card["title"]
            if width < 82:
                lines = [f"{number}  {rank}  {title}", f"{stage(card)} · {owner}"]
                if status:
                    lines.append(status)
                self.add_row(
                    Text("\n".join(map(literal, lines))),
                    key=str(card["id"]),
                    height=None,
                )
            else:
                fields = (number, rank, title, stage(card), owner, status or "—")
                self.add_row(
                    *(
                        Text(literal(s), no_wrap=True, overflow="ellipsis")
                        for s in fields
                    ),
                    key=str(card["id"]),
                )
        self.move_cursor(row=row, animate=False)


class Kanban(Horizontal):
    """Keep the selected column on screen, even on a one-column terminal."""

    def __init__(self, columns, selected):
        super().__init__(*columns)
        self.active = next(
            (lane for lane in columns if lane.highlighted_option.id == str(selected)),
            columns[0],
        )

    def show_lane(self, lane):
        self.active = lane
        visible = max(1, self.size.width // 27)
        start = self.children.index(lane) // visible * visible
        for i, column in enumerate(self.children):
            column.display = start <= i < start + visible
        lane.focus()

    def on_resize(self, event):
        self.show_lane(self.active)

    def on_descendant_focus(self, event):
        self.active = event.widget


def lanes(result, selected):
    """Group occupied stages, including stages saved under older workflows."""
    groups = {name: [] for name in result["project"]["stages"]}
    for card in result["cards"]:
        groups.setdefault(stage(card), []).append(card)
    if "Delivered" in groups:
        groups["Delivered"] = groups.pop("Delivered")
    for label, cards in groups.items():
        if not cards:
            continue
        options = []
        index = 0
        for card in cards:
            text = Text()
            text.append(f"#{card['id']}  {literal(card['priority'])}", style="bold")
            text.append("\n" + literal(card["title"]))
            text.append("\n" + literal(card["owner"] or "Unassigned"), style="italic")
            if blocked := impediments(card):
                text.append("\n" + literal(blocked), style="bold")
            if card["id"] == selected:
                index = len(options)
            options.append(Option(text, id=str(card["id"])))
        lane = OptionList(*options, markup=False)
        lane.border_title = Text(f"{literal(label)} · {len(cards)}")
        lane.highlighted = index
        yield lane


class Viewer(App):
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

    def __init__(self, root, result, include_all=False):
        super().__init__()
        self.root = root
        self.result = result
        self.include_all = include_all
        self.kanban = False

    def compose(self):
        yield Static(id="title", markup=False)
        yield Container(id="body")
        yield Static(id="keys", markup=False)

    async def on_mount(self):
        await self.display_result()

    def selection(self):
        if "card" in self.result:
            return self.result["card"]["id"]
        if isinstance(self.focused, OptionList) and self.focused.highlighted_option:
            return int(self.focused.highlighted_option.id)
        if isinstance(self.focused, CardTable):
            return self.focused.cards[self.focused.cursor_row]["id"]
        return None

    async def display_result(self, selected=None):
        body = self.query_one("#body")
        await body.remove_children()
        keys = "r Refresh   q Quit"
        if "card" in self.result:
            heading = f"Card #{self.selection()}   /   Details"
            keys = "Esc Back   ↑↓ Scroll   " + keys
            content = Text()
            for label, lines in details(self.result):
                content.append("\n" + label + "\n", style="bold cyan")
                for line in lines:
                    content.append(literal(line) + "\n")
            widget = VerticalScroll(Static(content), id="detail")
            focus = widget
        else:
            cards = self.result["cards"]
            mode = "Kanban" if self.kanban else "Table"
            project = literal(self.result["project"]["name"])
            count = f"{len(cards)} {'total' if self.include_all else 'open'}"
            heading = f"{project}   /   {mode}   ·   {count}"
            if not cards:
                widget = Static("No matching cards", id="empty")
                focus = None
            elif self.kanban:
                widget = Kanban(list(lanes(self.result, selected)), selected)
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

    async def load_result(self, number=None):
        try:
            result = read(self.root, number, self.include_all)
        except (ValueError, OSError, sqlite3.Error, OverflowError) as error:
            self.query_one("#keys", Static).update(
                Text("Read failed · " + literal(error))
            )
            return
        selected = self.selection()
        self.result = result
        await self.display_result(selected)

    async def on_data_table_row_selected(self, event):
        await self.load_result(int(event.row_key.value))

    async def on_option_list_option_selected(self, event):
        await self.load_result(int(event.option_id))

    async def action_layout(self):
        if "cards" in self.result:
            self.kanban = not self.kanban
            await self.display_result(self.selection())

    def action_lane(self, step):
        if isinstance(self.focused, OptionList):
            columns = list(self.query(OptionList))
            index = columns.index(self.focused) + step
            if 0 <= index < len(columns):
                self.query_one(Kanban).show_lane(columns[index])

    async def action_back(self):
        if "card" in self.result:
            await self.load_result()

    async def action_reload(self):
        await self.load_result(self.selection() if "card" in self.result else None)
