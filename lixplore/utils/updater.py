#!/usr/bin/env python3
"""
Self-update for Lixplore: `lixplore --update [check|yes]`.

Finds the latest release on PyPI, works out how this copy was installed
(pip, pipx, Homebrew, AUR, .deb or a source checkout) and upgrades it with
that channel's own tool, so files are never replaced behind a package
manager's back.

Nothing here runs unless the user asks: Lixplore never checks for updates
on its own.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
from typing import List, NamedTuple, Optional, Tuple

import requests

from lixplore import __version__

PACKAGE = "lixplore-cli"
PYPI_URL = f"https://pypi.org/pypi/{PACKAGE}/json"
GITHUB_REPO = "pryndor/Lixplore_cli"
RELEASES_URL = f"https://github.com/{GITHUB_REPO}/releases"
CHANGELOG_URL = f"https://github.com/{GITHUB_REPO}/blob/main/CHANGELOG.md"
HOMEBREW_FORMULA = "pryndor/lixplore/lixplore-cli"
USER_AGENT = f"lixplore/{__version__} (+https://github.com/{GITHUB_REPO})"

# Exit statuses of `--update check`, for scripts
EXIT_UP_TO_DATE = 0
EXIT_ERROR = 1
EXIT_UPDATE_AVAILABLE = 2


class InstallMethod(NamedTuple):
    name: str                 # pip, pipx, homebrew, aur, deb, source, system
    label: str                # shown to the user
    command: List[str]        # upgrade command ([] = none we can run)
    note: str = ""            # extra advice


# ---------------------------------------------------------------- versions

def parse_version(version: str) -> Tuple:
    """'1.2.10' -> (1, 2, 10); pre-releases ('1.3.0rc1') sort before the release."""
    match = re.match(r"v?(\d+(?:\.\d+)*)(.*)", str(version).strip())
    if not match:
        return (0,)
    numbers = tuple(int(n) for n in match.group(1).split("."))
    numbers += (0,) * (3 - len(numbers))
    # A suffix such as "rc1" or "dev0" marks a pre-release
    return numbers + ((0,) if match.group(2) else (1,))


def is_newer(latest: str, current: str) -> bool:
    return parse_version(latest) > parse_version(current)


def latest_release(timeout: int = 10) -> str:
    """Latest stable version on PyPI. Raises RuntimeError when unreachable."""
    try:
        response = requests.get(PYPI_URL, headers={"User-Agent": USER_AGENT}, timeout=timeout)
        response.raise_for_status()
        return response.json()["info"]["version"]
    except (requests.RequestException, ValueError, KeyError) as e:
        raise RuntimeError(f"could not reach PyPI to check for updates ({e})")


# ----------------------------------------------------------- install method

def _package_file() -> str:
    return os.path.abspath(os.path.dirname(os.path.dirname(__file__)))


def _owned_by(cmd: List[str]) -> bool:
    """True if a system package-query command says it owns our files."""
    if not shutil.which(cmd[0]):
        return False
    try:
        result = subprocess.run(cmd + [os.path.join(_package_file(), "__init__.py")],
                                capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0 and PACKAGE in result.stdout


def _in_virtualenv() -> bool:
    return sys.prefix != getattr(sys, "base_prefix", sys.prefix)


def _externally_managed() -> bool:
    """PEP 668: the system Python refuses `pip install` outside a venv."""
    import sysconfig
    stdlib = sysconfig.get_paths().get("stdlib", "")
    return os.path.isfile(os.path.join(stdlib, "EXTERNALLY-MANAGED"))


def _tui_extra_installed() -> bool:
    try:
        import textual  # noqa: F401
        return True
    except ImportError:
        return False


def detect_install_method() -> InstallMethod:
    package_dir = _package_file()
    repo_root = os.path.dirname(package_dir)

    # Source checkout (git clone, or pip install -e)
    if os.path.isdir(os.path.join(repo_root, ".git")) and \
            os.path.isfile(os.path.join(repo_root, "pyproject.toml")):
        return InstallMethod(
            "source", f"source checkout ({repo_root})", [],
            f"Update it with:\n    git -C {repo_root} pull\n"
            f"then, if dependencies changed:\n    {sys.executable} -m pip install -e {repo_root}")

    path = package_dir.replace("\\", "/")
    prefix = sys.prefix.replace("\\", "/")

    if "/pipx/venvs/" in prefix or "/pipx/venvs/" in path:
        return InstallMethod("pipx", "pipx", ["pipx", "upgrade", PACKAGE])

    if "/Cellar/" in path or "/homebrew/" in path.lower() or "/linuxbrew/" in path:
        return InstallMethod("homebrew", "Homebrew", ["brew", "upgrade", HOMEBREW_FORMULA])

    if _owned_by(["pacman", "-Qqo"]):
        helper = next((h for h in ("yay", "paru") if shutil.which(h)), None)
        return InstallMethod(
            "aur", "Arch Linux package (AUR)",
            [helper, "-S", PACKAGE] if helper else [],
            "" if helper else "Rebuild it from the AUR, e.g. with yay or paru:\n"
                              f"    yay -S {PACKAGE}\n"
                              "or manually: git clone https://aur.archlinux.org/lixplore-cli.git "
                              "&& cd lixplore-cli && makepkg -si")

    if _owned_by(["dpkg", "-S"]):
        return InstallMethod("deb", "Debian/Ubuntu package (.deb)", [])

    pip = [sys.executable, "-m", "pip", "install", "--upgrade"]
    spec = f"{PACKAGE}[tui]" if _tui_extra_installed() else PACKAGE
    if _in_virtualenv():
        return InstallMethod("pip", f"pip (virtual environment {sys.prefix})", pip + [spec])
    if _externally_managed():
        return InstallMethod(
            "system", "the system Python (externally managed)", [],
            "This Python does not allow pip upgrades outside a virtual environment.\n"
            f"Install Lixplore with pipx instead:\n    pipx install \"{PACKAGE}[tui]\"")
    user_site = __import__("site").getusersitepackages()
    if package_dir.startswith(os.path.abspath(user_site)):
        return InstallMethod("pip", "pip (user install)", pip + ["--user", spec])
    return InstallMethod("pip", "pip", pip + [spec])


# ------------------------------------------------------------------ .deb

def _deb_asset_url(version: str) -> Optional[str]:
    """Download URL of the .deb attached to the GitHub release, if any."""
    url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/tags/v{version}"
    try:
        response = requests.get(url, headers={"User-Agent": USER_AGENT,
                                              "Accept": "application/vnd.github+json"}, timeout=10)
        response.raise_for_status()
        for asset in response.json().get("assets", []):
            if asset.get("name", "").endswith(".deb"):
                return asset.get("browser_download_url")
    except (requests.RequestException, ValueError):
        pass
    return None


def _upgrade_deb(version: str, assume_yes: bool) -> int:
    asset = _deb_asset_url(version)
    if not asset:
        print(f"No .deb is attached to release v{version} yet.")
        print(f"Download it later from {RELEASES_URL} and install with:")
        print("    sudo apt install ./lixplore-cli_<version>_all.deb")
        return EXIT_ERROR

    folder = tempfile.mkdtemp(prefix="lixplore-update-")
    path = os.path.join(folder, asset.rsplit("/", 1)[-1])
    print(f"Downloading {asset}")
    try:
        with requests.get(asset, headers={"User-Agent": USER_AGENT}, timeout=60, stream=True) as r:
            r.raise_for_status()
            with open(path, "wb") as f:
                for chunk in r.iter_content(chunk_size=65536):
                    f.write(chunk)
    except requests.RequestException as e:
        print(f"Error: download failed: {e}")
        return EXIT_ERROR

    command = ["sudo", "apt", "install", "-y" if assume_yes else "", path]
    command = [c for c in command if c]
    print("Installing with apt (asks for your password):")
    return _run(command)


# ------------------------------------------------------------------ main

def _run(command: List[str]) -> int:
    print("    " + " ".join(command))
    try:
        return subprocess.call(command)
    except OSError as e:
        print(f"Error: could not run {command[0]}: {e}")
        return EXIT_ERROR


def _confirm(question: str) -> bool:
    if not sys.stdin.isatty():
        print(f"{question} [y/N] no (not a terminal; use 'lixplore --update yes')")
        return False
    try:
        return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def _installed_version_after(method: InstallMethod) -> Optional[str]:
    """Ask a fresh process which version is now installed."""
    if method.name in ("pip", "pipx"):
        # Same environment as this process (pipx upgrades its venv in place);
        # the first 'lixplore' on PATH may be another install
        command = [sys.executable, "-c",
                   f"import importlib.metadata as m; print(m.version('{PACKAGE}'))"]
    else:
        exe = shutil.which("lixplore")
        if not exe:
            return None
        command = [exe, "--version"]
    try:
        out = subprocess.run(command, capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"(\d+\.\d+[\w.]*)", out)
    return match.group(1) if match else None


def run_update(mode: str = "install") -> int:
    """
    mode: "check"   - report only (exit 0 up to date, 2 update available, 1 error)
          "install" - upgrade after asking
          "yes"     - upgrade without asking
    """
    print(f"Installed: lixplore {__version__}")
    try:
        latest = latest_release()
    except RuntimeError as e:
        print(f"Error: {e}")
        return EXIT_ERROR
    print(f"Latest:    lixplore {latest}")

    method = detect_install_method()

    if not is_newer(latest, __version__):
        print("You are on the latest version.")
        return EXIT_UP_TO_DATE

    print(f"\nA new version is available: {__version__} -> {latest}")
    print(f"What's new: {CHANGELOG_URL}")
    print(f"Installed via: {method.label}")

    if mode == "check":
        if method.command:
            print("Upgrade with:  lixplore --update")
        elif method.note:
            print(method.note)
        return EXIT_UPDATE_AVAILABLE

    if method.name == "deb":
        if mode != "yes" and not _confirm(f"Download and install lixplore {latest}?"):
            print("Update cancelled.")
            return EXIT_UPDATE_AVAILABLE
        status = _upgrade_deb(latest, assume_yes=mode == "yes")
    elif not method.command:
        print(method.note)
        return EXIT_UPDATE_AVAILABLE
    else:
        if method.name in ("homebrew", "aur"):
            print("Note: Homebrew and AUR packages can appear a little after the PyPI release.")
        if mode != "yes" and not _confirm(f"Upgrade to lixplore {latest} now?"):
            print("Update cancelled. To upgrade later run:")
            print("    " + " ".join(method.command))
            return EXIT_UPDATE_AVAILABLE
        status = _run(method.command)

    if status != 0:
        print(f"\nUpgrade failed (exit status {status}). See the output above.")
        return EXIT_ERROR

    now = _installed_version_after(method)
    if now and not is_newer(latest, now):
        print(f"\nUpdated to lixplore {now}.")
    elif now:
        print(f"\nThe upgrade finished but 'lixplore' still reports {now}; "
              f"the {method.label} package may not have {latest} yet.")
    else:
        print("\nUpgrade finished. Run 'lixplore --version' to confirm.")
    print("If you use the man page, refresh it with:  lixplore --install-man")
    return 0
