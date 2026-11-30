# mwcriminal knock sound

`Sound\mwcriminal\knock.wav` (sound id `mwcKnock`) is abot's door knock,
`Sound\abot\knockdoor.wav` from his Door Locks mod (abotDoorLocks), shipped
unchanged: mono 16-bit PCM WAV at 11.025 kHz (about 0.81 seconds).

Knock sound by abot, used with permission.

| | |
|---|---|
| Author | abot |
| Source | Door Locks (abotDoorLocks), `Sound\abot\knockdoor.wav` |
| Permission | Granted by abot to dej (dejunai) for mwcriminal, 2026-11-29 |
| Origin | abot says he may have reworked it from a Pixabay knocking-door sound effect |
| SHA-256 of `knock.wav` | `febe87a70c08a9ad47f9578bac40684e0a52cb09afb55ede18fe5a8a543d3d17` |

The file is checked against that SHA-256 by `tests/test_mwcriminal_knock_wav.py`.
Do not replace it without changing the pin, this note, the MCM Credits line
and the test together.

It is shipped under its own name and id, so it does not clash with abot's mod
if that is also installed. If this file is missing, mwcriminal falls back to
abot's own knock (`ab01KnockKnockSND` or `Sound\abot\knockdoor.wav`) when
that sound or file is present.
