"""
Turn the legal documents into HTML.

Only the Markdown they use is understood: headings, bullet lists and
paragraphs.  All text is escaped.
"""

from __future__ import annotations

import re

from markupsafe import Markup

_HEADING = re.compile(r"(#{1,3}) +(.*)")
_BULLET = re.compile(r"[*-] +(.*)")


def render_markdown(text: str) -> Markup:
    """
    Return ``text`` as HTML.

    :param text: Markdown with one heading, bullet or paragraph per line.
    """
    html: list[Markup] = []
    in_list = False
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue

        bullet = _BULLET.fullmatch(line)
        if bool(bullet) != in_list:
            html.append(Markup("<ul>" if bullet else "</ul>"))
            in_list = bool(bullet)

        heading = _HEADING.fullmatch(line)
        if bullet:
            html.append(Markup("<li>{}</li>").format(bullet[1]))
        elif heading:
            tag = Markup(f"h{len(heading[1])}")
            html.append(Markup("<{0}>{1}</{0}>").format(tag, heading[2]))
        else:
            html.append(Markup("<p>{}</p>").format(line))

    if in_list:
        html.append(Markup("</ul>"))
    return Markup("\n").join(html)
