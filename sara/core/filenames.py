"""File names that are safe on Windows as well as Linux (stage 4a6 section 2.5).

Every name SARA writes to disk (stored files, backups, exports) goes through `safe_name`: no `<>:"/\\|?*`, no
control characters, no trailing dots or spaces, and no reserved device name (CON, PRN, AUX, NUL, COM1-9, LPT1-9,
with or without an extension)."""
import re

INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{n}" for n in range(1, 10)), *(f"LPT{n}" for n in range(1, 10))}
MAX_LENGTH = 150  # leaves room for the folder path inside Windows' 260-character limit


def safe_name(name, default="file"):
    """One file name (no folders): the invalid characters become `_`, reserved names get a leading `_`."""
    text = INVALID.sub("_", str(name or "")).strip(" ").rstrip(". ") or default
    stem = text.partition(".")[0]
    if stem.rstrip(" ").upper() in RESERVED:  # `CON.txt` is reserved too, whatever the extension
        text = f"_{text}"
    if len(text) > MAX_LENGTH:
        head, dot, ext = text.rpartition(".")
        if dot and len(ext) <= 10:
            text = head[: MAX_LENGTH - len(ext) - 1].rstrip(". ") + "." + ext
        else:
            text = text[:MAX_LENGTH].rstrip(". ")
    return text or default


def safe_path(name):
    """A stored name such as `workbooks/a:b.xlsx` with every folder and file part made safe ('..' is left for
    Django's own refusal)."""
    parts = str(name).replace("\\", "/").split("/")
    return "/".join(p if p in ("", ".", "..") else safe_name(p) for p in parts)
