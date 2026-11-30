"""AI provider settings: the provider table, ~/.lixplore/ai.json and API key lookup.

Key lookup order for a provider: its environment variable (a ./.env file is read first),
then the OS keyring if the optional ``keyring`` package is installed, then ai.json
(written with 0600 permissions). Keys are never printed; use ``mask()``.
"""

import json
import os
import stat
from dataclasses import dataclass
from typing import Dict, List, Optional

CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".lixplore")
CONFIG_FILE = os.path.join(CONFIG_DIR, "ai.json")
KEYRING_SERVICE = "lixplore-ai"


@dataclass(frozen=True)
class ProviderInfo:
    name: str
    label: str
    kind: str                 # "anthropic" | "openai" (OpenAI-compatible chat API) | "ollama"
    key_env: str = ""         # environment variable holding the API key ("" = no key needed)
    base_url: str = ""        # default endpoint; "" = must be set by the user
    url_env: str = ""         # environment variable that overrides the endpoint
    default_model: str = ""   # "" = the user picks one (lixplore --ai models)
    local: bool = False       # runs on this machine: nothing leaves it
    auth_header: str = "Authorization"  # Azure uses "api-key"


PROVIDERS: Dict[str, ProviderInfo] = {p.name: p for p in [
    # Proprietary models, with the user's own key
    ProviderInfo("anthropic", "Anthropic Claude", "anthropic", "ANTHROPIC_API_KEY",
                 default_model="claude-opus-5-5"),
    ProviderInfo("openai", "OpenAI", "openai", "OPENAI_API_KEY", "https://api.openai.com/v1",
                 "OPENAI_BASE_URL"),
    ProviderInfo("gemini", "Google Gemini", "openai", "GEMINI_API_KEY",
                 "https://generativelanguage.googleapis.com/v1beta/openai"),
    ProviderInfo("mistral", "Mistral", "openai", "MISTRAL_API_KEY", "https://api.mistral.ai/v1"),
    ProviderInfo("cohere", "Cohere", "openai", "COHERE_API_KEY",
                 "https://api.cohere.ai/compatibility/v1"),
    ProviderInfo("azure", "Azure OpenAI", "openai", "AZURE_OPENAI_API_KEY", "",
                 "AZURE_OPENAI_ENDPOINT", auth_header="api-key"),
    # Open models, hosted
    ProviderInfo("openrouter", "OpenRouter", "openai", "OPENROUTER_API_KEY",
                 "https://openrouter.ai/api/v1"),
    ProviderInfo("groq", "Groq", "openai", "GROQ_API_KEY", "https://api.groq.com/openai/v1"),
    ProviderInfo("together", "Together AI", "openai", "TOGETHER_API_KEY",
                 "https://api.together.xyz/v1"),
    ProviderInfo("huggingface", "Hugging Face Inference", "openai", "HF_TOKEN",
                 "https://router.huggingface.co/v1"),
    # Open models, local (nothing leaves the machine)
    ProviderInfo("ollama", "Ollama (local)", "ollama", "", "http://localhost:11434",
                 "OLLAMA_HOST", local=True),
    ProviderInfo("lmstudio", "LM Studio (local)", "openai", "", "http://localhost:1234/v1",
                 "LMSTUDIO_BASE_URL", local=True),
    ProviderInfo("llamacpp", "llama.cpp server (local)", "openai", "", "http://localhost:8080/v1",
                 "LLAMACPP_BASE_URL", local=True),
    ProviderInfo("vllm", "vLLM (local or self-hosted)", "openai", "", "http://localhost:8000/v1",
                 "VLLM_BASE_URL", local=True),
]}


def load_env_file() -> None:
    """Read ./.env so keys kept there work as they do for alerts (real env vars win)."""
    try:
        from lixplore.alerts.config import load_dotenv
        load_dotenv(".env")
    except Exception:
        pass


def _read() -> Dict:
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(data: Dict) -> None:
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = CONFIG_FILE + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, stat.S_IRUSR | stat.S_IWUSR)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, sort_keys=True)
    os.replace(tmp, CONFIG_FILE)
    try:
        os.chmod(CONFIG_FILE, 0o600)
    except OSError:
        pass


def provider_settings(name: str) -> Dict:
    return dict(_read().get("providers", {}).get(name, {}))


def save_provider_settings(name: str, **values) -> None:
    data = _read()
    entry = data.setdefault("providers", {}).setdefault(name, {})
    for key, value in values.items():
        if value is None or value == "":
            entry.pop(key, None)
        else:
            entry[key] = value
    _write(data)


def remove_provider(name: str) -> bool:
    data = _read()
    removed = data.get("providers", {}).pop(name, None) is not None
    if data.get("default", {}).get("provider") == name:
        data.pop("default", None)
        removed = True
    _write(data)
    removed = _keyring_delete(name) or removed
    return removed


def get_default() -> Dict:
    return dict(_read().get("default", {}))


def set_default(provider: str, model: Optional[str] = None) -> None:
    data = _read()
    data["default"] = {"provider": provider}
    if model:
        data["default"]["model"] = model
        data.setdefault("providers", {}).setdefault(provider, {})["model"] = model
    _write(data)


# ----- keys -------------------------------------------------------------------------------

def _keyring():
    try:
        import keyring  # optional
        return keyring
    except Exception:
        return None


def _keyring_delete(name: str) -> bool:
    kr = _keyring()
    if not kr:
        return False
    try:
        kr.delete_password(KEYRING_SERVICE, name)
        return True
    except Exception:
        return False


def get_key(name: str) -> (Optional[str], str):
    """Return (key, where it came from) for a provider."""
    info = PROVIDERS[name]
    if info.key_env:
        value = os.environ.get(info.key_env, "").strip()
        if value:
            return value, f"environment ({info.key_env})"
    kr = _keyring()
    if kr:
        try:
            value = kr.get_password(KEYRING_SERVICE, name)
            if value:
                return value, "OS keyring"
        except Exception:
            pass
    value = provider_settings(name).get("api_key")
    if value:
        return value, CONFIG_FILE
    return None, ""


def store_key(name: str, key: str) -> str:
    """Store a key in the OS keyring if available, else in ai.json (0600). Returns where."""
    kr = _keyring()
    if kr:
        try:
            kr.set_password(KEYRING_SERVICE, name, key)
            save_provider_settings(name, api_key=None)
            return "OS keyring"
        except Exception:
            pass
    save_provider_settings(name, api_key=key)
    return CONFIG_FILE


def mask(key: Optional[str]) -> str:
    if not key:
        return "not set"
    if len(key) <= 10:
        return "****"
    return f"{key[:4]}...{key[-4:]}"


def base_url(name: str) -> str:
    info = PROVIDERS[name]
    if info.url_env and os.environ.get(info.url_env, "").strip():
        url = os.environ[info.url_env].strip()
    else:
        url = provider_settings(name).get("base_url") or info.base_url
    if info.kind == "ollama" and url and not url.startswith("http"):
        url = "http://" + url  # OLLAMA_HOST is often given as host:port
    return url.rstrip("/")


def configured_providers() -> List[str]:
    """Providers with a key, a saved entry, or (for local ones) nothing needed."""
    saved = _read().get("providers", {})
    out = []
    for name, info in PROVIDERS.items():
        if name in saved or (info.key_env and get_key(name)[0]):
            out.append(name)
    return out
