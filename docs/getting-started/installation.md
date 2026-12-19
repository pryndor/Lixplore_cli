# Installation

Lixplore needs **Python 3.9 or newer** (`python3 --version`). Every method below installs three commands: `lixplore`, `lixplore-alerts` and `lixplore-bot`.

## Choose a method

### pipx (recommended, any system)

pipx installs Lixplore in its own environment, so it never conflicts with other Python packages.

```bash
# Install pipx first if needed
#   Arch: sudo pacman -S python-pipx    Debian/Ubuntu: sudo apt install pipx
#   Fedora: sudo dnf install pipx       macOS: brew install pipx
pipx install lixplore-cli               # core
pipx install "lixplore-cli[tui]"        # + full-screen TUI (Textual) and Rich TUI
pipx install "lixplore-cli[all]"        # + TUI + Anthropic SDK for AI
pipx ensurepath                         # once, if 'lixplore' is not found
```

### Homebrew (macOS and Linux)

```bash
brew install pryndor/lixplore/lixplore-cli
```

Includes the TUIs.

### Arch Linux (AUR)

```bash
yay -S lixplore-cli          # or paru -S lixplore-cli
```

Includes the TUIs and the Anthropic SDK.

### Debian and Ubuntu (.deb)

Download `lixplore-cli_<version>-1_all.deb` from the [latest release](https://github.com/pryndor/Lixplore_cli/releases/latest), then:

```bash
sudo apt install ./lixplore-cli_*_all.deb
```

Tested on Debian 12 and 13 and Ubuntu 22.04 and 24.04. `python3-rich` is installed as a recommendation; install `python3-textual` (version 4 or newer, where available) for the full-screen TUI.

### Windows

```powershell
py -m pip install --user pipx
py -m pipx ensurepath          # then open a new terminal
pipx install "lixplore-cli[tui]"
```

Use Windows Terminal for the best TUI (colours, arrow keys, mouse). Everything also works in PowerShell and cmd.

### pip in a virtual environment

```bash
python3 -m venv ~/.venvs/lixplore
source ~/.venvs/lixplore/bin/activate     # Windows: %USERPROFILE%\.venvs\lixplore\Scripts\activate
pip install "lixplore-cli[tui]"
```

On Debian, Ubuntu, Arch and Homebrew Python, a plain `pip install` outside a virtual environment is refused (PEP 668). Use pipx or a venv.

### From source

```bash
git clone https://github.com/pryndor/Lixplore_cli.git
cd Lixplore_cli
python3 -m venv venv && source venv/bin/activate
pip install -e ".[tui,dev]"
python -m pytest tests -q
```

## Optional extras

| Extra | Adds | Needed for |
|---|---|---|
| `[tui]` | `rich`, `textual` | `lixplore --tui`, `-i` |
| `[ai]` | `anthropic` | AI with Anthropic models (other AI providers need nothing extra) |
| `[all]` | both | |

`keyring` is used, when installed, to store AI keys in the system keyring.

## Check the installation

```bash
lixplore --version
lixplore --check-tui                      # which TUI will open, and how to fix it
lixplore -P -q "aspirin" -m 3             # a real search
lixplore --install-man                    # pip/pipx only: install the man pages
man lixplore
```

## Update and uninstall

```bash
lixplore --update check       # is a newer version out?
lixplore --update             # update with the tool you installed it with
```

| Installed with | Uninstall |
|---|---|
| pipx | `pipx uninstall lixplore-cli` |
| Homebrew | `brew uninstall lixplore-cli` |
| AUR | `sudo pacman -R lixplore-cli` |
| .deb | `sudo apt remove lixplore-cli` |
| pip | `pip uninstall lixplore-cli` |

Your annotations, history and settings stay in your home folder (see [Home](../index.md#where-files-go)).

## Troubleshooting

**`lixplore: command not found`**
: Run `pipx ensurepath` and open a new terminal. With pip `--user`, add `~/.local/bin` (Linux), `~/Library/Python/3.x/bin` (macOS) or `%APPDATA%\Python\Python3x\Scripts` (Windows) to `PATH`.

**`error: externally-managed-environment`**
: Your system Python is managed by the OS. Use pipx or a virtual environment (above).

**`lixplore --tui` opens the simpler Rich TUI**
: Textual 4 or newer is missing. Run `lixplore --check-tui`; it prints the exact fix for how you installed Lixplore.

**Strange characters on Windows**
: Use Windows Terminal, or run `chcp 65001` first. Lixplore writes UTF-8 and replaces characters the console cannot show.

**PubMed says "too many requests"**
: Add your email and a free NCBI API key: `PUBMED_EMAIL` and `PUBMED_API_KEY` environment variables, or `~/.lixplore/config.json` with `{"pubmed": {"email": "...", "api_key": "..."}}`.
