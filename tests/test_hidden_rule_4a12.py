"""4a12 C2: the `hidden` attribute must hide. `.btn, button { display: inline-block }` once beat it and kept the
'Show classes' button visible with the script on. Grep-level guard over every stylesheet."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "sara"
SHEETS = sorted(ROOT.rglob("static/**/*.css"))
HIDE = re.compile(r"(?m)^\[hidden\]\s*\{\s*display:\s*none\s*!important;?\s*\}")


def rules(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.findall(r"([^{}]+)\{([^{}]*)\}", text)


def test_a_stylesheet_has_the_global_hidden_rule():
    assert any(HIDE.search(p.read_text()) for p in SHEETS), "add `[hidden] { display: none !important; }` to sara.css"


def test_no_rule_can_show_a_hidden_element():
    """Nothing may set display with !important to a visible value: it would beat the [hidden] rule. (Without
    !important a later rule cannot either, since the global rule is important.)"""
    offenders = []
    for path in SHEETS:
        for selector, body in rules(path.read_text()):
            for value in re.findall(r"display:\s*([a-z-]+)\s*!important", body):
                if value != "none":
                    offenders.append(f"{path.name}: {selector.strip()} -> display: {value} !important")
    assert offenders == []


def test_the_hiding_rule_comes_after_the_button_rule():
    css = (ROOT / "core/static/core/sara.css").read_text()
    assert css.index("[hidden] { display: none !important; }") > css.index(".btn, button {")
