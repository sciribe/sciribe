"""Text put into an element's props string (`.props(f'title="{q(text)}"')`). NiceGUI
reads each quoted value as a Python string: a backslash (a Windows path's
C:\\Users\\…, a LaTeX command), a quote or a line break in the text would be read as
code, or stop the page (Phase 12, a tester's Windows: the recent papers' paths)."""

import json


def q(value: object) -> str:
    """The value escaped for a double-quoted props value."""
    return json.dumps(str(value), ensure_ascii=False)[1:-1]
