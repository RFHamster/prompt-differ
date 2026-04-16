#!/usr/bin/env python3
"""
diff_viewer.py — Side-by-side diff viewer TUI (like GitHub split view)

Usage:
    python diff_viewer.py                          # Browse Obsidian vault to pick prompts
    python diff_viewer.py --vault /path/to/vault   # Specify vault path
    python diff_viewer.py file_a.txt file_b.txt    # Direct file comparison

Diff Viewer Keys:
    n         — jump to next diff
    p         — jump to previous diff
    j / ↓     — scroll down
    k / ↑     — scroll up
    g         — go to top
    G         — go to bottom
    b         — back to browser (when browsing)
    q / Esc   — quit

Prompt Browser Keys:
    ↑ / ↓     — navigate list
    Enter     — select item
    Backspace — go back
    q / Esc   — quit
"""

import os
import sys
import re
import difflib
from pathlib import Path
from dataclasses import dataclass, field

from dotenv import load_dotenv

# Load .env from same dir as script, then from cwd
_script_dir = Path(__file__).resolve().parent
load_dotenv(_script_dir / ".env")
load_dotenv()  # also try cwd

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import (
    Static, Footer, Header, Label, ListItem, ListView, Rule,
)
from textual.scroll_view import ScrollView
from textual.reactive import reactive
from textual.strip import Strip
from textual.screen import Screen
from textual.message import Message
from textual import on, events


# ─── Obsidian Vault Discovery ─────────────────────────────────────────────────

def find_obsidian_vaults() -> list[Path]:
    """Auto-discover Obsidian vaults in common locations (WSL + Linux + Mac)."""
    candidates = []

    # WSL: Windows user dirs
    mnt_c = Path("/mnt/c/Users")
    if mnt_c.exists():
        for user_dir in mnt_c.iterdir():
            if user_dir.is_dir() and not user_dir.name.startswith(("Public", "Default", "All")):
                candidates.extend([
                    user_dir / "Documents",
                    user_dir / "OneDrive" / "Documents",
                    user_dir / "OneDrive",
                    user_dir / "Desktop",
                    user_dir,
                ])

    # Also check other drives
    for drive in ["d", "e", "f"]:
        dp = Path(f"/mnt/{drive}")
        if dp.exists():
            candidates.append(dp)

    # Linux / Mac native
    home = Path.home()
    candidates.extend([
        home / "Documents",
        home / "OneDrive" / "Documents",
        home / "Desktop",
        home,
    ])

    # Mac specific
    candidates.append(home / "Library" / "Mobile Documents" / "iCloud~md~obsidian" / "Documents")

    vaults = []
    seen = set()

    for base in candidates:
        if not base.exists():
            continue
        for depth_pattern in ["*/.obsidian", "*/*/.obsidian", "*/*/*/.obsidian"]:
            for obsidian_dir in base.glob(depth_pattern):
                vault = obsidian_dir.parent.resolve()
                if vault not in seen:
                    seen.add(vault)
                    vaults.append(vault)

    return sorted(vaults, key=lambda p: p.name.lower())


def find_prompt_projects(vault: Path) -> list[dict]:
    """Find projects that have a 'prompts' folder with .md files."""
    projects = []
    seen = set()

    for prompts_dir in sorted(vault.rglob("prompts")):
        if not prompts_dir.is_dir():
            continue
        parts = prompts_dir.relative_to(vault).parts
        if any(p.startswith(".") for p in parts):
            continue

        prompt_files = sorted(
            [f for f in prompts_dir.iterdir() if f.is_file() and f.suffix == ".md"],
            key=lambda f: _version_sort_key(f.name),
        )
        if not prompt_files:
            continue

        project_dir = prompts_dir.parent
        key = str(project_dir)
        if key in seen:
            continue
        seen.add(key)

        rel = project_dir.relative_to(vault)
        projects.append({
            "name": project_dir.name,
            "path": project_dir,
            "rel": str(rel),
            "prompts_dir": prompts_dir,
            "prompt_files": prompt_files,
            "count": len(prompt_files),
        })

    return projects


