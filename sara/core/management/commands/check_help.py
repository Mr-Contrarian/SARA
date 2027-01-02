import re
import sys
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core.management.base import BaseCommand

from sara.core import guide, registry

ICON = re.compile(r"""help_icon\s+(["'])([^"']+)\1""")


def template_dirs():
    dirs = [Path(d) for d in settings.TEMPLATES[0].get("DIRS", [])]
    for config in apps.get_app_configs():
        if config.name.startswith("sara."):
            dirs.append(Path(config.path) / "templates")
    return [d for d in dirs if d.exists()]


def _rel(path):
    try:
        return path.relative_to(settings.BASE_DIR)
    except ValueError:
        return path


def problems():
    found = []
    keys = guide.all_keys()
    for page in guide.GUIDE_PAGES:
        text = guide.read_page(page)
        if text is None:
            found.append(f"missing guide page: docs/guide/{page}.md")
        elif not guide.page_title(text):
            found.append(f"guide page {page}.md does not start with '# <feature name>'")
        else:
            anchors = [a for _, a in guide.headings(text)]
            for a in sorted({a for a in anchors if anchors.count(a) > 1}):
                found.append(f"guide page {page}.md has duplicate heading anchor '{a}'")
    for directory in template_dirs():
        for path in sorted(directory.rglob("*.html")):
            for m in ICON.finditer(path.read_text(encoding="utf-8")):
                if m.group(2) not in keys:
                    found.append(f"{_rel(path)}: help key '{m.group(2)}' has no guide heading")
    for entry in registry.modules():
        for page in entry["help_pages"]:
            if page not in guide.GUIDE_PAGES or guide.read_page(page) is None:
                found.append(f"module {entry['label']}: help page '{page}' is not a guide page")
        if entry["help_key"] and entry["help_key"] not in keys:
            found.append(f"module {entry['label']}: setup help key '{entry['help_key']}' has no guide heading")
    from sara.core import screens

    for screen in screens.registered():
        if isinstance(screen, (screens.ListScreen, screens.TreeScreen)):
            if screen.help_key not in keys:
                found.append(f"screen {screen.key}: help key '{screen.help_key}' has no guide heading")
        else:
            for panel in screen.panels:
                if panel.help_key and panel.help_key not in keys:
                    found.append(
                        f"screen {screen.key} panel {panel.key}: help key '{panel.help_key}' has no guide heading"
                    )
    return found


class Command(BaseCommand):
    help = "Fail (exit 1) when a help_icon key has no guide heading or a guide page is missing."

    def handle(self, *args, **options):
        found = problems()
        for line in found:
            self.stderr.write(line)
        if found:
            self.stderr.write(f"{len(found)} help problem(s).")
            sys.exit(1)
        self.stdout.write("Help keys OK.")
