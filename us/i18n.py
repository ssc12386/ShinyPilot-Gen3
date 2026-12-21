"""Simplified Chinese UI and worker messages for both game regions."""
import os

LANG = "zh"
APP_NAME = "三代自动刷闪工具"
ENV = "SHINY_PILOT_US_LANG"


def L(zh, en):
    return zh


def child_env(env=None):
    """Environment for a worker process: same language as this window."""
    env = dict(os.environ if env is None else env)
    env[ENV] = LANG
    return env