def _version_sort_key(name: str):
    """Sort prompt-v1.md, prompt-v2.md, ..., prompt-v10.md correctly."""
    nums = re.findall(r'\d+', name)
    if nums:
        return (name.rsplit("v", 1)[0] if "v" in name else name, int(nums[-1]))
    return (name, 0)


# ─── Diff Engine ──────────────────────────────────────────────────────────────

@dataclass
class DiffLine:
    line_no: int | None
    content: str
    tag: str
    words: list[tuple[str, str]] | None = None


@dataclass
class DiffHunk:
    start_left: int
    start_right: int
    size: int


def compute_diff(text_a: str, text_b: str) -> tuple[list[DiffLine], list[DiffLine], list[DiffHunk]]:
    lines_a = text_a.splitlines()
    lines_b = text_b.splitlines()
    matcher = difflib.SequenceMatcher(None, lines_a, lines_b)

    left: list[DiffLine] = []
    right: list[DiffLine] = []
    hunks: list[DiffHunk] = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for i, j in zip(range(i1, i2), range(j1, j2)):
                left.append(DiffLine(i + 1, lines_a[i], "equal"))
                right.append(DiffLine(j + 1, lines_b[j], "equal"))

        elif tag == "replace":
            hunk_start = len(left)
            size_a, size_b = i2 - i1, j2 - j1
            max_size = max(size_a, size_b)
            for k in range(max_size):
                if k < size_a and k < size_b:
                    wl, wr = _word_diff(lines_a[i1 + k], lines_b[j1 + k])
                    left.append(DiffLine(i1 + k + 1, lines_a[i1 + k], "replace", wl))
                    right.append(DiffLine(j1 + k + 1, lines_b[j1 + k], "replace", wr))
                elif k < size_a:
                    left.append(DiffLine(i1 + k + 1, lines_a[i1 + k], "delete"))
                    right.append(DiffLine(None, "", "blank"))
                else:
                    left.append(DiffLine(None, "", "blank"))
                    right.append(DiffLine(j1 + k + 1, lines_b[j1 + k], "insert"))
            hunks.append(DiffHunk(hunk_start, hunk_start, max_size))

        elif tag == "delete":
            hunk_start = len(left)
            for i in range(i1, i2):
                left.append(DiffLine(i + 1, lines_a[i], "delete"))
                right.append(DiffLine(None, "", "blank"))
            hunks.append(DiffHunk(hunk_start, hunk_start, i2 - i1))

        elif tag == "insert":
            hunk_start = len(left)
            for j in range(j1, j2):
                left.append(DiffLine(None, "", "blank"))
                right.append(DiffLine(j + 1, lines_b[j], "insert"))
            hunks.append(DiffHunk(hunk_start, hunk_start, j2 - j1))

    return left, right, hunks


def _word_diff(line_a: str, line_b: str):
    split = re.compile(r'(\S+|\s+)')
    words_a = split.findall(line_a)
    words_b = split.findall(line_b)
    sm = difflib.SequenceMatcher(None, words_a, words_b)
    result_a, result_b = [], []

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            result_a.extend((w, "equal") for w in words_a[i1:i2])
            result_b.extend((w, "equal") for w in words_b[j1:j2])
        elif tag == "replace":
            result_a.extend((w, "delete") for w in words_a[i1:i2])
            result_b.extend((w, "insert") for w in words_b[j1:j2])
        elif tag == "delete":
            result_a.extend((w, "delete") for w in words_a[i1:i2])
        elif tag == "insert":
            result_b.extend((w, "insert") for w in words_b[j1:j2])

    return result_a, result_b


# ─── Rendering ────────────────────────────────────────────────────────────────

GUTTER_WIDTH = 5
STYLES = {
    "equal":       {"bg": "",        "fg": "white"},
    "delete":      {"bg": "#3c1618", "fg": "#ff8a8a"},
    "insert":      {"bg": "#133820", "fg": "#7cdb8a"},
    "replace":     {"bg": "#2a2000", "fg": "#e8d44d"},
    "blank":       {"bg": "#1a1a2e", "fg": "#555555"},
    "word_delete": {"bg": "#6b1d1d", "fg": "#ffcccc"},
    "word_insert": {"bg": "#1a5c2e", "fg": "#ccffcc"},
}


