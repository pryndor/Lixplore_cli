"""`lixplore --ai MODE`: set up and check AI providers."""

import getpass
import sys
from typing import List

from . import config
from .providers import AIError, make_provider, resolve

USAGE = """Usage: lixplore --ai MODE [ARGS]
  setup                     interactive: pick a provider and model, store the key, test it
  list                      supported providers, which are configured, and the default
  models [PROVIDER]         models the provider offers
  check                     current provider, model, endpoint and key (masked)
  test                      send one tiny request and report the result
  use PROVIDER [MODEL]      make PROVIDER (and MODEL) the default
  remove PROVIDER           delete the stored key and settings for PROVIDER"""

GROUPS = [
    ("Proprietary models (your API key)", ["anthropic", "openai", "gemini", "mistral", "cohere", "azure"]),
    ("Open models, hosted (API key)", ["openrouter", "groq", "together", "huggingface"]),
    ("Open models, local (no key, nothing leaves this machine)", ["ollama", "lmstudio", "llamacpp", "vllm"]),
]


def run_ai_command(argv: List[str]) -> int:
    config.load_env_file()
    mode = argv[0] if argv else "check"
    rest = argv[1:]
    handlers = {"setup": _setup, "list": _list, "models": _models, "check": _check,
                "test": _test, "use": _use, "remove": _remove}
    if mode not in handlers:
        print(USAGE)
        return 1
    try:
        return handlers[mode](rest) or 0
    except AIError as e:
        print(f"Error: {e}")
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled.")
        return 130


def _status(name: str) -> str:
    info = config.PROVIDERS[name]
    if info.local:
        return f"local, {config.base_url(name) or 'endpoint not set'}"
    key, where = config.get_key(name)
    return f"key {config.mask(key)}" + (f" ({where})" if key else "")


def _list(_rest):
    default = config.get_default()
    configured = set(config.configured_providers())
    for title, names in GROUPS:
        print(f"\n{title}:")
        for name in names:
            info = config.PROVIDERS[name]
            mark = "*" if default.get("provider") == name else ("+" if name in configured else " ")
            model = config.provider_settings(name).get("model") or info.default_model or "-"
            print(f"  {mark} {name:<12} {info.label:<28} model: {model:<24} {_status(name)}")
    print("\n  * default   + configured")
    if not default:
        print("\nNo default yet. Run: lixplore --ai setup")


def _models(rest):
    name = rest[0] if rest else (config.get_default().get("provider") or "")
    if not name:
        print("Usage: lixplore --ai models PROVIDER")
        return 1
    provider = make_provider(name, need_model=False)
    models = provider.list_models()
    if not models:
        print(f"{provider.info.label} returned no models.")
        return 1
    print(f"Models from {provider.info.label} ({len(models)}):")
    for m in models:
        print(f"  {m}")
    print(f"\nChoose one with: lixplore --ai use {name} MODEL")


def _check(_rest):
    try:
        provider = resolve()
    except AIError as e:
        print(e)
        return 1
    info = provider.info
    default = config.get_default()
    print(f"Provider : {info.label} ({provider.name})"
          + ("" if default.get("provider") == provider.name else "  [no default saved; found a key]"))
    print(f"Model    : {provider.model}")
    if info.kind != "anthropic":
        print(f"Endpoint : {provider.base_url or 'not set'}")
    if info.key_env:
        print(f"API key  : {config.mask(provider.key)}"
              + (f"  from {provider.key_source}" if provider.key else f"  (set {info.key_env})"))
    print(f"Data     : {'stays on this machine' if info.local else 'sent to ' + info.label + ' only when you use an --ai-* option'}")
    print(f"Settings : {config.CONFIG_FILE}")


