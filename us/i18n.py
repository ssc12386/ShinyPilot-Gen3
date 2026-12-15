"""Display language (Chinese / English) for 三代自动刷闪工具 / ShinyPilot.

Every user-visible text is written as a pair, L("中文", "English"), and the
language is fixed for the life of a process: the window and the background
worker it starts read the same setting (config/ui.json, or the
SHINY_PILOT_LANG environment variable the window passes on). Log lines the
window recognises by their tag ("[成功]" / "[Success]" ...) are therefore
always produced and matched in the same language.

Changing the language is saved and applied by restarting the window.
"""
import json
import os

APP_NAME = "ShinyPilot"   # replaced below once the language is known
LANGS = {"zh": "中文", "en": "English"}
ENV = "SHINY_PILOT_US_LANG"


def _cfg_path():
    from app_paths import ROOT
    return os.path.join(ROOT, "config", "ui.json")


def _load():
    v = os.environ.get(ENV)
    if v in LANGS:
        return v
    try:
        with open(_cfg_path(), encoding="utf-8") as f:
            v = json.load(f).get("lang")
        if v in LANGS:
            return v
    except (OSError, ValueError, AttributeError):
        pass
    return "zh"


LANG = _load()
APP_NAME = "ShinyPilot" if LANG == "en" else "三代自动刷闪工具"


def L(zh, en):
    """The text in the current display language."""
    return en if LANG == "en" else zh


def save_lang(lang):
    """Remember the language for the next start (does not change this process)."""
    path = _cfg_path()
    data = {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        pass
    data["lang"] = lang
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def child_env(env=None):
    """Environment for a worker process: same language as this window."""
    env = dict(os.environ if env is None else env)
    env[ENV] = LANG
    return env
