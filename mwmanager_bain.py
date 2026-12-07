"""BAIN numbered option-folder names.

A package may spell the same folder '00 Core', '00Core', '00_Core', '00 - Core',
'00.Core', '000 - Core', '000Core' or '01Patch'. The core prefix is two or three
zeros; a numbered option is two or three digits, so '000' is core, '011 Skyrim-
Like Trees' is an option, and a year-like name such as '2020Textures' is not.
The digits and the name may have a separator of spaces, dashes, underscores or
dots (or the colons and closing parens some packs already use), or none. When
there is no separator, the name must start with a letter, so a folder named
only '01' is not an option; a separated name such as '01 - 2K Textures' still
matches. A one-digit name is accepted only with a separator ('1 - Shacks'), so
a game folder such as '6th' is not treated as an option.
"""
import re

# Group 1 is the number, group 2 the label. A separator may be omitted only
# when the label starts with a letter.
_SEP_OR_GLUED = r"(?:[\s_\-.:)]+|(?=[A-Za-z]))"


def numbered_option_re(digits=r"\d{2,3}", one_digit_separated=False):
    """A start-to-end pattern: group 1 is the number, group 2 the label."""
    number = rf"{digits}|\d(?=[\s_\-.:)])" if one_digit_separated else digits
    return re.compile(rf"^({number}){_SEP_OR_GLUED}(.+)$", re.I)


NUMBERED_OPTION = numbered_option_re(r"\d{2,3}")
# Discovery also accepts a one-digit prefix when a separator is present
# ('0 - Core', '1 - Shacks'), as OPTION_RE already did.
OPTION_RE = numbered_option_re(r"\d{2,3}", one_digit_separated=True)
CORE_OPTION = numbered_option_re(r"0{2,3}")


def is_core_folder(name):
    """True for a BAIN 00 or 000 folder ('00Core', '000 - Core', '00 Data Files')."""
    return bool(CORE_OPTION.match(name or ""))