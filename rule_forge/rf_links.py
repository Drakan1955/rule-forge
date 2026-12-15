# SPDX-License-Identifier: GPL-3.0-or-later
"""Addresses opened by the help button "?" (pure module, no bpy).

DOCS_URL is the one place to change when the Rule Forge manual is online
(for example the GitHub repository https://github.com/Drakan1955/rule-forge).
While it is empty, "?" opens the EisenScript language reference of
Structure Synth, which describes the language Rule Forge reads.
"""

DOCS_URL = "https://github.com/Drakan1955/rule-forge"
REFERENCE_URL = "https://structuresynth.sourceforge.net/reference.php"


def help_url(docs_url=None):
    """Address for the help button: the manual if set, else the reference."""
    url = DOCS_URL if docs_url is None else docs_url
    url = (url or "").strip()
    return url if url.startswith(("https://", "http://")) else REFERENCE_URL


def help_is_manual(docs_url=None):
    return help_url(docs_url) != REFERENCE_URL