def _test(_rest):
    provider = resolve()
    print(f"Sending a test request to {provider.label}...")
    result = provider.complete("You are a connectivity check.", "Reply with the single word OK.",
                               max_tokens=1024, effort="low")
    print(f"OK: answered {result.text.strip()[:40]!r} in {result.seconds:.1f} s "
          f"({result.input_tokens} input + {result.output_tokens} output tokens)")


def _use(rest):
    if not rest:
        print("Usage: lixplore --ai use PROVIDER [MODEL]")
        return 1
    name = rest[0]
    model = rest[1] if len(rest) > 1 else None
    provider = make_provider(name, model)  # validates the name and that a model is known
    config.set_default(name, provider.model)
    print(f"Default AI provider: {provider.info.label}, model {provider.model}")


def _remove(rest):
    if not rest or rest[0] not in config.PROVIDERS:
        print("Usage: lixplore --ai remove PROVIDER")
        return 1
    if config.remove_provider(rest[0]):
        print(f"Removed the stored settings and key for {rest[0]}.")
    else:
        print(f"Nothing stored for {rest[0]}.")
    info = config.PROVIDERS[rest[0]]
    if info.key_env and config.get_key(rest[0])[0]:
        print(f"Note: {info.key_env} is still set in your environment or .env file.")


def _ask(prompt: str, default: str = "") -> str:
    answer = input(f"{prompt}" + (f" [{default}]" if default else "") + ": ").strip()
    return answer or default


def _setup(_rest):
    if not sys.stdin.isatty():
        print("lixplore --ai setup is interactive. In scripts, set the key variable "
              "(e.g. ANTHROPIC_API_KEY) and run: lixplore --ai use PROVIDER MODEL")
        return 1
    print("Lixplore AI setup. Nothing is sent to any AI service unless you use an --ai-* option.")
    names = []
    for title, group in GROUPS:
        print(f"\n{title}:")
        for name in group:
            names.append(name)
            print(f"  {len(names):>2}. {config.PROVIDERS[name].label}")
    choice = _ask("\nProvider number or name", "1")
    name = names[int(choice) - 1] if choice.isdigit() and 0 < int(choice) <= len(names) else choice
    if name not in config.PROVIDERS:
        raise AIError(f"Unknown provider '{choice}'")
    info = config.PROVIDERS[name]

    if info.key_env:
        key, where = config.get_key(name)
        if key:
            print(f"A key is already set ({config.mask(key)} from {where}). Press Enter to keep it.")
        new_key = getpass.getpass(f"{info.label} API key (input hidden): ").strip()
        if new_key:
            print(f"Key stored in {config.store_key(name, new_key)}.")
        elif not key and name != "anthropic":
            raise AIError(f"{info.label} needs an API key (or set {info.key_env}).")

    if info.kind != "anthropic" and (info.local or not info.base_url):
        url = _ask(f"Endpoint URL", config.base_url(name))
        if not url:
            raise AIError("An endpoint URL is needed for this provider.")
        config.save_provider_settings(name, base_url=url.rstrip("/"))

    provider = make_provider(name, need_model=False)
    models = []
    try:
        models = provider.list_models()
    except AIError as e:
        print(f"Could not list models ({e}).")
    default_model = config.provider_settings(name).get("model") or info.default_model
    if models:
        shown = models[:40]
        print(f"\nModels ({len(models)}{', first 40 shown' if len(models) > 40 else ''}):")
        for i, m in enumerate(shown, 1):
            print(f"  {i:>2}. {m}")
    pick = _ask("Model number or name", default_model)
    model = shown[int(pick) - 1] if models and pick.isdigit() and 0 < int(pick) <= len(shown) else pick
    if not model:
        raise AIError("No model chosen.")
    config.set_default(name, model)
    print(f"\nDefault: {info.label}, model {model}")
    try:
        _test([])
    except AIError as e:
        print(f"The test request failed: {e}\nFix it, then run: lixplore --ai test")
        return 1
    print("Ready. Try: lixplore -P --ai-query \"does metformin reduce cancer risk?\" -m 20")
