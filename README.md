# prompt-differ

Side-by-side diff viewer for prompts in the terminal — GitHub split view style, with an integrated Obsidian vault browser.

![TUI](https://img.shields.io/badge/TUI-Textual-blue) ![Python](https://img.shields.io/badge/Python-3.11+-green)

## Installation

```bash
python -m venv .venv

# Windows
.venv\Scripts\activate

# WSL / Linux / Mac
source .venv/bin/activate

pip install -r requirements.txt
```

## Usage

### Browse mode (recommended)

```bash
python diff_viewer.py
```

Launches the Obsidian vault browser. Navigate to a project, pick **prompt A** (before) and **prompt B** (after), and the diff opens automatically.

### Direct mode

```bash
python diff_viewer.py file_a.md file_b.md
```

Compares two files directly, skipping the browser.

### Specify vault path

```bash
# via flag
python diff_viewer.py --vault /path/to/vault

# via .env
OBSIDIAN_VAULT=/path/to/vault
```

Flag takes priority over `.env`, which takes priority over auto-discovery.

If no vault is configured, the tool tries to find one automatically in common locations (WSL, Linux, Mac).

---

## Obsidian vault structure

The browser looks for any folder named `prompts/` that contains `.md` files. It can be nested at any depth inside the vault.

```
MyVault/
└── projects/
    ├── my-agent-1/
    │   └── prompts/
    │       ├── system-v1.md
    │       ├── system-v2.md
    │       └── system-v3.md
    ├── my-agent-2/
    │   └── prompts/
    │       ├── prompt-v1.md
    │       └── prompt-v2.md
    └── my-agent-3/
        └── nested/
            └── project/
                └── prompts/
                    └── prompt-v1.md
```

**Rules:**
- The folder must be named exactly `prompts`
- Only `.md` files inside it are listed
- Files are sorted by version number (`v1`, `v2`, ... `v10` sorts correctly)
- Hidden folders (starting with `.`) are ignored

---

## Keybindings

### Browser

| Key           | Action              |
|---------------|---------------------|
| `↑` `↓`      | Navigate list       |
| `Enter`       | Select item         |
| `Backspace`   | Go back             |
| `q` `Esc`     | Quit                |

### Diff viewer

| Key           | Action                        |
|---------------|-------------------------------|
| `↑` `↓` `j` `k` | Scroll up / down          |
| `g`           | Go to top                     |
| `G`           | Go to bottom                  |
| `n`           | Jump to next diff             |
| `p`           | Jump to previous diff         |
| `s`           | Toggle scroll sync lock       |
| `Backspace`   | Back to browser               |
| `q` `Esc`     | Quit                          |

### Scroll sync lock

The **🔒 sync** button (top-right) controls whether both panels scroll together.

| State      | Behavior                                      |
|------------|-----------------------------------------------|
| 🔒 sync   | Mouse and keyboard scroll both panels together |
| 🔓 livre  | Each panel scrolls independently               |

Toggle with `s` or click the button.

---

## Desktop shortcut (Windows)

### 1. Update the project path

Before running anything, open `pdiff.bat` and `create_shortcut.ps1` and replace `C:\Workspace\prompt-differ` with the actual path where you cloned the project.

`pdiff.bat`:
```bat
"C:\YOUR\PATH\prompt-differ\.venv\Scripts\python.exe" "C:\YOUR\PATH\prompt-differ\diff_viewer.py" %*
```

`create_shortcut.ps1`:
```powershell
$projectDir = "C:\YOUR\PATH\prompt-differ"
```

### 2. Generate the icon

```powershell
pip install pillow
python make_icon.py
```

This creates `icon.ico` in the project folder.

### 3. Create the shortcut

```powershell
.\create_shortcut.ps1
```

A **Prompt Differ** shortcut appears on the Desktop with the custom icon. Right-click it to pin to taskbar or Start menu.

---

## Color reference

| Color                  | Meaning                          |
|------------------------|----------------------------------|
| Red background         | Removed line                     |
| Green background       | Added line                       |
| Yellow background      | Modified line                    |
| Red (bright)           | Removed word within a line       |
| Green (bright)         | Added word within a line         |
| Gray (`░░░`)           | Empty side (no matching line)    |