def render_line(diff_line: DiffLine, width: int) -> Text:
    tag = diff_line.tag
    style = STYLES.get(tag, STYLES["equal"])
    bg, fg = style["bg"], style["fg"]

    gutter = f"{diff_line.line_no:>{GUTTER_WIDTH - 1}} " if diff_line.line_no else " " * GUTTER_WIDTH
    base_style = f"{fg} on {bg}" if bg else fg
    gutter_style = f"dim {fg} on {bg}" if bg else f"dim {fg}"

    text = Text()
    text.append(gutter, style=gutter_style)
    cw = max(width - GUTTER_WIDTH, 1)

    if diff_line.words and tag == "replace":
        rendered = Text()
        for word, wtag in diff_line.words:
            if wtag in ("delete", "insert"):
                ws = STYLES[f"word_{wtag}"]
                rendered.append(word, style=f"{ws['fg']} on {ws['bg']}")
            else:
                rendered.append(word, style=base_style)
        rendered.pad_right(cw)
        rendered.truncate(cw)
        text.append_text(rendered)
    elif tag == "blank":
        text.append("░" * cw, style=f"{STYLES['blank']['fg']} on {STYLES['blank']['bg']}")
    else:
        text.append(diff_line.content.ljust(cw)[:cw], style=base_style)

    return text


# ─── TUI: Diff Panels ────────────────────────────────────────────────────────

class DiffPanel(ScrollView):
    DEFAULT_CSS = "DiffPanel { border: none; scrollbar-size: 1 1; }"

    BINDINGS = [
        Binding("j",    "kb_down",   show=False),
        Binding("down", "kb_down",   show=False),
        Binding("k",    "kb_up",     show=False),
        Binding("up",   "kb_up",     show=False),
        Binding("g",    "kb_top",    show=False),
        Binding("G",    "kb_bottom", show=False),
    ]

    class ScrollRequest(Message):
        def __init__(self, panel: "DiffPanel", step: int) -> None:
            """step: positive = down, negative = up, None = top, 'bottom' = bottom"""
            super().__init__()
            self.panel = panel
            self.step = step  # lines to move; MAX_INT = bottom, MIN_INT = top

    def __init__(self, lines: list[DiffLine], **kwargs):
        super().__init__(**kwargs)
        self.diff_lines = lines
        self._content_width = max(
            (len(l.content) for l in lines if l.content), default=0
        ) + GUTTER_WIDTH + 4

    def render_line(self, y: int) -> Strip:
        idx = int(self.scroll_offset.y) + y
        if idx < 0 or idx >= len(self.diff_lines):
            return Strip.blank(self.size.width)
        vw = max(self.size.width, self._content_width)
        segments = list(render_line(self.diff_lines[idx], vw).render(self.app.console))
        strip = Strip(segments, vw)
        x = int(self.scroll_offset.x)
        return strip.crop(x, x + self.size.width)

    @property
    def virtual_size(self):
        from textual.geometry import Size
        return Size(max(self.size.width, self._content_width), len(self.diff_lines))

    def _post_scroll(self, step: int) -> None:
        self.post_message(self.ScrollRequest(self, step))

    def on_mouse_scroll_down(self, event: events.MouseScrollDown) -> None:
        event.stop()
        event.prevent_default()
        self._post_scroll(3)

    def on_mouse_scroll_up(self, event: events.MouseScrollUp) -> None:
        event.stop()
        event.prevent_default()
        self._post_scroll(-3)

    def action_kb_down(self)   : self._post_scroll(3)
    def action_kb_up(self)     : self._post_scroll(-3)
    def action_kb_top(self)    : self._post_scroll(-999999)
    def action_kb_bottom(self) : self._post_scroll(999999)


class DiffHeader(Static):
    DEFAULT_CSS = "DiffHeader { height: 1; background: #333344; color: #ccccdd; text-align: center; text-style: bold; }"


class HunkIndicator(Static):
    DEFAULT_CSS = "HunkIndicator { height: 1; background: #222233; color: #8888aa; text-align: center; dock: bottom; }"


