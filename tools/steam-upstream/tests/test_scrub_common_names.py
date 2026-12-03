"""Report scrubbing: an account named like an ordinary word ("User", "Admin") or very short is not replaced as a word
everywhere (log lines stay readable); the profile folder is still replaced by its path, and a real name as a word."""
from conftest import _load

R = _load("mwdialog_report")


def test_common_account_names_stay_words_but_their_folder_is_scrubbed():
    s = R.Scrubber(r"C:\Games\Morrowind", profiles=[r"C:\Users\User"], names=["User", "Al"])
    text, _n = s.scrub(r"The user clicked Al's button. Saved to C:\Users\User\Documents\x.txt")
    assert "The user clicked Al's button" in text
    assert r"C:\Users\User" not in text and "<USERPROFILE>" in text


def test_a_real_name_is_still_scrubbed_as_a_word():
    s = R.Scrubber(r"C:\Games\Morrowind", profiles=[r"C:\Users\Zorblax"], names=["Zorblax"])
    text, _n = s.scrub("signed in as Zorblax today")
    assert "Zorblax" not in text and R.USERNAME_PLACEHOLDER in text
