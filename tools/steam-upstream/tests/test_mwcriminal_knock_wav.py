"""The shipped mwcriminal knock wav (Sound/mwcriminal/knock.wav) is abot's pinned
door knock, shipped with his permission, and the credit travels with the mod."""
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WAV = ROOT / "lua tools" / "Sound" / "mwcriminal" / "knock.wav"
NOTICE = ROOT / "lua tools" / "MWSE" / "mods" / "mwsuite" / "mwcriminal" / "NOTICE.md"
MCM = ROOT / "lua tools" / "MWSE" / "mods" / "mwsuite" / "mwcriminal" / "mcm.lua"
# written out here on purpose: changing the wav means changing this pin, NOTICE.md and the MCM credit together
PIN = "febe87a70c08a9ad47f9578bac40684e0a52cb09afb55ede18fe5a8a543d3d17"
CREDIT = "Knock sound by abot, used with permission."


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_the_shipped_knock_wav_is_abots_pinned_knock():
    assert WAV.is_file(), "lua tools/Sound/mwcriminal/knock.wav is missing"
    assert sha256(WAV) == PIN


def test_the_knock_wav_is_a_pcm_wave_the_game_can_play():
    data = WAV.read_bytes()
    assert data[:4] == b"RIFF" and data[8:12] == b"WAVE"
    fmt = data.index(b"fmt ")
    assert int.from_bytes(data[fmt + 8:fmt + 10], "little") == 1  # PCM
    assert int.from_bytes(data[fmt + 22:fmt + 24], "little") == 16  # 16-bit


def test_the_pin_agrees_with_the_notice_and_the_mcm_credit():
    notice = NOTICE.read_text(encoding="utf-8")
    mcm = MCM.read_text(encoding="utf-8")
    assert PIN in notice
    assert CREDIT in notice
    assert CREDIT in mcm
    assert "pixabay.com" not in mcm.lower()
    assert "apology" not in mcm.lower()