# ─── TUI: Prompt Browser Screen ──────────────────────────────────────────────

class PromptBrowserScreen(Screen):
    """Interactive browser to pick two prompts from Obsidian vault."""

    BINDINGS = [
        Binding("escape", "quit_browser", "Quit"),
        Binding("q", "quit_browser", "Quit"),
        Binding("backspace", "go_back", "Back"),
    ]

    CSS = """
    PromptBrowserScreen {
        background: #0d0d1a;
    }
    #browser-list {
        height: 1fr;
        border: round #333355;
        margin: 1 2;
        background: #111122;
    }
    #browser-list > ListItem {
        padding: 0 2;
        height: auto;
    }
    #browser-list > ListItem > Label {
        width: 100%;
    }
    #status-bar {
        height: 1;
        background: #222233;
        color: #8888aa;
        text-align: center;
        dock: bottom;
    }
    """

    class PromptsPicked(Message):
        def __init__(self, path_a: Path, path_b: Path):
            super().__init__()
            self.path_a = path_a
            self.path_b = path_b

    def __init__(self, vault_path: Path | None = None):
        super().__init__()
        self.vault_path = vault_path
        self.state = "vault"
        self.vaults: list[Path] = []
        self.projects: list[dict] = []
        self.current_project: dict | None = None
        self.picked_a: Path | None = None

    def compose(self) -> ComposeResult:
        yield Header()
        yield Label("", id="browse-title")
        yield Label("", id="browse-subtitle")
        yield ListView(id="browser-list")
        yield Static("", id="status-bar")
        yield Footer()

    def on_mount(self) -> None:
        self.app.title = "Prompt Diff Browser"

        # Style the labels
        title = self.query_one("#browse-title", Label)
        title.styles.padding = (1, 2, 0, 2)
        title.styles.color = "#aaaacc"
        title.styles.text_style = "bold"

        sub = self.query_one("#browse-subtitle", Label)
        sub.styles.padding = (0, 2, 1, 2)
        sub.styles.color = "#666688"

        if self.vault_path:
            self.vaults = [self.vault_path]
            self._enter_vault(self.vault_path)
        else:
            self.vaults = find_obsidian_vaults()
            if len(self.vaults) == 0:
                self._show_no_vaults()
            elif len(self.vaults) == 1:
                self._enter_vault(self.vaults[0])
            else:
                self._show_vault_list()

    def _show_no_vaults(self) -> None:
        self.query_one("#browse-title", Label).update("❌ Nenhum vault Obsidian encontrado")
        self.query_one("#browse-subtitle", Label).update(
            "Use: python diff_viewer.py --vault /caminho/do/vault"
        )

    def _show_vault_list(self) -> None:
        self.state = "vault"
        self.query_one("#browse-title", Label).update("📂 Escolha o Vault")
        self.query_one("#browse-subtitle", Label).update(f"{len(self.vaults)} vault(s) encontrado(s)")
        lv = self.query_one("#browser-list", ListView)
        lv.clear()
        for v in self.vaults:
            item = ListItem(Label(f"📁  {v.name}    [dim]{v}[/]"))
            item._vault_path = v
            lv.append(item)
        self._update_status()

    def _enter_vault(self, vault: Path) -> None:
        self.vault_path = vault
        self.projects = find_prompt_projects(vault)
        if not self.projects:
            self.query_one("#browse-title", Label).update(f"📂 {vault.name}")
            self.query_one("#browse-subtitle", Label).update("Nenhum projeto com pasta 'prompts' encontrado")
            lv = self.query_one("#browser-list", ListView)
            lv.clear()
            return
        self._show_project_list()

    def _show_project_list(self) -> None:
        self.state = "project"
        self.query_one("#browse-title", Label).update(f"📂 {self.vault_path.name}")
        self.query_one("#browse-subtitle", Label).update(f"{len(self.projects)} projeto(s) com prompts")
        lv = self.query_one("#browser-list", ListView)
        lv.clear()
        for proj in self.projects:
            item = ListItem(
                Label(f"📁  {proj['name']}    [dim]{proj['count']} prompt(s)  ·  {proj['rel']}[/]")
            )
            item._project = proj
            lv.append(item)
        self._update_status()

    def _show_prompt_list(self, label: str) -> None:
        proj = self.current_project
        self.query_one("#browse-title", Label).update(f"📁 {proj['name']}  →  {label}")
        self.query_one("#browse-subtitle", Label).update(
            f"{proj['count']} prompt(s) em {proj['prompts_dir'].name}/"
        )
        lv = self.query_one("#browser-list", ListView)
        lv.clear()
        for f in proj["prompt_files"]:
            size = f.stat().st_size
            size_str = f"{size / 1024:.1f} KB" if size > 1024 else f"{size} B"
            item = ListItem(Label(f"📝  {f.name}    [dim]{size_str}[/]"))
            item._file_path = f
            lv.append(item)
        self._update_status()

    def _update_status(self) -> None:
        parts = []
        if self.state == "vault":
            parts.append("[Enter] selecionar")
        elif self.state == "project":
            parts.append("[Enter] abrir projeto")
            if len(self.vaults) > 1:
                parts.append("[Backspace] voltar")
        elif self.state == "pick_a":
            parts.append("[Enter] selecionar prompt A (antes)")
            parts.append("[Backspace] voltar")
        elif self.state == "pick_b":
            parts.append(f"✅ A: {self.picked_a.name}")
            parts.append("[Enter] selecionar prompt B (depois)")
            parts.append("[Backspace] voltar")
        parts.append("[q] sair")
        self.query_one("#status-bar", Static).update("  │  ".join(parts))

    @on(ListView.Selected, "#browser-list")
    def on_item_selected(self, event: ListView.Selected) -> None:
        item = event.item

        if self.state == "vault":
            vault = getattr(item, "_vault_path", None)
            if vault:
                self._enter_vault(vault)

        elif self.state == "project":
            proj = getattr(item, "_project", None)
            if proj:
                self.current_project = proj
                self.state = "pick_a"
                self._show_prompt_list("Escolha prompt A (antes)")

        elif self.state == "pick_a":
            fp = getattr(item, "_file_path", None)
            if fp:
                self.picked_a = fp
                self.state = "pick_b"
                self._show_prompt_list("Escolha prompt B (depois)")

        elif self.state == "pick_b":
            fp = getattr(item, "_file_path", None)
            if fp and self.picked_a:
                self.post_message(self.PromptsPicked(self.picked_a, fp))

    def action_go_back(self) -> None:
        if self.state == "pick_b":
            self.state = "pick_a"
            self.picked_a = None
            self._show_prompt_list("Escolha prompt A (antes)")
        elif self.state == "pick_a":
            self._show_project_list()
        elif self.state == "project" and len(self.vaults) > 1:
            self._show_vault_list()

    def action_quit_browser(self) -> None:
        self.app.exit()


# ─── TUI: Diff Viewer Screen ─────────────────────────────────────────────────

class SyncLockButton(Static):
    DEFAULT_CSS = """
    SyncLockButton {
        height: 1;
        width: auto;
        padding: 0 2;
        background: #1a5c2e;
        color: #ccffcc;
        text-style: bold;
    }
    SyncLockButton.unlocked {
        background: #3c1618;
        color: #ff8a8a;
    }
    """

    locked: reactive[bool] = reactive(True)

    def render(self) -> str:
        return "🔒 sync" if self.locked else "🔓 livre"

    def watch_locked(self, value: bool) -> None:
        self.set_class(not value, "unlocked")

    def on_click(self) -> None:
        self.locked = not self.locked


class DiffViewerScreen(Screen):
    BINDINGS = [
        Binding("q", "quit_screen", "Quit"),
        Binding("escape", "quit_screen", "Quit"),
        Binding("n", "next_hunk", "Next diff"),
        Binding("p", "prev_hunk", "Prev diff"),
        Binding("s", "toggle_sync", "Sync"),
        Binding("backspace", "go_back", "Back"),
    ]

    CSS = """
    DiffViewerScreen { background: #0d0d1a; }
    #diff-main { height: 1fr; }
    #left-col, #right-col { width: 1fr; }
    #separator { width: 1; background: #444466; }
    #toolbar {
        height: 1;
        background: #111122;
        align: right middle;
    }
    """

    current_hunk = reactive(-1)

    def __init__(self, text_a: str, text_b: str, name_a: str, name_b: str, allow_back: bool = False):
        super().__init__()
        self.text_a = text_a
        self.text_b = text_b
        self.name_a = name_a
        self.name_b = name_b
        self.allow_back = allow_back
        self.left_lines, self.right_lines, self.hunks = compute_diff(text_a, text_b)

    def compose(self) -> ComposeResult:
        adds = sum(1 for l in self.right_lines if l.tag in ("insert", "replace"))
        dels = sum(1 for l in self.left_lines if l.tag in ("delete", "replace"))

        yield Header()
        with Horizontal(id="toolbar"):
            yield SyncLockButton(id="sync-btn")
        with Horizontal(id="diff-main"):
            with Vertical(id="left-col"):
                yield DiffHeader(f"  ─ {self.name_a}  [red](-{dels})[/]")
                yield DiffPanel(self.left_lines, id="panel-left")
            yield Static("│", id="separator")
            with Vertical(id="right-col"):
                yield DiffHeader(f"  + {self.name_b}  [green](+{adds})[/]")
                yield DiffPanel(self.right_lines, id="panel-right")
        yield HunkIndicator(self._hunk_text(), id="hunk-indicator")
        yield Footer()

    def on_mount(self) -> None:
        self.app.title = "Diff Viewer"
        changes = len(self.hunks)
        self.app.sub_title = f"{changes} diferença{'s' if changes != 1 else ''}"
        left = self.query_one("#panel-left", DiffPanel)
        right = self.query_one("#panel-right", DiffPanel)
        self._syncing_x = False

        def sync_x_left(old, new):
            if not self._syncing_x and self._sync_locked and old.x != new.x:
                self._syncing_x = True
                right.scroll_to(x=new.x, animate=False)
                self._syncing_x = False

        def sync_x_right(old, new):
            if not self._syncing_x and self._sync_locked and old.x != new.x:
                self._syncing_x = True
                left.scroll_to(x=new.x, animate=False)
                self._syncing_x = False

        self.watch(left, "scroll_offset", sync_x_left)
        self.watch(right, "scroll_offset", sync_x_right)

    @property
    def _sync_locked(self) -> bool:
        return self.query_one("#sync-btn", SyncLockButton).locked

    def _hunk_text(self) -> str:
        back = "  [b] voltar  │" if self.allow_back else ""
        if not self.hunks:
            return f"  ✓ Arquivos idênticos  │{back}  [q] sair"
        if self.current_hunk < 0:
            return f"  {len(self.hunks)} diferenças  │  [n] próx  [p] ant  │{back}  [q] sair"
        return f"  Diff {self.current_hunk + 1}/{len(self.hunks)}  │  [n] próx  [p] ant  │{back}  [q] sair"

    def _jump_to_hunk(self, index: int) -> None:
        if not self.hunks:
            return
        self.current_hunk = index % len(self.hunks)
        hunk = self.hunks[self.current_hunk]
        left = self.query_one("#panel-left", DiffPanel)
        right = self.query_one("#panel-right", DiffPanel)
        target_y = max(0, hunk.start_left - left.size.height // 3)
        left.scroll_to(y=target_y, animate=True)
        right.scroll_to(y=target_y, animate=True)
        self.query_one("#hunk-indicator", HunkIndicator).update(self._hunk_text())

    def _both_panels(self):
        return (
            self.query_one("#panel-left", DiffPanel),
            self.query_one("#panel-right", DiffPanel),
        )

    def on_diff_panel_scroll_request(self, event: DiffPanel.ScrollRequest) -> None:
        left, right = self._both_panels()
        panels = [left, right] if self._sync_locked else [event.panel]
        for p in panels:
            new_y = max(0, min(p.scroll_offset.y + event.step, len(p.diff_lines)))
            p.scroll_to(y=new_y, animate=False)

    def on_mouse_scroll_down(self, event: events.MouseScrollDown) -> None:
        # mouse fora dos painéis (ex: toolbar)
        event.stop()
        left, right = self._both_panels()
        for p in [left, right]:
            p.scroll_to(y=max(0, p.scroll_offset.y + 3), animate=False)

    def on_mouse_scroll_up(self, event: events.MouseScrollUp) -> None:
        event.stop()
        left, right = self._both_panels()
        for p in [left, right]:
            p.scroll_to(y=max(0, p.scroll_offset.y - 3), animate=False)

    def action_toggle_sync(self) -> None:
        btn = self.query_one("#sync-btn", SyncLockButton)
        btn.locked = not btn.locked

    def action_next_hunk(self) -> None:
        self._jump_to_hunk(self.current_hunk + 1)

    def action_prev_hunk(self) -> None:
        self._jump_to_hunk(self.current_hunk - 1)

    def action_go_back(self) -> None:
        if self.allow_back:
            self.app.pop_screen()

    def action_quit_screen(self) -> None:
        self.app.exit()


# ─── Main App ─────────────────────────────────────────────────────────────────

class DiffApp(App):
    CSS = "Screen { background: #0d0d1a; }"

    def __init__(
        self,
        mode: str = "browse",
        vault_path: Path | None = None,
        text_a: str = "",
        text_b: str = "",
        name_a: str = "",
        name_b: str = "",
    ):
        super().__init__()
        self.mode = mode
        self.vault_path = vault_path
        self._text_a = text_a
        self._text_b = text_b
        self._name_a = name_a
        self._name_b = name_b

    def on_mount(self) -> None:
        if self.mode == "direct":
            self.push_screen(
                DiffViewerScreen(self._text_a, self._text_b, self._name_a, self._name_b)
            )
        else:
            self.push_screen(PromptBrowserScreen(self.vault_path))

    @on(PromptBrowserScreen.PromptsPicked)
    def on_prompts_picked(self, event: PromptBrowserScreen.PromptsPicked) -> None:
        text_a = event.path_a.read_text(encoding="utf-8", errors="replace")
        text_b = event.path_b.read_text(encoding="utf-8", errors="replace")
        self.push_screen(
            DiffViewerScreen(text_a, text_b, event.path_a.name, event.path_b.name, allow_back=True)
        )


# ─── CLI ──────────────────────────────────────────────────────────────────────

def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="Side-by-side diff viewer with Obsidian prompt browser",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("files", nargs="*", help="Two files to compare directly")
    parser.add_argument("--vault", "-v", type=str, help="Path to Obsidian vault")
    args = parser.parse_args()

    if len(args.files) >= 2:
        # Direct mode: compare two files
        path_a, path_b = args.files[0], args.files[1]

        if path_a == "-":
            text_a, name_a = sys.stdin.read(), "<stdin>"
        else:
            p = Path(path_a)
            if not p.exists():
                print(f"Erro: arquivo não encontrado: {path_a}")
                sys.exit(1)
            text_a, name_a = p.read_text(encoding="utf-8", errors="replace"), p.name

        if path_b == "-":
            text_b, name_b = sys.stdin.read(), "<stdin>"
        else:
            p = Path(path_b)
            if not p.exists():
                print(f"Erro: arquivo não encontrado: {path_b}")
                sys.exit(1)
            text_b, name_b = p.read_text(encoding="utf-8", errors="replace"), p.name

        app = DiffApp(mode="direct", text_a=text_a, text_b=text_b, name_a=name_a, name_b=name_b)

    else:
        # Browse mode: navigate Obsidian vault
        # Priority: --vault flag > OBSIDIAN_VAULT env var > auto-discovery
        vault_str = args.vault or os.environ.get("OBSIDIAN_VAULT")
        vault = Path(vault_str) if vault_str else None
        if vault and not vault.exists():
            print(f"Erro: vault não encontrado: {vault}")
            print("Verifique a variável OBSIDIAN_VAULT no .env ou passe --vault")
            sys.exit(1)
        app = DiffApp(mode="browse", vault_path=vault)

    app.run()


if __name__ == "__main__":
    main()
    