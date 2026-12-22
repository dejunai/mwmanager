# Changelog

Morrowind Conflict Tools: mwdialog_check, mwdialog_luafix, vortex_tidy, `--play`, and the mw* MWSE Lua suite.
By dej (dejunai).

> Note: entries before 2026-11-29 were rebuilt from an incomplete change log. The changelog has been
> maintained since then: each shipping change gets an entry.

Entries before 2026-11-29 are a reconstruction, not a log kept at the time. They were rebuilt from the git history, the GitHub
release pages, the fix archive (`conflict-tools\backups\fixes.archive.txt`), the sort undo log
(`generated\mwdialog_loadorder_undo.txt`), the legacy script backups (`backups\legacy\scripts\*.bak_*`),
the deploy backups (`_deploy_backups\`, beside the project folder) and file dates in the Steam install. Short hashes are
git commits. Dates are Pacific time (PT). Anything marked "(approx.)" is dated from a backup file or a
log entry, not a commit. The "Sources and gaps" section at the end lists what could not be recovered.

The format loosely follows Keep a Changelog. Newest first.

Keeping this file current: every change that ships gets an entry here, under [Unreleased] until it is
released. Each release section has a Tests line with the results of the test suites for what went into
that release zip (Python 3.15 and 3.9, run on the released code), not per commit. Releases from before
this rule were tested after release and are marked post-release.

---

## [Unreleased] (after v0.100.8-beta)

## [0.100.8-beta] - 2026-12-22

### Changed
- mwpluginpatches: the **New Patches** heading on the first Patches page is removed. Its three patches now sit in their own categories: **Immersive Travel: No Corpses as Passengers** on Gameplay (Immersive Travel tab); **Buying Game: Contraband Marked While Bartering** on Gameplay (Buying Game tab); and **Item Transfers: Guard General Unequip Listeners**, a suite fix for any load order, on Gameplay in MW Suite: Suite Fixes. Each switch, default and detection gating are unchanged.
- GUI: a simple view of preset buttons in the Quick Start's order (look, tidy, fix everything, play, undo, bug report)
  with a Saved games choice for `--preserve-saves`. The switch tabs moved behind Advanced options. Every run uses
  the GUI's own Python; the `.bat` launchers are no longer started from the GUI.

### Fixed
- `INCLUDES["--full"]` and the GUI's grades and help now list `--remove-unused-masters`, which `--full` runs (three
  GUI tests had failed since it was added). `gui/tests` is outside `tests/`, so the usual suite never ran them.
- `--sort` combined with `--remove-unused-masters` no longer returns early before stripping unused masters.

Tests: Python 3.15: 3,498 passed, 44 skipped. Python 3.9: 3,535 passed, 7 skipped.

## [0.100.7-beta] - 2026-12-20

### Fixed
- **Multipatch: a response an MWSE Lua mod names by id is never moved, and hides nothing.** Its Lua decides who says it (`infoFilter`), so its missing conditions don't make it a catch-all. A move deletes it and saves a copy under a new id the Lua doesn't know: Bardic Inspiration's "Thanks for playing!" lost its filter, and every NPC offered "give a performance".

## [0.100.6-beta] - 2026-12-20

### Fixed
- **`--fix` / `--full`: a patch that names both `X.omwaddon` and `X.esp` as masters** (made for both games, as Diverse Draugrs' Bloodmoon and TD patches are) loses the `.omwaddon` entry, and its references that used it point at the `.esp`. The header was left as it was, so `--full` stopped on "requires master 'X.omwaddon'".

## [0.100.5-beta] - 2026-12-20

### Fixed
- **Personal Effects**: a Spellsword gets the Spellsword's items, not the Sorcerer's.
- **`--update-saves-undo`**: when a zipped original fails its check, the run is kept, so undo can be tried again.
- **`--preserve-saves=strict`**: `--merge` no longer overwrites an existing active plugin, and `--header --set-author/--set-description` no longer edits one. `--merge` now writes over an existing output in place, so a Vortex hard link stays.
- **Night locks** (mwcriminal): work for doors whose own cell is outdoors (MWSE sets `name` on interiors only). The list pages also show outdoor cell names.
- **Teleport Guard**: an unquoted cell name loses its trailing spaces; a cell the game doesn't know is left to the game; the engine's teleport stays blocked even if the dialogue's other commands fail.
- **GITD window lights**: the rebind calls the engine's function, not the wrapper, so it no longer calls itself over and over.
- **mwconsole**: turning it on later in guest mode no longer makes mods register their commands a second time; an entry in `user_commands.json` that is not a command is skipped, not an error at start-up.
- **Knocking** (mwcriminal): an NPC who opened the door goes back to their spot when you leave, even after loading a save made inside.
- **Plugin writes**: a failed in-place write puts the old bytes back.
- **luafix**: a Lua file with a broken `\x` escape no longer stops the run; `--lua-log` help names `all` as the default.
- `mwdialogtrace-metadata.toml` says 1.0.3, the module's version.

## [0.100.4-beta] - 2026-12-20

### Fixed
- `--preserve-saves=strict` changed active plugins: `--clean` still removed Evil GMSTs and duplicate records,
  the master-size sync rewrote MAST sizes, `.omwaddon` masters were renamed, and the ESM patch deleted empty
  master cells. Each now only reports under strict, and every in-place plugin write refuses a plugin these tools
  did not generate.
- `--clean` deleted a plugin's own new cell that has a region, lighting or other settings, and an empty cell
  whose LAND or PGRD record is in another plugin. Both stay.
- `--clean` removed a record that copies its master's version on purpose, undoing a plugin that loads between
  them (Base -> Change -> Restore). It is kept now.
- luafix: the log-shim action failed on file names outside Latin-1, and a plan made with `--all` was refused
  when applied without it. Vortex Tidy's Lua console lists log shims as a count too.
- `--full` hid a cell-conflict question until after it was answered; it shows before the prompt now.
- A leftover `<plugin>.<random>.mwdtmp` was always reported as "the plugin is missing"; it names the plugin.
- Vortex Tidy `--apply` no longer loses the no-diffuse warning.
- Lua: the Animated Dialogue camera patch passes `computeTarget`'s result on; mwscriptfix pairs a player loop
  sound with its own flag; mwteleportguard leaves `FakePlayer->PositionCell` (another actor) alone.
- Save Guard (off by default): a deferred autosave no longer ends the retry of a held-back manual save, two saves
  in one frame each keep their own watch, a deferred save waits out a settling window that opened after it was
  asked for, and one the game refuses is tried again.
- mwcompanions: a companion off its follow package for a single sweep, then left behind on a cell change, is
  fetched again (two sweeps now mark it waiting).
- Stuck Creature Guard forgets a strike once the creature is free, so a much later flag moves it, not disables it.
- ST Alchemy moss and webs: Dynamic Object Replacer's table is checked only for moss and web references, not on
  every reference of every cell. The LTBD rebuilt-cells trace is off.
- The Multipatch's summoned-creature fix uses the last loaded version, a merge plugin's (Merged Objects) included.
- The unused-master check counts AI escort, follow and activate targets.
- A failing write to the cell-conflicts file no longer stops the conflict session.
- Vortex Tidy: a mod with an unreadable FOMOD no longer stops the splash step, and a Vortex-managed mod whose
  deployment can't be checked is kept, not offered for deletion.
- GUI: a new job's pane no longer shows the previous job's text.
- Lua: four patches unregister their handlers after the event instead of inside it; mwguard's report timer is
  never doubled; the Fake Gold Coin fix checks the coin's state, not disable()'s return value.
- `--fix` under `--preserve-saves=strict` no longer plans edits of active ESPs (they are listed as skipped).
- MCA Sitters leaves a posed NPC alone when anything is just under it (a throne, bed, crate), not only an object
  named a seat; such NPCs were moved onto the nearest chair for good.
- Plugin patch settings still at their "is that mod installed?" default are no longer saved on the first MCM close,
  so installing or removing the mod later still switches the patch.
- Item transfer guard: only the unequips of the actor a transfer, removal or addition works on (and, for a transfer
  or removal, of the moved item) lose their item data; the player's and other actors' keep it.
- Exit Guard: its own confirmation is not hooked twice, and the vanilla one closes before the exit save, so a
  failed save asks in a box of its own.
- Lost Heir delay: the actors it held back come back on the journal update, a load or a cell change, also in the
  cell the player is in.
- Teleport Guard: commands after the teleport that place or move things by the player (PlaceAtPC, MoveToPC,
  SetPos...) run after the move, at the new place.
- Save Guard waits out a settling window only for a transition after the request, and never past 30 s.

## [0.100.3-beta] - 2026-12-19

Tests: 3.15 3439 passed, 44 skipped; 3.9 3476 passed, 7 skipped (also in mwdialog_version.TESTED).

### Fixed
- **`--preserve-saves=strict` no longer removes unused masters.** `--remove-unused-masters` (and the `--full`
  step) rewrote an active ESP's header in strict mode; it now only lists what it would remove. (Reported
  2026-12-19.)

### Changed
- **Lua reports count log shims instead of listing them.** The luafix and Tidy plans no longer list each F1
  finding the log shim handles; one `log shim: N file(s)` line counts them, and patches that only add the shim
  are one action with a combined checksum (`--apply` still compares it). An F1 the shim cannot reach is still
  listed.

## [0.100.2-beta] - 2026-12-19

Tests: 3.15 3436 passed, 44 skipped; 3.9 3473 passed, 7 skipped (also in mwdialog_version.TESTED).

### Fixed
- **Unused-master removal keeps a master a dialogue cell filter points into.** The game matches a
  dialogue cell filter by prefix ("Exampleport" matches "Exampleport, Inn"), but `--full`'s unused-master
  pass compared names exactly and removed the master that defines the cell. Cell and not-cell filters
  now match the master's cells by prefix, as `unresolved_refs` already did. (Reported 2026-12-18.)
- **`--clean` keeps an empty cell that changes the cell's settings.** A CELL override with no references but
  its own lighting, region, water or other settings (an interior lighting mod) was deleted as an empty cell.
  An override is now removed only when its settings match the master's version. (Since 0.100.1-beta.)
- **Unused-master removal sees more uses.** Dialogue result scripts (BNAM) are read like scripts, every
  dialogue condition's name counts (a global variable, for one), and cell names in scripts (`GetPCCell`)
  match the master's cells by prefix.

## [0.100.1-beta] - 2026-12-16

Tests: 3.15 3429 passed, 44 skipped; 3.9 3466 passed, 7 skipped (also in mwdialog_version.TESTED).

### Added
- **Multipatch: known summoned creatures are persistent.** The Multipatch flags summoned creatures it knows as persistent references.
- **Empty CELL records are cleaned.** `--clean` removes empty CELL records from ESP files. The ESM fixes patch deletes an empty CELL record in a third-party master only when no plugin defines the cell, it has no region or header settings, and nothing references or names it. Official masters are left alone.
- **Unused masters are removed.** `--remove-unused-masters` takes a master a plugin no longer uses off its master list, and `--full` runs it as a step.
- **`generated\mwdialog_cell_conflicts.txt`.** Each `--cell-conflicts` run (not a dry run) writes the complete cell-conflict list and its answers, replacing the last one (no backup).

### Changed
- **Shorter `--full` console.** Progress lines, remembered-answer echoes and repeated detail blocks are left out of the console; the full details stay in `generated\mwdialog_report.txt`. Inside `--full`, a sort says its `--fix` and `--multipatch` follow-up is deferred to the final pass.
- **Shorter Tidy console.** Tidy prints counts per mod and per file instead of every line, Lua findings by degree and rule, and a plain-English summary at the end. The plan file keeps every detail. `vortex_tidy.bat` pauses only when there is an error or a plan to read.

### Security
- **Hardening from the 2026-12-16 CodeRabbit review (38 of 39 findings fixed; F-019 is vendored LuaJIT and dismissed).** Paths and names from plugins, models, archives and staging packages are now checked before any write: ASCII renames, sound and mesh repairs, generated stand-ins, beast-pose files and shortened names must stay inside their own folder, and the generated-file record now stores a sha256 that cleanup checks before deleting. In-place writes still keep Vortex hard links, but refuse symbolic links and junctions, check the file identity on the open handle, and use fresh temporary files instead of predictable `.mwdtmp`/`.ctstmp` names. Untrusted input has limits: TGA decode memory, DDS mip counts, ZIP/7-Zip and BSA reads, script-command regexes (linear parsing), guard analysis work, cell-scanner slice lengths, archive alias parsing and save local padding. The CSV report prefixes formula characters, redundancy recovery and undo respect `--preserve-saves=strict`, and a `.cmd`/`.bat` omw2mwse converter refuses arguments with cmd.exe metacharacters.

### Fixed
- **`--full` console: deferred work and the dangling summary are shown again.** The shorter `--full` console dropped "by the Multipatch, later in this run" and the dangling-reference summary; both always show now. The AutoMerge lines are matched by pattern, not by one install's plugin and object counts, and the AutoMerge name comes from `mwdialog_ourplugins`. A `--full --dry-run` keeps every detail on the console, since a dry run writes no report.
- **A dry run writes no cell-conflict list.** `--cell-conflicts` in a dry run no longer writes `generated\mwdialog_cell_conflicts.txt`.
- **Docs: patch names and "when detected" lines are back.** MORE_INFO lists every `mwpluginpatches` patch file with the mod it works with. MWSUITE-README says a patch runs only when its mod is detected, with details for Clean Tales of Seyda Neen, Etheral Ghosts and Abot's Water Life.
- **Fixes from the 2026-12-16 codebase inspection (items 1-7).** Cell Fixes no longer stops on a CELL without a `DATA` subrecord (it skips that line). A failed asset pass (actor-box or mipmap check) and an unreadable conflict rules file now say so in the report or on stderr instead of looking clean. The Cell Fixes master limit is 255 (was 250) and names the plugins left out. The luafix log-exempt shim branch reads bytes, so CRLF Lua files keep their line endings. Asset repairs journal a move before it is made, keep a dated copy of a new broken original instead of overwriting the first, and leave an unknown fix kind alone. Cell Fixes and Multipatch check that a plugin still matches the scan before slicing offsets from it, and the test fixture accepts a `Path` from `find_tes3conv` off Windows.
- **In-place plugin writes no longer leave a `.mwdtmp` copy beside the plugin.** The temporary copy used for the read-back check stayed in Data Files (and `generated`) after each plugin written in place. It is removed once the write is done.
- **Empty-cell cleaning keeps cells that dialogue or scripts look up by name.** `--clean` and the master empty-cell fix deleted empty CELL records like `The Blue Whistle`, `Massama,` and `Tel Uvirith,`, which dialogue cell filters and scripts name: the game then warned `Cell "..." not found for dialogue type ...` at load. Empty-cell removal now keeps a cell whose name a dialogue cell filter (`ANAM`), a `not cell` condition (`SCVR` kind `B`) or a script cell function (`GetPCCell`, `PositionCell`, `PlaceItemCell`, ...) uses.
- **Item transfer guard also covers `tes3.addItem`.** Adding an item to an NPC re-evaluates its equipment, which unequips everything it wears, and the unequipped events can carry freed item data. Drip adds its loot that way as an NPC loads, and Static Set Bonus crashed reading the data (2026-12-13, 10 minutes in). The guard now clears item data for general unequipped listeners during `tes3.addItem` too.
- **`--redundant`: "keep it, turn off the other" is only offered when the other can be turned off.** The swap checked only that the other plugin was not a master file. It could turn off an ESP that other active plugins list as a master (leaving them with a missing master) or one an MWSE Lua mod asks for by name. It now uses the same check as every other turn-off, counting the plugins already turned off in the run.
- **`--redundant`: an unused-records plugin is not turned off while a plugin that uses its records stays on.** A plugin found redundant counted as gone before anyone answered, so an orphan only it used was turned off even when you answered keep, skipped, stopped asking, or ran report-only. The orphan now waits for the answers and goes only when every plugin using its records is turned off (it says so, and is listed as kept otherwise). A "keep both" pair is no longer counted as gone either.
- **`--redundant`: an older build is turned off unasked only when it has no effect.** "Older" came from record overlap and master sizes alone, so `--full` (which passes `--redundant-auto`) could turn off a plugin whose changes a later plugin leaves alone (renames under a price change), losing what the Multipatch would have merged. High confidence now needs no records left and every changed field changed again by the winner; the rest is a question (medium).
- **Multipatch: moved dialogue responses never link to a deleted one.** Every moved response gets its new id first, then the copies are saved in their final order, each linked to what is right above it there, so a copy never names a response the Multipatch deletes and its target is saved before it.
- **Checker: a catch-all response is moved only below a line it strictly covers.** Two mods' unconditional lines for one topic (equal filters, different results) were swapped, reversing who answers. They are only reported now. A moved copy that is still hidden is reported too, no longer skipped.
- **`--redundant`: JSON data of a Lua mod.** A file with a byte order mark is read (it was skipped, dropping the protection it gives), and only string values count as ids, not field names.
- **`--redundant`: the older-build check reads each record by offset** instead of reading a whole master again for every candidate.
- **`--scriptfix`: the fidelity gate compares the compiled expressions token by token.** A recompile that changed a digit, swapped two locals or reversed a subtraction used to pass as "the same tokens reordered". It now needs the same operands in the same order and the same operators and comparison.
- **`--full` that stops early says the MWSE suite data is from the previous run.** mwcollide, mwfloatfix and the other suite data are written by the last step.
- **mwcompanions: a companion told to wait is no longer brought back when you leave at once.** One told to wait was only marked waiting after ten seconds of not following, so a door taken sooner left it on the roster as "not waiting" and the left-behind fetch brought it to you. It is now marked as soon as its mobile deactivates or its cell unloads (`mobileDeactivated`, `cellChanged`), if it was seen not following (or its package, read as it goes, is not a follow), and unmarked when a follow package is seen on it again. The ten seconds are now ten sweeps, so time spent in a menu no longer counts. The roster's unused second lookup by base id was removed (found in the v0.100-beta review).
- **mwinfoloop: the Settings text for the Choice-loop switch said 8 repeats, the limit is 3.** The text is built from `choiceLoopLimit` now, so it cannot drift again. The switch still defaults to off.
- **Buying Game contraband mark: no longer piles up, and no longer reads a race off a creature merchant.** When Buying Game is detected, the red mark is named `mwpp_contraband`; an existing one is removed before a tile is marked again, and when the item is exempt or not contraband, or the barter is over. Only an NPC merchant is checked for the Khajiit moon sugar exemption (found in the v0.100-beta review).

## [0.100-beta] - 2026-12-13

Tests: 3.15 3293 passed, 44 skipped; 3.9 3330 passed, 7 skipped (also in mwdialog_version.TESTED).

### Added
- **Checker: a response another plugin's response always hides is reported.** Mods share a topic by name ("proposal", "Greeting 5"), and the game picks the first matching response in the merged order. When a response from another plugin sits above one and matches wherever it does (no stricter speaker, faction, cell, disposition, rank or conditions), the lower one is never shown. Each is now a WARN naming the response that wins. Official lines among themselves are not checked. Lines filtered on an actor placed nowhere (section markers) are skipped.
- **Multipatch: a catch-all response that hides others is moved below them.** The game changes a response it already has where it stands (whatever a later plugin's previous-response link says), so the Multipatch deletes it and adds a copy under a new, stable id right below the last line it hid; those lines get their turn. Only when every line it passes is one it already beat everywhere (stricter or the same) or one that never speaks, so nothing else changes who answers. Planned on the order without the Multipatch, so a rebuild keeps the move; no mod's files are edited. Each move is listed in the fix log.
- **Cell Fixes: things a mod adds with no owner to a place several people or a faction own take the nearest official owner.** The single-owner rule needs one person to own 85% of a place; the Balmora Temple (two priests) and guild halls (the faction) didn't qualify, so a temple overhaul's 189 new things were free to take. Now each such thing takes the owner of the nearest official takeable thing (the same NPC, or the same faction and rank), when that thing is owned, within 384 units, its NPC still lives there, and the official master owns at least 75% of the place. Next to an unowned official thing it stays unowned. Asked through the fix review like the other owner fixes.

- **`--redundant`: plugins later ones replace are turned off.** Two cases no copy check caught. One whose every change a later plugin makes again to the same fields has no effect left, in the game or in the Multipatch (Brighter Torches under Glowing Flames). One that is an older build of a later plugin's work: the later plugin has at least 90% of its records and was made for newer versions of the masters they share, and the old one still wins at most 5% of its records, which are listed as lost (Price Balance for Tamriel, made for Tamriel_Data 10, under Price Balance TR 2.0, inside the AutoMerge). High confidence, so `--redundant-auto` and `--full` turn them off; `--redundant-undo` brings one back. A plugin that adds objects another plugin also adds stays a version choice, asked about as before.
- **Checker: a Local or Not Local condition on a variable the speaker's script lacks names the plugin that supplied that script** ("script supplied by X"), so an override that dropped the variable is easy to find. Saved fix answers still match.
- **`--redundant`: a question about one plugin can keep it and turn off the other.** "[r] keep it, turn off B" is offered when a single plugin (not a master) stands in for it and no plugin turned off for it relies on that one; the answer is remembered like a two-versions choice.
- **Removing stand-ins says what they were.** `--remove-generated` (and `--full`'s reset) prints "N previously generated file(s) removed: 1200 sounds, 500 textures, ..." instead of a bare count.

### Fixed
- **`--redundant-undo` wipes answers instead of keeping.** It turned plugins back on and remembered each as "keep", so the next `--redundant` (and `--full`) never asked about them again. Now it only turns them back on and forgets `--redundant`'s answers about them (with no name: all of them and every keep-both choice), so the next run decides again.
- **A remembered "turn it off" conflict answer is replayed even when our generated patches name the plugin as a master.** They were counted as dependents, so the answer "no longer fit" and was asked again whenever the patches existed. They are left out of the match and of newly saved answers.
- **`--redundant` reads an MWSE mod's .json data for the ids it uses.** Immersive Travel names its boats and lanterns there (and a file's name can be the id), so `immersivetravel.esp` was turned off as unused.
- **The unneeded summary counts plugins an earlier run turned off that are still off.** A second run reported "0 mods disabled as unneeded" while 11 were still off; the report lists them in their own section.
- **`--fix` reads every plugin's cells once, not twice, before the doubled-plugin check.** The incompatible-plugin check's read is reused when no plugin file changed in between and no merge is active (about 30 seconds per `--fix` on 856 plugins; the same result as a fresh read).
- **`--full`'s clean-only step no longer scans and reports.** Cleaning the merged list then scanned all plugins for a report (about 2 minutes on 860 plugins) that the last step's scan replaces right after.
- **`--full`'s reset leaves a plugin off when your replayed conflict answer would turn it off again.** Turning it back on only for the answer to turn it off changed the load order, so `--cell-conflicts` scanned every plugin a second time and set our generated patches aside. Kept off while the plugin it lost to is still in Data Files; `--fresh-answers` turns it back on as before.
- **`--full`'s cell-conflict step no longer writes MWSE suite data the last step rewrites.** mwcollide, mwfloatfix, the distant-land overrides, mwperformers and the quest data are written once, by the last `--fix`, from the final load order; only mwstranded's list is still written early (Cell Fixes reads it).
- **`--full` turns the sure redundant plugins off by itself, also in a console** (it runs `--redundant-auto`); only the unsure ones are asked. An older build that still wins records (Price Balance for Tamriel's Sky_Main records under Price Balance TR) is no longer a sure case: it is asked, with "[r] keep it, turn off" the newer one.
- **The hidden-response check no longer compares every response with every one above it.** Only responses whose speaker, race, class, faction, cell and PC faction filters can match are compared: 17 minutes a scan on a 900-plugin list became 14 seconds, and `--full` scans several times.
- **Multipatch: a response that followed a moved one no longer points at a deleted response.** Moving a catch-all deletes it and adds a copy; the response whose previous link named it (often a master's) kept that link, and the check reported each as an ERROR, stopping `--full` after the auto-merge (490 on one load order). It is now saved in the Multipatch linked to the response before, where the game already has it.
- **`--redundant`: the replaced-by-later-plugins check reads each file once** instead of once per record it compares.
- **A plugin turned off in favour of one that is gone stays off while another decision still holds it.** Dallara Fort Frostmoth and Mills of Morrowind were turned back on because AnthologySolstheimPatched.esm was "gone": the mod now ships it as .esp, and both had also lost to Solstheim Tomb of The Snow Prince.esm. Once back on, they could not be turned off again while the AutoMerge held them. A winner active under another plugin extension now counts as present, and a recorded incompatible loss or a saved "turn it off" answer against a plugin still active keeps the plugin off.
- **A shared response the writer won't delete no longer has its neighbours re-linked past it.** When another file has the same response, `--fix` leaves it in place, but its neighbours' links were still moved to skip it as if it were gone (LDM - Context Matters, GOG stress run). The full run's early check now also counts such a planned delete as not repaired, so it no longer passes errors that only show up after the merge.
- **The merged dialogue order now follows the game.** Seen in game (dialogue trace): a response a later plugin changes keeps its place, whatever its new previous-response link says, and a new response whose previous one isn't loaded goes last, not first. The hidden-response check and the Multipatch moves use this order. A plugin that changes an existing response and links it after one of its own new responses (Improved Inns Expanded's bed questions, which looped back on every answer) has it moved there by the Multipatch, the same way. A moved response has a new id, so a voice add-on keyed by id (AI Voices) no longer plays the old line's voice for it.
- **mwinfoloop breaks a Choice loop after 3 repeats** (was 8).
- **mwcompanions keeps a companion roster.** Every loaded NPC with `companion = 1` joins it (kept in the save) and leaves it when it dies, is disabled or its `companion` is set to 0 (dismissed, or a mod's script); a moment off its follow package doesn't remove it. Warp Now and the left-behind warp use the roster; one seen not following for 10 s is marked waiting and isn't brought back until it follows again. Joins and leaves are logged with the reason. Only a roster NPC that has followed the player is ever warped: `companion = 1` alone is also set on NPCs not yet hired. The 10 s waiting timer starts over when a save is loaded (found by Codex).
- **A companion no longer backs off an enemy that is fighting you.** The "started three times in 10 s without a hit" back-off left the player alone with a troll; it now applies only to targets not after the player.
- **Tidy: a sound repair stays on its own file when an ASCII rename keeps both names.** With café.mp3 (tagged) and a different cafe.mp3, the tag strip was redirected to cafe.mp3 and cut its audio. Repairs follow a rename only when the rename happened, and a tag is stripped only while it is still there (reported by Codex).
- **Conditions the Construction Set compiled wrong are recompiled (script-fix patch).** `a + b + c >= 3` or `a - b < 30` in an if/elseif/while was shipped as `a b + c >= 3 +`: one side leaves two values, the game logs "Left eval"/"Right eval" (Warnings.txt) and the condition never works. A condition made only of variables, numbers and operators is checked in the shipped bytecode; the unchanged source is recompiled into the script-fix patch when MWRecompile's result differs from the shipped code only inside those conditions. On this install: AF_PettySoulsCount (AFFiliates_MG), AF_Flar_SmugglerScr (AFFresh), Sotha Sil Expanded's three secret-level lock scripts, Tribunal's TestMoveRock.
- **vortex_tidy said "Nothing to fix" with Lua repairs pending at medium confidence.** The default level patches only high-confidence fixes; the summary now counts scripts with medium ones and says to run with `--lua-level medium`.
- **`--full` always syncs master sizes.** Third-party plugins' stale master sizes were synced only with `--sync-master-sizes`, so saves updated right after a `--full` (`--update-saves`) still met "a file it depends on has changed" for plugins saved against older Tamriel_Data, OAAB_Data, TR_Mainland or Sky_Main. `--full` now adds the switch to every step; the safety checks are unchanged (no sync where the installed master is a different mod or its references don't line up).
- **`--update-saves` says "updated", not "repaired".** The saves weren't broken; they are brought up to the current load order.
- **Hidden-response check skips marker lines.** Responses filtered on an actor placed nowhere (`dialog placeholder` section markers such as "BEGIN CYRODIIL GREETING 7") never speak, so they neither hide nor are hidden.
- **Saveguard's swallowed-save report: one short line in MWSE.log.** It wrote the full save handler list (every mod and its priority, about 8 KB) into MWSE.log for each blocked save. MWSE.log now gets the error and the save name, and points to `MWSE\logs\mwsuite.log`, which keeps the details and the handler list.
- **Intruder key guard logs its line once per cell.** It re-checks on every menu close (so a key handed over in dialogue counts at once) and logged "you hold ... a key to ..." each time: 17 lines in one visit to Eight Plates. Now it logs again only when the cell or key changes.
- **luafix: `ref.tempData` and `mobile.animationController` get nil guards.** A1 now treats `.tempData` like `.data`: both are nil on a reference that can't hold Lua data (Stealth Overhaul's steal check, 2 errors in the 2026-12-10 06:19 run). New rule A8 guards `<mobile>.animationController.x`, which is nil while an actor's animation isn't loaded (Mechanics Remastered's spell cast handler, 4 errors). The player's own is left alone. RULES_REV 11.
- **Item transfer guard also covers `tes3.removeItem`.** Buying Game's restock removes items you sold a merchant, and merchants put sold armor on. Removing a worn piece fired the unequipped event with freed item data, and Static Set Bonus crashed reading it (Ra'Virr, 2026-12-10). While `tes3.removeItem` runs, the guard now clears item data the same way it does for `tes3.transferItem`.
- **Tidy: an ASCII rename never moves away a file that differs from the one already at the ASCII name.** Tamriel Rebuilt's Nord and Orc voices ship accented and ASCII folders with different audio; 22 MP3s went to Off. Now, when the ASCII name already holds different content, both stay with their plugin names and Tidy logs a WARN listing the files. Identical copies are still deduplicated (open issue 9). A file an update re-adds under its old accented name, after an earlier run renamed and repaired it, also stays now, with the same WARN.
- **Checker: a cell reference with a master index past the plugin's master list is reported.** It was dropped silently; now one WARN names the plugin, cell, reference and index, and the reference stays out of resolution (open issue 4).
- **GUI: a failed button or start-up is no longer silent.** Under pythonw Tk printed callback errors to an invisible stderr. The full trace now goes to `reports\gui-errors.log` and a dialog names that file (open issue 2).
- **Plant lights: trace lines removed.** The per-pick dimmer lines, the "no light node" line and the per-session pairing summary are gone now that the feature is confirmed in game. The startup message (Harvest Lights is on) and the warning after the scene-node retries stay.
- **Tidy's undo covers hard-linked copies inside a package.** When a file repaired in place is also linked under another name in the same package (Tamriel Data links textures into Extras), that name's original is kept too, and `--undo` restores both. Before, those names were reported as changed without an original (349 in Tamriel Data) and stayed repaired (open issue 8).
- **The GUI runs one job at a time.** A preview, a console run and a toolbar macro now share one slot, so a second tool can't start while another still writes the plan files. The plan-file snapshot is taken before the console starts, and a launch that fails frees the slot (open issue 1).
- **Tidy won't delete a package Vortex still deploys.** An OpenMW-only package listed in `Data Files\vortex.deployment.json` for this staging folder is kept, with a note to remove it in Vortex or purge first. Without a manifest, a Vortex-managed package gets a warning (open issue 3).
- **Luafix guards `activate`'s `activator`.** Rule A4 now treats `e.activator` in an `activate` handler as possibly nil (a script's Activate with no actor), and also finds handlers registered from another file by their `---@param e <event>EventData` comment. Tamriel Data's etherealActivate logged 27,047 errors at magic.lua:688 in one session (Forgotten Ways' Silent Cell); its other activator reads in magic.lua and behavior.lua are guarded too. Rules revision 10, so cached findings are worked out again.
- **Tidy no longer rescans a mod after a move that changed nothing.** An empty-folder removal or a `max_path_too_long.txt` list counted as a move, so the asset check scanned the whole mod again (Tamriel Data: a third scan of 171,935 assets). Only moves that rename a file or folder trigger that scan now; plan validation and real post-move scans stay (open issue 7).
- **Tidy leaves animation frames as authored.** A model naming eight or more numbered textures of one stem (a flip-book) no longer makes those frames world textures, so they get no TGA-to-DDS conversion and no mipmap repair. Inscribed Enchantments' 12,672 rune frames and Enhanced Detection's 3,279 effect frames were scheduled for both. Ordinary world textures, including a model's other textures, are unchanged (open issue 10).
- **Buying Game: contraband is marked while you barter** (mwpluginpatches, New Patches). Offering contraband to a merchant who enforces the ban ends the talk and adds a bounty, and Buying Game's Contraband tooltip shows only above its Mercantile thresholds. Each inventory item this merchant would report now gets a small red mark, like UI Expansion's stolen-from-this-vendor mark, using Buying Game's own check (smugglers, Alarm 0 and a Khajiit buying moon sugar are exempt). Open issue 18.
- **Immersive Travel: no corpses as passengers** (mwpluginpatches, New Patches). Immersive Travel copies random NPCs from the active cells as passengers, and dead actors were in that pool: the tax collector's corpse rode along. Its actor-list helper now leaves out dead, disabled and deleted actors; with none left the trip runs without passengers. Its files are not edited.
- **Immersive Travel bubble:** a timer tick right after a load no longer errors when the player or a held actor has no position yet (`attempt to index ... nil` at line 93).

## [0.99.3-beta] - 2026-12-09

Tests: 3.15 3232 passed, 44 skipped; 3.9 3269 passed, 7 skipped (also in mwdialog_version.TESTED).

### Fixed
- **Tidy preserves FOMOD source paths during layout planning.** Installer XML is parsed as XML, including attributes that contain apostrophes or entities. Declared sources stay in place even in Docs, Screenshots, and Textures. Unreadable installer XML leaves the package layout alone.
- **Scripted Item Stacks uses MWSE's exact-item equipment check.** It leaves equipped item data alone even when MWSE exposes it through different Lua wrappers. The inventory refresh and removal count are based on successful removals.
- **Script-fix reports show incomplete input.** Missing plugins appear in the console and report. A scan with no plugins exits with an error. Run the report separately from a write command.
- **Quest Tidy checks the contents of journal rows after an update.** It catches journal mods changing an existing row without changing the number of rows.
- **Plain paper keeps its ownership requirement after a partial pickup.** It reads the requirement before handing the item data to the inventory. **Float Fix** skips malformed hidden-object entries. **Companion Leveler** includes a creature's own spells without looking for an NPC race on it.
- **Redundant plugin diagnostics.** The tool names unreadable master lists when they prevent disabling plugins. A stale record for a plugin already active no longer stops the variant chooser from offering its former keeper.

### Clarified
- The item-transfer guard protects later general unequip listeners during wrapped Lua transfers. MWSE runs item-filtered listeners first. The MCM and log describe that boundary. The startup message for handler patches now distinguishes a missing startup handler from a later registration.

## [0.99.2-beta] - 2026-12-09

Tests: 3.15 3227 passed, 44 skipped; 3.9 3264 passed, 7 skipped (also in mwdialog_version.TESTED).

### Fixed
- **Script-fix reports leave the load order alone.** `--scriptfix-report` no longer re-sorts a split `[Exact]` group or repairs a cut-off `Morrowind.ini`. It writes the report with or without `--dry-run` and warns when a cut-off list limits the scan.
- **Tidy keeps FOMOD splash sources in mixed-content wrappers.** Loose loading screens move to the package's `Splash` folder. The installer, its declared files and folders, and the rest of the wrapper keep their relative paths.
- **Scripted item stacks no longer strips the item data of what you wear.** To let scripted items stack, it removed empty item data from carried items whose script has no variables, including the one worn. The engine gives every worn item item data and the equipment slot keeps pointing at it, so the slot was left pointing at freed memory. That item later crashed the game when it was unequipped, here a helm given to Jiub and taken back with UI Expansion while Static Set Bonus read the unequip event. Worn items now keep their data.
- **Crash taking an item a companion wears** (mwpluginpatches, New Patches). Taking a stack from Jiub that held his worn helm (UI Expansion's take, `tes3.transferItem`) unequipped it mid-transfer, and the unequipped event carried item data that had already moved. Static Set Bonus read it and the game crashed (an access violation, which `pcall` can't catch). While `tes3.transferItem` runs, the first unequipped handler now takes the item data out of the event, so no handler can read it; outside a transfer nothing changes. No mod's files are edited.
- **Quest tidy: a quest whose people are gone stays off the journal's quest list.** The quest was found and logged as hidden ("NTH_Hrisskar is off the quest lists"), but the list was trimmed only when the journal opened or a quest bookmark was clicked. Smart Journal and Better Questlist redo the list after that, which brought the quest back. The list is now trimmed again after each journal update when it has changed, and the first trim writes one line to mwsuite.log.

## [0.99.1-beta] - 2026-12-08

Tests: 3.15 3220 passed, 44 skipped; 3.9 3257 passed, 7 skipped (also in mwdialog_version.TESTED).

### Fixed
- **The log shim's start-up line cap now starts again on each loaded save** (shim v8). It counted lifecycle lines ("loaded", "initialized", ...) for the whole game session, so after the first load every mod's start-up lines on a later load went only to its own log under `MWSE\logs\`. The count is reset when a save loads, before other mods' `loaded` handlers run. `--play` upgrades shimmed mods to v8.

### Fixed (from the external v0.99-beta zip review)
- **`--redundant` turned off plugins that were in use.**
  - It read a dialogue line's cell filter (ANAM) as its speaker (ONAM). A greeting for an existing NPC got turned off as soon as it also named a cell. The test fixture had made the same mistake, which is why the tests passed.
  - It also missed uses in three places: a region's sleep-creature list, an NPC's AI activate target, and a placed object's owner, owner faction, soul or global. The orphan check now follows the same fields `--fix` checks for references to records that don't exist (DANGLING_FIELDS, CELL_REF_FIELDS).
  - A record whose ID appears as a string in an MWSE Lua mod now counts as used (`tes3.addItem{item = "quest_token"}`). An ID that Lua builds at run time still can't be seen.
  - The tests run the real `--redundant` and check the saved load order.
- **The Multipatch wrote two overrides for one placed reference** when the reference had two problems (its object was missing and its owner was missing). The output held a live copy and a deleted copy with the same FRMR. Fixes are now merged per reference, and a delete wins over removing fields. The summary counts that as one record. Each source cell is also split and indexed once, not once for every broken reference in it (100 broken references meant 100 splits).
- **Tidy no longer rewrites RLE splash screens without RLE.** A 24-bit RLE splash whose RLE saved under 10% was flagged ("saves only 1%") and rewritten uncompressed: the files got bigger and nothing on screen changed (293 files on the test install). An RLE splash that is otherwise fine is now left as it is. An uncompressed splash still gets RLE when that saves over 10%.
- **`vortex_tidy --undo` counted repair records as originals.** It also puts back the `Off\...\*.repaired.sha256` records the run rewrote, and counted those as originals. A 293-repair run reported "495 original(s) put back". Each record lists the hashes of the repairs our tools wrote for one file; the undo takes this run's hashes out and keeps the earlier ones, whose repairs are still in place (a record the run created is deleted). The message now says that on its own line. The files the undo puts back are unchanged.
- **Tidy moved FOMOD installer art with an XML entity in its name.** It treated `splash/A &amp; B.png` as a loading screen, because the path was read without decoding the `&amp;`. Declared paths are now decoded first.

### Fixed (from the v0.99-beta code audit)
- **`--redundant` orphans:**
  - An orphan stays on while any active plugin still needs it as a master. Before, a duplicate that was only found, not yet turned off (asked, skipped, keep both, report only), no longer protected its master, which was then turned off.
  - Of two orphans that copy each other, one stays on. Each was judged against the other and both were turned off, so the record went back to vanilla.
  - `--redundant-undo` is remembered as a keep. The next `--redundant` or `--full` no longer turns the plugin off again (an orphan, or a `--redundant-auto` duplicate).
  - A plugin that can't be read keeps its masters protected. If even its header can't be read, nothing is turned off in that run.
  - Of equally good keepers, a plugin is picked over an `.esm`, so a real duplicate is no longer filed as "master ITM" and left on.
- **`--redundant` variants:** the plugin another one was turned off for can't be offered for turning off in the same run (its records would then be in no active plugin).
- **`--redundant-undo`:** a plugin that is no longer in Data Files is listed as not found and stays in the record, instead of being reported as turned back on. A plugin brought back goes before XE Sky Variations and our merges, not only before our final patches.
- **A damaged `mwdialog_load_order.txt` is not rebuilt from Morrowind.ini.** When it and its backup are both there but list no plugins, the run stops (exit 2) and says how to recover. `--update-saves` already refused this.
- **Dangling links:**
  - A deleted record no longer hides a live record of another type with the same ID. Before, a deleted STAT `foo` made a door's key MISC `foo` count as missing.
  - An interior cell override keeps the winning header (lighting, water, region), not only NAME and DATA.
  - When the Multipatch already carries a cell, its references are merged with the new ones: persistent references before the one NAM0, temporary ones after it.
  - Removing an owner faction also removes its rank. Removing the last owner also removes the global that gated it. A moved reference keeps its destination cell (the MVRF part's CNAM).
  - The summary says "fixed (removed or redirected)": Tamriel Data renames point the field elsewhere.
- **The `--full` stop report** keeps an apostrophe in an ID (`Ra'Virr`, not `Virr`).
- **Lua:**
  - Companion Leveler innate list: the section goes into the scroll pane, not the border around it. A plain element's `getContentElement` returns itself, which was taken as a pane. Race abilities are listed too, and a failure reading the spells is logged.
  - Event-handler wraps (Robe-n-Hood, NPC Birthsigns): a rule that found no handler to wrap now says so in MWSE.log, instead of only "active".
  - Plain paper: taking part of an owned stack leaves the books still in the world owned.
  - Read Books Take: while the scroll window is open, only its own book is recorded, not other books' text that another mod asks for.
  - Plant lights: the method lookup is inside the `pcall`.
  - Float Fix: a hidden object listed twice in a hand-edited file shows once on the Hidden Objects page, so bringing it back and hiding it again act on both copies.

### Changed
- **The asset check says what answered each sound.** After the sound pass, one line counts the sounds taken from Tidy's record of the same staged file, from the asset cache, and read from disk, so a cache that should have been used and wasn't shows up as reads (MWManager PROPOSAL, section 1).
- **Pathgrid repair works out each placed model's triangle heights and wall test once**, not again for every path edge checked against it; same answers (a test compares 3,000 random cases with the old code), less work in dense cells (MWManager PROPOSAL, section 5).

---

## [0.99-beta] - 2026-12-08

Tests: 3.15 3200 passed, 44 skipped; 3.9 3237 passed, 7 skipped (also in mwdialog_version.TESTED).

### Changed
- **Temporary tracer (to be removed once the cause is found).** The Let There Be Darkness patch writes `LTBD trace` lines to `mwsuite.log`: at start, the rebuilt list it read, and on entering each rebuilt interior, whether LTBD's table entry is back and the cell's colours after LTBD. This is for Balmora, South Wall Cornerclub turning over-bright again. (mwcriminal's Take tracer found its cause and is off.)
- **Tested patches moved to their pages.** Companion Leveler: Innate Abilities (Interface), Robe-n-Hood: Companions Left Alone and NPC Birthsigns: Script Instance Guard (Gameplay), and Friends & Frens: Jiub's Journal Entry (Quests) left the New Patches heading. Settings are unchanged.
- **Suite menus renamed and sorted.** Every suite Mod Config menu is now named `MW Suite: <Name>` (for example
  MW Suite: Companions, MW Suite: Criminal, MW Suite: Exit Guard, MW Suite: Plugin Patches). Settings files keep
  their names, so no setting is lost.
- **New MW Suite: Suite Fixes menu.** The suite's own fixes, which are not tied to another mod, moved out of the
  Patches pages' General tabs into their own menu: Gameplay (Stuck Creatures, Seated NPCs, Scripted Items, Potion
  Drinking Sound, Empty Merchant Barter), Quests (Quest Tidy) and Interface
  (Shrines). The code and settings stay in mwpluginpatches and follow the same master switch, which is also on the
  Suite Fixes Gameplay page. Plugin Patches now lists other mods' patches only, and the General tab is gone. In
  the combined MW Conflict Tools menu, Suite Fixes is its own tab after Patches.
- **List pages work one way.** Lists the player adds to in game are now the standard two-column exclusions page
  (shared `suitelistpages.createEntryPage`): click an entry to take it off, click it again to put it back.
  - mwfloatfix **Hidden Objects**: any hidden object can be brought back, not only the last one (the "Bring back
    the last one" button is gone). It shows or hides at once if its cell is loaded.
  - mwcriminal **Blacklist**: the per-row Remove buttons are replaced by the same page.
- Read-only lists use the paged list (100 to a page, Previous / Next):
  - Plugin Patches: the known typo fixes moved from under the Typos switch to their own **Known Typos** page.
  - mwconsole **Commands**: grouped by the mod that adds each command, instead of one long block of text.
- **deploy.py** (developer tool) refuses only while Morrowind is running; a running MWManager no longer blocks it.
- **MCM review fixes and Command Spells moved to Companions.**
  - mwconsole **Commands**: rows are sorted by mod (case-insensitive), then by command, so each mod has one header.
  - mwcriminal **Blacklist**: every label ends with its key, `Door (Balmora) [ref:balmora|door_a|1,2]`, so two doors
    with the same name never share one entry or show on both sides.
  - mwfloatfix **Hidden Objects**: when two entries have the same label, the later one gets ` #2`, ` #3`..., so
    neither drops out. If the list pages can't load, the log names both pages.
  - Entry pages (shared `suitelistpages.createEntryPage`) say that the list on the right only shows entries taken
    off during this game session.
  - Stale wording: the Plugin Patches master switch mentions MW Suite: Suite Fixes; mwcriminal says "Blacklist page"
    and "Detection Plugins page" / "Settings page" instead of "tab"; mwconsole's user-script messages and
    mwhangwatch name the "MW Suite: ..." menus; Teleport Guard says "Doors page".
  - **Command Spells: Quest Hand-Off** moved out of MW Suite: Suite Fixes (Quests) to its own **Command Spells**
    page in MW Suite: Companions, before Credits. The setting itself stays `commandHandOffEnabled` in the
    mwpluginpatches config, so it still follows the Plugin Patches master switch; closing the Companions menu
    saves it. Without mwpluginpatches the page is left out and logged once.
- **Companion Leveler: sturdier Ability List hook** (mwpluginpatches), when Companion Leveler is
  detected. The Innate section is added through the wrapped `createWindow` as before. If that function is gone, the
  suite listens for the Ability List menu (`kl_abList_menu`) opening instead and uses `abList.reference`. The list is
  found by Companion Leveler's named parts: the scroll pane inside `kl_abList_block`, else the parent of a
  `kl_abList_listItem_<n>` entry, else the old fixed child path. If none finds a list that can take labels, the suite
  logs once (with Companion Leveler's `tables.version` as information) and leaves the Ability List alone for the rest
  of the session. An "Innate:" heading already in the list is not added again.
- **MWSUITE-README updated** for the menu changes since the `MW Suite:` rename: the standalone `MW Suite: <Name>`
  menu names, Command Spells on its own page in MW Suite: Companions (no longer under Suite Fixes), the note on entry
  pages that the list on the right resets each session, console Commands sorted by mod, Blacklist labels with their
  key, and "page" instead of "tab" for the Doors and Detection Plugins pages.
- **The plugins the tools generate are declared once.** `mwdialog_ourplugins.py` holds each name (Multipatch,
  Placeholder, MWScriptFix, AutoMerge, ESM fixes, Cell Fixes, Performers) and the order they load at the end of the
  load order; every other module reads it, and a test fails if a name is spelled out anywhere else. The patches,
  every recorded merge and a leftover AutoMerge from an earlier run are no longer input to anything: `--auto-merge`
  doesn't read or list them (and now knows the whole tail, MWScriptFix included, loads after the merge), `--redundant`
  and the merge plan never take them as a candidate, a kept partner, a master's dependent or a user of a record,
  `--cell-conflicts` skips every recorded merge, and `--restore-all` leaves the AutoMerge alone.
- **`--redundant` explains each question right before it.** Every question an interactive run asks is preceded by
  its "why:" line and the comparison of the plugins (load-order position, records, shared, identical and
  differing records); the report above it lists only the plugins it won't ask about, and a report-only run still
  describes every candidate.
- **`--redundant` never turns off a master.** A master file (.esm, .omwgame) is never a candidate, never offered
  as the one to switch off and never named as the kept partner. A plugin whose records are only identical to a
  master's is reported as ITM, dirty data for `--clean`, not as a pair with the master.
- **`--sort` says what will really run afterwards.** The follow-up (`--fix --multipatch`) is for a standalone
  `--sort` only; the sorts inside `--full` and the sort `--auto-merge` runs when it rebuilds an existing merge
  carry `--no-follow-up`. The old message "so --fix and --multipatch run (to be safe)" is gone: inside `--full`
  the sort now says "--fix and the Multipatch run once, at the end of --full".

### Fixed
- **mwcriminal: the Take button on an owned book is red again, not grey.** In game the UI palette's `negative_color` and `positive_color` read flat grey (0.5) although Morrowind.ini sets them (traced); the tint now uses `health_color`, which loads with the same default red. The UI Expansion stat-damage line uses `health_color` and `header_color` the same way, read when shown. The temporary Take tracer is off.
- **mwpluginpatches: Robe-n-Hood leaves companions alone**. Robe-n-Hood deleted a hood the player gave Jiub, because it spares followers only while they follow; its mobileActivated and weather handlers now skip every NPC whose `companion` is 1.
- **`--fix` puts down floating small statics that have no collision.** The fixture check measured each static by its collision mesh, so a no-collision one (the Seyda Neen chargen oar, marked NCO) had no size and was skipped without a word. The object being put down is now measured by its visible mesh (loose items too); what it rests on is still judged by collision.
- **Exit Guard no longer writes an exit save during character creation.** The game refuses saves until the player leaves the census office (CharGenState -1); Save Before Exiting now skips the save then and just exits. The exit notice and the exit save line (written, or did not go through) now go to MWSE.log instead of mwsuite.log.
- **The plain-paper scan no longer lets a mod's handler for one specific book see the scan's text read.** MWSE runs `bookGetText` handlers filtered on a book before unfiltered ones, so the suite's unfiltered blocker could not claim the event first. On a new game the load cleanup in readBooksTake scanned every scroll, Astral Pocket's handler for Nelas's note updated its quest journal before chargen, and Smart Journal errored in that update. The scan now also registers the blocker filtered on the book it reads, for the length of that read.
- **`--update-saves` keeps a running global script on its reference.** A save stores the reference a running global script is attached to (RNAM) by plugin position, and the repair renumbered cell references but not this one, so after a load order change the game warned "Unable to locate reference for global script" (seen with ElayneUQOPCEnemy from Quests for Clans). It is renumbered now (4-byte and 8-byte forms; a script with no reference is untouched) and dropped when its plugin is gone. The report also lists a script attached to a reference that doesn't exist; saves already renumbered by an earlier run keep that stale value (the original is in the update-saves backup).
- **`--play` never turns a plugin on.** The automatic re-enabling at the start of a run (a plugin `--redundant` or `--fix` turned off whose kept plugin or winner is gone) and the automatic repair of a cut-off Morrowind.ini (`--add-all-esp --sort`) are skipped when `--play` is on the command line; other runs are unchanged.
- **The Multipatch now removes references to records that don't exist from a plugin the master-mismatch guard rates "made for a different master".** The guard dropped every item fix for such a plugin, including the dangling fixes that only become Multipatch override records, so e.g. the Sky weapons in Price Balance for Tamriel.ESP kept their missing enchantments and scripts and the game logged them in Warnings.txt. Those dangling fixes are kept now; in-place edits for such a plugin are still dropped.
- **`--redundant` no longer turns a plugin back on while the plugin it was kept for is still installed, and a plugin turned back on never lands among the generated patches** (it goes in before them), so `--play` isn't refused with exit 6 (bad sort).
- **`--full` no longer stops on errors the last passes repair:** an .esp that places an object a later plugin defines (defined early in the ESM fixes patch), and references to records that don't exist that the Multipatch removes with override records; a master that places such an object still stops it.
- **Crash when Immersive Travel seats a passenger.** The Friends & Frens lore patch read a script variable from
  Immersive Travel's clone of a Friends & Frens NPC (Jiub) before the clone had a script instance, and the engine
  crashed (ScriptRecord::getLocalVarByName). A new shared `suitescript.context` checks for a script instance first;
  the Friends & Frens, Kill Merta and Shrines patches, mwcriminal, mwperformers and mwscriptfix use it.
- **Crash when activating an NPC with NPC Birthsigns installed.** NPC Birthsigns read the `companion` variable of an NPC whose script had no instance attached, and the engine crashed (ScriptRecord::getLocalVarByName). A new mwpluginpatches patch skips its activate handler for exactly that NPC, using `suitescript.context`.
- **Tidy picks out loading screens in a wrapped `Splash` folder, and every splash is made the same way.** Images in a `Splash` or `Splashes` folder at the root or inside an archive wrapper (up to two folders deep) go to the mod's `Splash` folder before any screenshot or extras rule (73 JPEGs in a wrapper's `splash` folder had been filed as screenshots, leaving the mod with nothing to deploy); images a FOMOD declares stay put, a taken name keeps its custom screen (`name_01`) and an identical copy goes to Off. The asset check writes each splash as a 24-bit TGA without alpha, the longer edge at most 2048 (tall images too, aspect ratio kept), RLE only when it saves more than 10 percent; 16-bit TGAs with alpha, which slipped through reused staging, are converted, and a retry with the same source reuses the TGA already there instead of adding a copy.
- **`--full`'s stop says what it did and did not do.** The error gate is unchanged; when it stops, the report now says plainly that automerge is still pending (skipped), and groups the errors by plugin, installed master version and repair: queued for the last `--fix`, declined (a repair held back because the plugin was made for a different master and the repair could point at the wrong object, with the reason), unresolved (ids listed), or left for you to decide. A plugin that looks obsolete is named with its active dependents before it is suggested for deactivation (never an `.esm`). A stale master reference is remapped only to one same object in the same cell, otherwise the edit is removed and the report says why. A renamed enchantment or script is inherited from the master; an item no other record defines keeps the item and loses only the dead pointer, with its active references listed before its record is offered for removal. The grouped report shows on every stop (not only when fixable errors are set aside), and the errors are classified once per stop.
- **Animated Containers animates again with the MWCA interop stub active.** Since the stub began to load (Dec 7), Animated Containers Rewritten 0.6.2 imported the OAAB and Garden of Dreams rows and stopped its startup on a setting its own config never defines (`log_settings`); no container got animation info and mwse.log filled with "had a container state flag but no animation information". The stub now adds an empty `log_settings` before Animated Containers starts.

### Added
- **Jiub's journal entry says he joined.** Friends & Frens leaves Jiub's quest at its first entry (go and find him) until the cliff racer hunt is done. A new mwpluginpatches patch shows a 'joined' text for that entry once his `companion` variable is 1, remembered in the save; the stage is not moved. `textFixes.addJournalSwap` is the new shared hook: a conditional journal text swap that redraws the journal book like a typo fix, and registers the journal hook even with typo fixes off.
- **References to records that don't exist are removed.** `--fix` reports every field that names a record no
  plugin defines (an enchantment, script, inventory or leveled-list entry, spell, faction, head or hair, sound, AI
  package target, or a placed reference's owner, key, trap or soul) as an ERROR, and the Multipatch removes it with
  an override record that keeps the record: Price Balance for Tamriel's Sky weapons lose their broken enchantments
  and scripts, and the Trotrang longbow gets back the enchantment Price Balance SHotN gives it. Mods are no longer
  edited for these (the enchantment, script and inventory fixes used to rewrite the `.esp`), so nothing is asked.
  A placed reference in a master whose object doesn't exist is deleted in a CELL override. An NPC's class or race,
  a body part's race, sound generators and dialogue cell filters are only reported. `--fix` and the Multipatch end
  with "N dangling reference(s) removed in M record(s); K report-only".
- **`--redundant` finds patches for mods you don't have.** A plugin whose every record is ITM, or new and used by
  nothing else in the load order (no cell places it, no list or container holds it, no script, dialogue result or
  speaker names it), is disabled automatically in every mode (`--redundant`, `--redundant-auto`, `--full`), without
  asking; interactive runs list it instead of asking. It stays undoable with `--redundant-undo`, and a remembered
  "keep it" choice still wins. The listing names some of the unused records and, for a name like
  "<mod> - Script Fix", says whether that mod is installed (the name is only a hint, never the reason). Each run
  writes `mwdialog_unneeded.txt` (in the tools' generated folder, next to `mwdialog_redundant.txt`): the plugins
  disabled as unneeded, each with why, its records by type and the name hint, and the orphans that were kept and
  why. The redundant step ends with one summary line, "N mods disabled as unneeded" ("1 mod disabled as unneeded",
  also "0 mods disabled as unneeded"), and `--full`'s final summary repeats it when the redundant step ran. A dry
  run (which writes no report) or `--preserve-saves=strict` disables nothing, so the line says 0. Masters,
  this tool's own plugins, plugins other plugins need as masters, and plugins that add a type whose uses aren't
  followed (body parts, races, classes, skills, magic effects, regions, cells, land, pathgrids) are never offered.
- **`--redundant` turns off the modular pieces of a combined plugin.** A plugin whose every record is ITM or a
  byte-identical copy of the same record in other active plugins is redundant even when the copies are spread
  over several of them (Price Balance for Tamriel covers Price Balance Tamriel Rebuilt and the Extras pieces): a new
  "covered" class, high confidence, so `--redundant-auto` and `--full` turn it off without asking and an
  interactive run asks, naming the covering plugins and how many records each holds. It used to be a
  medium-confidence question, never automatic. The combined plugin stays: when pieces and combined plugin cover each
  other, the pieces go, smaller first, and each plugin is re-checked against what is still on (a ring of plugins
  each covered by the others loses only one). One record that differs or that only the plugin has keeps it
  (Price Balance SHotN). Never a master, this tool's own plugin, a plugin another one needs as a master, a
  Lua-named plugin or a remembered keep-both. `--redundant-undo` puts it back, and it comes back by itself when any
  one of the plugins covering it is gone. Listed with the redundant plugins, not in `mwdialog_unneeded.txt`; the
  "N mods disabled as unneeded" line still counts only the unused-records class. A dry run no longer writes
  `mwdialog_unneeded.txt`.
- **Companion Leveler: innate abilities and powers** (mwpluginpatches). Companion Leveler's Ability
  List reads only its own kl_ab_* class abilities, so a companion whose record carries powers and abilities (Juib)
  showed none there while the console's selection details listed them. The suite wraps the menu's createWindow
  and adds the actor's own abilities and powers under an "Innate" heading, for every companion; read only.
  Companion Leveler's files are not edited. Not tested in game.
- **Floating fixtures (`--fix`, exteriors).** Small statics left hanging when a mod their plugin doesn't know
  lowered or removed what they sat on are put down in Cell Fixes, like loose items (the Seyda Neen chargen dock's oar:
  Damp Little Squat set it on the vanilla dock, Ports of Vvardenfell rebuilt the dock 24 units lower). Only a
  static at most 256 units across, that rested on something where its author put it (so ropes, signs and chimneys
  that hang on purpose are never moved), not moved by a later plugin, and at most 64 units down. Mesh replacers
  that no longer meet (a chimney beside a new roof) are not handled. Each static put down is listed in
  `mwdialog_cell_fixes.txt` (a `floating fixture` line), not only on the console.

## [0.98.4-beta] - 2026-12-07

Tests: 3.15 3022 passed, 44 skipped; 3.9 3059 passed, 7 skipped (also in mwdialog_version.TESTED).

### Fixed
- Other mods' Lua modules are looked up by the lower-case name MWSE's `require`/`include` store them under; the
  mixed-case keys never matched. mwcompanions now sees Attend Me's followers, actions and teleport (with Attend
  Me's "teleport followers" on, mwcompanions no longer warps the same companions as well) and More Attentive
  Guards' escort; mwpluginpatches `etheralGhostsSolid` follows Etheral Ghosts' live list and switch; the MWCA
  interop stub and mwconsole's More Console Commands tables are found by `include`. Tests use MWSE's lower-casing.
- mwpluginpatches `plantLights`: the light's own walk over its affected nodes is gone (it read list fields MWSE
  doesn't have and found nothing); `detachDynamicLightFromAffectedNodes` unlinks the light, then it is taken off
  its parent and deleted with `deleteDynamicLightAttachment(false)` as before.
- mwcompanions: the 50-line limit on friendly-fight log lines counts per load, not per session. mwcriminal reads
  Essential Indicators' ownership color once per load instead of on every locked target.
- `--update-saves` and `--sort` share one reader for `mwdialog_load_order.txt`.
- `--update-saves` (0.98.3 audits): the plugin list is settled before anything else runs, so an empty load order
  file is no longer rebuilt from a possibly stale Morrowind.ini first. A load order file that is there but empty or
  unreadable (its backup too) is refused with exit 2 and nothing is written; Morrowind.ini is used only when there
  is no load order file at all. Every listed name must be a plugin file (`.esp`/`.esm`/`.omwaddon`) in Data Files,
  not a folder, and listed once. Using the backup is said. An unreadable file no longer stops with a traceback.
- mwexitguard: only exit saves the guard named (`exitsave_YYYYMMDD-HHMMSS.ess`) are pruned; a save named
  `exitsave_<something else>` by hand is never deleted.
- mwpluginpatches `etheralGhostsSolid`: a watched ghost that is no longer this patch's (the patch or Etheral Ghosts
  switched off, or taken off its list) leaves the watch list and the timer stops; one we made solid that Etheral
  Ghosts still lists is ethereal again. A ghost already solid isn't probed for walls again each second.
- mwpluginpatches `readBooksTake`: a note joins Book Worm's list when the scroll window shows it (its text asked
  for while the window is open, or up to a second before it opens), not whenever another mod asks for its text.
  Notes are recorded even when mwcriminal's interop is missing (only the take needs it).
- mwcompanions: a knocked-out companion's recovery waits only for a living enemy on the player's hostile list; the
  engine's combat flag alone (with nobody listed) no longer holds it off forever.
- mwcriminal: taking a book as plain paper when only part of a world stack fits leaves the rest in the world
  instead of deleting it; the theft is valued at what was taken.
- mwperformers: the Bards of Bardenfell silence checks the bard again before it streams the silence and before it
  claims a track, so a bard killed or disabled after the cell scan no longer keeps the inn quiet.
- mwpluginpatches: an old "off" for the Water Life fish QuickLoot skip (`abotFishQuickLootEnabled`) carries over to
  the scripted-corpse skip that replaced it, unless that one was already set; the old key is dropped.

## [0.98.3-beta] - 2026-12-06

Tests: 3.15 3018 passed, 44 skipped; 3.9 3055 passed, 7 skipped (also in mwdialog_version.TESTED); the luafix and lupa suites also pass on 3.14.

### Changed
- mwperformers: when Bards of Bardenfell is detected, a bard in the interior you load into or enter no longer
  sings over a second song. A music mod that starts its own track on every load, cell change and track change
  (MUSE: its Empire playlist matches every "Seyda Neen" cell, Arrille's Tradehouse included) played over the
  bard, because it streamed past the silence track Bards of Bardenfell streams to keep the background music
  quiet. The performers module now scans the cell once on load and cell change for a living, enabled bard
  (a script named ...Bard_script), streams abot\10sec_silence.mp3 once about 0.5 s later, and answers
  musicSelectTrack with the same silence, claimed, while he is there; combat music is left alone. Always
  on, no setting, nothing per frame; no MUSE or Bards of Bardenfell file is edited. By dej (dejunai).
- The plugin-read cache (`read_plugin_bytes`) now keeps up to 640 MB of `.esm` (and `.omwgame`) files
  in memory, keyed by path, size and date. ESPs are still read through the same function but are not
  kept, so a late large master (TR_Mainland.esm) is not crowded out. `--clean`, Cell Fixes, merge,
  `--redundant` and the other full-plugin readers share this cache. A write, including a merge written
  through a temp file and `os.replace`, drops the cached copy so the next read is never stale.
- mwcriminal: when Essential Indicators is detected, the locked-target crosshair tint no longer uses a
  brownish orange. With "Tint the crosshair on locked things" on, a locked door or container that is a
  crime to open (owned, and the player does not have access, including a faction thing left at rank -1
  for a non-member; the same rule as stealing) uses Essential Indicators' ownership red, the same color
  as stealing. A lock that is not a crime to open stays white, including an owned lock the player has
  access to (Essential Indicators would otherwise leave those red because they have an NPC owner) and
  a lock whose key the player carries (in inventory or on a supported keyring): in vanilla, using the
  key is never a crime. Tests: `tests/test_mwcriminal.py`.

### Fixed
- mwpluginpatches `animatedDialogueGuard`: when Animated Dialogue is detected, the game no longer crashes during
  its opening camera move toward a speaker whose greeting starts a fight (Samarys Tomb Guard from Better Bounties,
  2026-12-06 10:02 and 10:25 PM PT). Animated Dialogue gathers the particle controllers and flickering lights in range
  when the dialogue menu opens and updates them on every render frame; the guard's greeting runs `StartCombat Player`,
  the engine takes the torch flame in his hand (a `SuperSpray` particle node) out of the scene, and the next update
  read its missing parent (Morrowind.exe+0x2e80ac). While MenuDialog is open, a render handler that runs before
  Animated Dialogue's drops each cached particle controller (particle and storm lists) whose target is gone or has no
  parent, each particle entry whose reference or scene node is no longer live, and each flicker light with no parent;
  the same pass runs once after its dialogueStarted. Property reads inside pcall only; nothing runs outside dialogue.
  On by default (Patches, Animated Dialogue), one mwsuite.log line per item dropped (at most 50). Animated
  Dialogue's modules are looked up under the lowercased name MWSE's require stores them by (the first build
  looked up the exact-case name, found nothing and switched itself off on the first frame, 2026-12-06 10:45 PM
  PT). An entry that can't be read is skipped with one log line; only a truly missing table switches the guard
  off, with one line naming what is missing. On load, before the old cell is unloaded, one mwsuite.log line
  reports Animated Dialogue's fill light and cache sizes; a fill light still on a speaker is taken off through
  its own controller (removeLight), and its flicker, particle and storm caches are emptied (a reload right after
  a dialogue crashed in the engine's light detach at Morrowind.exe+0x2f37e8). Animated Dialogue's files are not
  edited. Tests: `tests/test_animated_dialogue_guard.py`. By dej (dejunai).
- mwpluginpatches `plantLights`: a plant's own light is no longer removed with `deleteDynamicLightAttachment(true)`.
  That call has MWSE dereference `light->parentNode` with no null check, which can leave a stale light in the
  engine's dynamic-light list and crash during a later draw (2026-12-06 10:02 PM PT, talking to a tomb guard:
  MWSE.dll wrapped a null-vtable access in Morrowind.exe+0x2bb7xx as 0xC0000409). The light is now unlinked from
  the nodes it lights, taken off its parent, and removed with `deleteDynamicLightAttachment(false)`;
  `updateEffects` is called after a light is attached or removed, the same rule as `gitdWindowLights`. A picked
  or unloaded plant still loses its light, and a regrown one still gets it back. No third-party Lua is edited.
  Tests: `tests/test_plant_lights.py`. By dej (dejunai).
- `--play` no longer refuses a plugin that still loads before the Multipatch (PLAY_REFUSED 6 sort_needed)
  when only its file date changed. The ESM fixes patch loads early on purpose, right after the masters, but
  the check took it for the start of the patch block, so every changed .esp counted as mixed in among the
  patches. The block now starts at the first of the final patches (the Multipatch and the generated patches
  that load with it); an .esp listed among them, or dated after them, is still refused. By dej (dejunai).
- `--update-saves` takes the plugin list from `generated\mwdialog_load_order.txt`, not from Morrowind.ini.
  The ini is only written from that list at `--play` or when a run changes it, so a list Vortex or the 32,767-
  character section limit had cut off made it fit saves to a plugin list that left out a plugin still on
  disk. The ini is read only when there is no load order file; one line says when the two lists differ.
  By dej (dejunai).
- mwcompanions: a companion is never in combat with the player, and a knocked-out one can no longer keep the player
  "in combat" so that he never gets up. Jiub, knocked out in a fight (2026-12-06, about 9:50 PM PT), stayed down for
  7 minutes and the player kept registering a hostile: Jiub himself. A knocked-out companion is put on a wander package,
  which the follower check reads as "told to wait", so while he was down the player's hits and splash on him were not
  treated as friendly fire, the engine counted them, turned him on the player and listed him as a hostile, and the
  recovery that waits for the player's fight to end waited for a fight that only he was in (it retried every 3 s, and
  ended only when the fight was cleared from the console). A knocked-out companion now counts as the player's side
  (core.isPartySide, core.isCollapsed). With Friendly Fire protection on, combatStart between the player, the
  followers and the knocked-out companions is blocked, and a fight that still starts is ended on the next frame (the
  others are not called to join it). Knocking out, and the recovery timer, end any fight he has with the player,
  reset his friendly-fire count and take the player out of combat when only the player's own people kept them in it;
  the recovery now asks whether a living enemy is still on the player's hostile list, so a real enemy still holds it
  and nothing else does. The same check ends a downed escort's wait. No per-frame code; one mwsuite.log line per feud
  ended or blocked (at most 50 per load). Tests: `tests/test_mwcompanions.py`. By dej (dejunai).
- mwcompanions: a companion left behind when the player takes a door while it is in a fight is brought back. The
  engine only takes a follower through a door when it is not fighting, so one that was (Jiub, at the Thelas Ancestral
  Tomb door, 2026-12-06 7:13 PM PT, with the Warp switch on) stayed in the exterior; its cell unloaded, so it was in no
  friendlyActors list and no loaded cell, and the 1-second sweep never saw it. Even loaded, a companion in a fight is
  never warped. The sweep now also looks at the companions kept in the save as following: one in another cell than the
  player (one of the two an interior) for two sweeps in a row is warped behind the player, whether or not it was in a
  fight, and the frozen fight is ended so its follow order is given back. A companion knocked out (the player goes
  back for it), told to wait, or an Attend Me companion is left alone. A companion with no AI package at all that
  still counts as in a fight, far from the player (the same state in a cell that loaded again), has that fight ended
  so it follows and warps. Needs the Warp switch. Tests: `tests/test_mwcompanions.py`.
- `plainpaper`: reading a note or letter no longer files it as plain paper. A real `bookGetText` carries only `book`
  and `loadOriginalText`; `text` is nil unless a handler sets one, and the cache filled on the player's own read took
  that nil as empty text, so every scroll the player opened (Elone's Directions to Balmora,
  `bk_a1_1_elone_to_Balmora`) was cached as a blank sheet. `readBooksTake` then kept it off Book Worm's list ("plain
  paper never joins"), and its tooltip, tile and load cleanup stripped Book Worm's "(Read)" from the name, so no
  scroll got the tag after 7d831e0. A real read now asks `loadOriginalText` (event off, nobody else sees it) and files
  nothing when the text can't be had. `readBooksTake` logs one line when a note is added to the list. Tests:
  `tests/test_read_books_take.py` (the stubs now give the event the real shape).
- When Book Worm is detected, mwpluginpatches `readBooksTake`: notes and letters are marked read on the unclaimed `bookGetText`
  itself, not only when it is paired with `MenuScroll`. The earlier fix still waited on the scroll
  window or a one-frame later check; `menuExit` (added in the 0.98.1 audit) could clear the book
  before that, and a later open can show stored text (`tes3ui.showScrollMenu`) without firing
  `bookGetText` again. Elone's Directions to Balmora (`bk_a1_1_elone_to_Balmora`) was opened, was
  counted by Morrowind Achievements, and still never joined Book Worm's list (save at 6:50 PM PT).
  Plain paper and magic scrolls stay off the list. Book Worm still applies the "(Read)" suffix on
  the tooltip, not the inventory name. Tests: `tests/test_read_books_take.py`.
- When Seph's Enemy Bars or HUD Companion Health Bar is detected, mwpluginpatches `koCompanionBars`: the frame
  handler that adjusts a knocked-out companion's bar now runs inside `pcall` and returns nothing, so an error or a
  non-nil return cannot hide the event from later handlers or repeat every frame while a companion is down. A stored
  handle that raises, or a handle factory that fails, is dropped instead of leaving the frame handlers registered.
  Tests: `tests/test_ko_companion_bars.py`.

### Added
- When Etheral Ghosts is detected, mwpluginpatches `etheralGhostsSolid`: a ghost from the mod's list (it makes every
  one ethereal on activation, so a ghost chases you through walls) becomes solid, `movementCollision = true`, once its
  health is below a share of its base health (15% by default, an MCM slider from 0 to 50) and when it dies, so a
  corpse no longer sinks through the wall or floor it died in; a ghost killed in one hit too. Above the share it stays
  ethereal, in combat as well. It is ethereal again if it heals back above the share. A hurt ghost still alive that
  is inside a wall (rays along the six axes whose first surface is a triangle's back) stays ethereal and is checked
  again each second until it is in the open, so it is not trapped; a dead ghost turns solid at once. Event-driven
  (`damaged`, `death`, `combatStarted`, and `mobileActivated` at a priority below Etheral Ghosts' own handler so it
  cannot undo this on a cell re-entry or load); the only timer runs while a hurt ghost exists. It reads Etheral
  Ghosts' own config (its ghost list and its on/off switch). New Gameplay > Etheral Ghosts tab, switch on when the
  mod is installed. Etheral Ghosts' files are not edited.

## [0.98.2-beta] - 2026-12-06

Tests: 3.15 2963 passed, 44 skipped; 3.9 3000 passed, 7 skipped (also in mwdialog_version.TESTED); the luafix and lupa suites also pass on 3.14.

### Changed
- mwpluginpatches: Typo Fixes moved off the Quests page to its own **Typos** page of the Patches MCM, right after
  Quests (the switch, its setting and its label are unchanged). Under the switch the page now lists every known
  typo fix by mod, then topic: the wrong text, then the corrected text, with (yours) after fixes from
  `mwpluginpatches_typos.txt` and [Not detected] after a plugin that is not in the load order. It pages 100 to a
  page with Previous and Next, reads `typos.txt` and the user's file only when the page is opened (and again only
  if either file changes), and says so in one line when `typos.txt` is missing or lists nothing, or when the switch
  is off. `suitelistpages` can now put a list on an existing page and read a source that is not a JSON file.
- mwpluginpatches: the Quests, Startup, Interface, Gameplay and Performance pages of the Patches MCM now have a
  row of sub tabs, one per mod, sorted by name, each showing only that mod's patches (Friends & Frens, Immersive
  Travel, UI Expansion and so on). A **General** tab comes first on a page that has patches not tied to one mod
  (Quest Tidy, Stuck Creatures, Shrines, Scripted Items and similar). QuickLoot: Empty Scripted
  Corpses has its own More QuickLoot tab. Only where a patch is shown changed: each switch, default, label and
  detection gating is as before, and a tab for a mod that is not installed is still listed. If building the
  tabs fails, every patch on the page is shown.
- When More QuickLoot is detected, a dead creature that carries nothing and whose script has an OnActivate block no
  longer opens More QuickLoot's empty menu, so a normal activation reaches its script. This used to be only Abot's
  Water Life fish, crabs and snails (a pinned list of 8 scripts); it now covers any plugin's creatures, with
  nothing listed by name. The script is checked once, from its compiled code (the OnActivate opcode), and the
  answer is kept. A creature with anything in its inventory, a restocking stack included, still uses QuickLoot.
  The patch is **More QuickLoot: Empty Scripted Corpses** on its own **More QuickLoot** tab of the Gameplay page,
  and its switch is a new setting (on when More QuickLoot is installed).
- The Multipatch's header description ends like the other generated patches': "generated by mwdialog_check.py.
  Load it after the mods (--sort places it)." instead of "Load this LAST". The next build writes the new text.
- mwconsole: the Console tab's "Quick toggle keys" category and master switch are now **Console Macros**, so they
  are not confused with Morrowind's own quick keys (the 1-9 item and spell slots); the description says so. The
  keys and the saved setting are unchanged.
- mwguard: **Timestamp MWSE.log Lines** and **MWSE.log Timestamp Style** moved from the Lua Profiler tab to
  **Memory & Hang Log**, the first tab of Guard & Hang Watch, so they are not taken for profiler settings. They
  still prefix every MWSE.log line written through `print` / `mwse.log`. The saved setting and its default (off)
  are unchanged.

### Added
- When Seph's Enemy Bars or HUD Companion Health Bar is detected, mwpluginpatches `koCompanionBars`: the bar of a
  companion mwcompanions has knocked out shows 1 health instead of the 10000 it is held at while down (the 10000,
  which keeps splash damage that can't be blocked from killing the companion, is not changed). mwcompanions now fires
  `mwcompanions:collapsed` and `mwcompanions:recovered`; only while someone is down, low-priority `enterFrame` and
  `activationTargetChanged` handlers fix a bar that shows exactly that companion's health and base health, and the
  health in Seph's name label. New Interface > Seph's Enemy Bars tab, switch on when either bar mod is installed.
  Neither mod's files are edited.
- luafix HK1 (new rule family HK, hotkey patches): a `keyDown`, `keyUp`, `mouseButtonDown`, `mouseButtonUp` or
  `mouseWheel` handler that does world work (a closest-reference search, a teleport, a spawn...) and never asks
  whether a menu is open now returns at once in menu mode (`tes3ui.menuMode()`). Pressing a key to bind it in
  an MCM no longer fires other mods' hotkeys: it crashed the game on 2026-12-06 when Abot's Smart Intervention
  (Shift+Z) ran `tes3.findClosestExteriorReferenceOfObject` while the QuickLoot MCM was waiting for a key. Left
  alone: a handler that already checks the menu state, one that works with menus or key binding, one that
  serves other events too, an MCM file, and one that only reads, logs or shows a message. Code luafix can't see
  is a medium finding (`--level medium`). Run luafix to apply; `skipRules` can turn it off.
- luafix lists every Lua file it could not read, decode or parse in a section after the findings
  (and in the `--json` output), with the path relative to the scan root, a short reason (parse error,
  decode error, could not be read, too deeply nested) and a count. The plan header counts them too.
  A read or decode error no longer stops the rest of the run. A file that parses is not listed there.
- For wrappers such as MWManager: `companion_copies.txt` can live in a caller's folder
  (`mwdialog_voicecarry.RULES_DIR` or the `MWDIALOG_COMPANION_COPIES_DIR` environment variable), like the hash
  record and the stand-in folder. Plugins whose TES3 author is one of a caller's names count as ours
  (`mwdialog_hashes.OUR_AUTHOR` may be a list, plus `EXTRA_AUTHORS` and `MWDIALOG_OUR_AUTHORS`, separated by `;`
  or `,`); the default is still only `mwdialog_check`. `--full`'s common switches and step list are
  `full_common_args()` and `full_steps()` (with `FULL_COMMON_FLAGS`), which `run_full` uses; `--full` runs as
  before.
- A `--play` refusal (exit 3 to 6) starts with one line for scripts, `PLAY_REFUSED <code> <reason>` (`masters`,
  `hash_check`, `plugins_changed`, `sort_needed`), on stderr before the usual message. In a console, the changed
  mods refusal (exit 5) prints it after you answer no.

### Fixed
- `--scriptfix`: a script the patch rewrites is no longer also listed as left as is when the sound rule gave up on
  it (for example an opening `elseif` inside a `while`); the sound rule's reason stays in the text report.
- `--scriptfix`: when an opened chain is never closed (the script is left as it is), only that chain's `elseif` is
  labeled "unclosed" in `mwconditionals_data.json`; the others say another conditional in the script is unclosed.
- `--scriptfix-report` (report only) lists the conditionals (fixed, reported, left) in its text report and counts
  them in its summary line, so a script with only an `elseif` after an `endif` no longer shows as "0 rewritten, 0
  left as they are". An `elseif` after an `endif` is still report-only.
- A scan that finds no conditionals writes `mwconditionals_data.json` with zero counts instead of deleting it, so
  the Conditionals tab can tell "ran, nothing found" from "never ran".
- `--capture-logs` scrubs the Vortex staging and downloads folders as `<STAGING>` and `<DOWNLOADS>`, the same as
  `--pack-report`: the folders `--play` knows of, Vortex's settings, and the staging folders `vortex_tidy`'s
  journal names.
- `--capture-logs`: when the game exits cleanly within seconds and another `Morrowind.exe` starts, the first run's
  `MWSE.log` is read right away and kept in the capture's `first-exit\` folder if the second run rewrote it.
- `--capture-logs`: "game started" in `capture.txt`, and the window for the Windows events, is when `--play`
  started the game, not when the watcher started.
- `--capture-logs` without `--play` now prints that it is ignored, and `--full --play --capture-logs` passes it on
  to the game start at the end. It is still never one of `--full`'s steps.
- `--capture-logs`: `watcher.log` is cut back to its newest lines past 256 KB, and numbered captures are pruned in
  number order (`-2` before `-10`).
- CHANGELOG [0.98.1]: removed "an equipped pole's rod is equipped" (fishing poles are misc items and can't be
  equipped), and the mwcompanions entry now says what the code does: a back-off and short mutes, not an
  in-combat test.
- When Abot's Water Life is detected, mwpluginpatches `abotFishingRod`: a Cyr_Main.esm fishing pole now stays a pole
  after a save is reloaded too (the held-back count is kept in the save, `tes3.player.data.mwpp_cyrPoles`). A swap
  whose rod add fails or throws puts the pole back with its item data, and a lone pole whose only copy carries item
  data is removed by that data, so its owner goes on to the rod. The dead "an equipped pole's rod is equipped" branch
  is gone (poles are misc items and cannot be equipped).
- When More QuickLoot is detected, a dead creature with a restocking (negative-count) or unreadable inventory
  stack keeps its QuickLoot menu; only a truly empty one is skipped.
- mwpluginpatches Stuck Creatures: the guard no longer stops for the rest of the session after a save is loaded
  (MWSE cancels its pending timers at load; the flags are reset and the active cells queued again). A move or
  disable the engine refuses no longer counts as a strike.
- mwpluginpatches Empty Barter Hide: arrows and bolts count as stock (`tes3.objectType.ammunition`, not `ammo`), so a
  merchant whose only stock is ammunition keeps Barter.
- mwsaveguard: a save that is being asked for again is no longer given up when an unrelated save (an autosave)
  goes through in between; only our own retry or the same save ends it. A save whose TES3 header size runs past the
  end of the file is rejected instead of passing as valid.
- When The Lost Heir is detected, its delayer enables only the actors it disabled itself; actors the plugin's own
  scripts or dialogue disable stay disabled.
- When Trainer Log is detected, its refusal log line names the refusal's info id and plugin and no longer reads the
  info's text (reading it runs infoGetText, which Hide the Skooma acts on).
- mwconsole: ordinary lua that starts with a command word (`killall = 0`, `max(a, b) + max(c, d)`, `gold.x = 1`)
  is left to the lua console instead of running the command. Without UI Expansion the plain console follows
  "Also accept them in mwscript mode" like UI Expansion's mwscript mode. An apostrophe inside a word
  (`fargoth's_ring`) no longer opens a quote.
- mwpluginpatches: every patch starts through a pcall, so one that throws while starting no longer stops the patches
  after it. The unused `psGuardFixEnabled` setting is removed.
- mwpluginpatches Scripted Item Stacks: a partly burned light and item data with temporary Lua data are kept.
- mwexitguard: an empty sExitGame GMST no longer turns every message box's first button into Exit. The MCM now says
  that a save you name like an exit save (exitsave_ plus a date and time) is counted and deleted with them.
- When Clean Tales of Seyda Neen is detected, its Dazagh switch really works without a restart: off stops the poll at
  once, on arms it for the current game.
- When AFFresh is detected, a Warehouse Shipping Log is converted to `bk_Warehouse_log` only for Raflod's give-one and
  give-two lines, no longer while the "Did you find it?" prompt is only being filtered.
- mwcriminal: a faction-owned door whose members in the loaded destination are all dead, disabled or deleted counts
  as unowned, as the notes said (disabled and deleted members were not counted). A blank sheet whose add to the
  inventory fails stays in the world with its item data, and no theft is recorded.
- mwteleportguard: a PositionCell inside quoted text (a MessageBox) is no longer taken for a teleport.
- mwpluginpatches Read Books: a note is recorded only for the scroll window that showed it; a stale earlier book is
  not.
- mwwarnsuppression: "N - name" lines are pruned from Warnings.txt only inside the shutdown dump, and the file is
  replaced through a temporary copy.
- When Intruder is detected, the keyholder patch reads its MCM switch at each check. When HUD Companion Health Bar is
  detected, the mirror writes its state file only when something changed, not on every menu close.
- mwsoundguard: turning itself off after repeated errors also stops its once-a-minute summary.
- mwguard: mwdialogtrace, mwscriptfix, mwmanagermenu and mwsuite are on the built-in exempt lists.

## [0.98.1-beta] - 2026-12-06

Tests: 3.15 2854 passed, 44 skipped; 3.9 2891 passed, 7 skipped (also in mwdialog_version.TESTED).

### Added
- When Abot's Water Life is detected (its weapon `ab01wlFishingRod` exists), mwpluginpatches `abotFishingRod` (New
  Patches, off unless that rod is in the load order, MCM toggle, no restart needed) turns a fishing pole that comes
  into the player's inventory into the rod, replacing the old `--fix`/Multipatch pole swap with a Lua hook. MWSE has
  no itemAdded event, so the inventory is looked at once after each event that can add an item (the player
  activating a pole in the world, a container or menu closing, leaving or entering menu mode, a dialogue result
  with AddItem, a cell change, a save loading) and a pole counts when the pole count has risen since the last look
  (after a load, every pole counts); nothing runs per frame. Swapped: `misc_de_fishing_pole` and ids ending in
  `misc_de_fishing_pole_DOCK` (case-insensitive). Never swapped: `AF_galyn_fishing_pole`, `TR_m4_q_grumpole`,
  `PC_m1_Anv_WorkOrc_Pole`, `AM_FishingPole`. One rod at most (Abot's rod script refuses a second): one pole
  becomes the rod only when the player has none, the rest stay poles. Poles from Cyr_Main.esm references, containers
  and NPCs, and anything while the player is in a Cyr_Main.esm cell, stay poles (the Anvil quests ask for the plain
  pole). A stolen pole makes a stolen rod, nothing happens during character
  creation, and a guard stops the swap from running itself. World placements, NPC, container and leveled-list
  records and merchants are not changed. Not yet tried in game.
- A Conditionals tab in Script Fixes lists the report `--scriptfix` (and `--fix`) writes to
  `MWSE\config\mwconditionals_data.json`: scripts whose opening `elseif` was rewritten to `if` (Fixed), an
  `elseif` that follows an `endif` (Reported; report-only, never rewritten), and scripts left as they are
  (Left as is: unclosed, gate or compile), 100 to a page. Each row is `ScriptId (Plugin.esp)  -  line N: why`
  (or `lines 12, 40` when a script has more than one). The file is read only when the tab is opened. If the
  file is missing, the tab says to run conflict-tools `--fix`. An older file with no `reported` list is
  listed with that section empty. The tab is the third in Script Fixes, after Sound Fix and Recursion Loop:
  Add/Remove Item.
### Changed
- The hardcoded `--fix` and Multipatch swap of fishing poles for Abot's Water Life fishing rod (`ab01wlFishingRod`)
  is removed; it is replaced by a Lua hook that swaps a pole only when it is added to the player's inventory (a pole
  the player would use), not as a placed object or in NPC, container or leveled-list inventories. A later `--fix`
  (and `--multipatch`) simply rebuilds Cell Fixes and the Multipatch without those swapped records; there is no
  upgrade step. `--no-pole-swap` and `mwdialog_itemswap.py` are gone. `item_swaps.txt` is no longer read or written.

- When Abot's Water Life and More QuickLoot are detected, Water Life creatures that turn into ingredients
  and carry nothing no longer open More QuickLoot's empty menu; creatures with loot still use it. When
  Abot's Where Are All Birds Going or Creatures and Critters (Danae et al.) is detected, those creatures
  keep QuickLoot, because they already carry loot or put it on the corpse when they die.

- `--capture-logs` (with `--play` only) archives the game's logs when Morrowind closes, so the next launch does
  not overwrite them, not as capturing crashes. The folder name may still end in `-crash` when a crash is detected.

- Planning docs live in `docs/dev/No-Pack/` and are left out of the release zip and the Steam install.

- `--scriptfix` `elseif_open` is enabled again (it was disabled pending in-game testing in the 0.98-beta commits) and
  narrowed. It rewrites an `elseif` to `if` only when that `elseif` opens the conditional: no `if` is open at its
  nesting level and no conditional was closed before it in the same block body (the first conditional of the script,
  of a `while` body or of an `if` body). An `elseif` that follows an `endif` which closed a chain, or a stray `endif`,
  is reported only (detected, never rewritten): the `endif` breaks the conditional, and fixing the `elseif` would
  make branches run that never ran. A chain the rule opens that is never closed leaves the script as it is, and the
  exact-recompile gate still applies. Steam load order (read-only check): 18 scripts have such an `elseif`; 1 is
  fixed (`ArranVoScript`, `MCA_voiceovers.ESP`) and 17 are reported only (every one follows an `endif`), among them
  `HentusTravel` (`Morrowind.esm`) and the Bloodmoon werewolf scripts, which 0.98-beta would have fixed. Not yet
  checked in game.
- `--scriptfix` writes `MWSE\config\mwconditionals_data.json` (also removed by `--scriptfix-undo`): every script with
  an `elseif` that is not part of an open chain, as fixed, reported or left, each with `status` (`fixed`, `reported`
  or `left`), plugin, script id, lines and a plain reason, for mwsuite's Conditionals MCM page. An `elseif` after an
  `endif` is status `reported` (report-only).

- mwpluginpatches: the **New Patches** heading on the first Patches page is removed. The patches that
  were listed there now sit in their own categories: **Friends & Frens: Every Cliff Racer Counts** and
  **Clean Tales of Seyda Neen: Dazagh** on Quests; **Visible Alchemy: Refresh Chance** and **Book Worm:
  Read Books Go Straight to the Inventory** on Interface; **Stuck Creatures: Out of the Ceiling**,
  **ST Alchemy: Moss and Webs Always Become Ingredients**, **QuickLoot: Empty Ingredient Corpses**, and
  **Abot's Water Life: Fishing Rod** on Gameplay. Each patch's switch, default and detection gating are
  unchanged.

## [0.98-beta] - 2026-12-06

Tests: 3.15 2852 passed, 50 skipped; 3.9 2889 passed, 13 skipped (also in mwdialog_version.TESTED).

### Added
- `--scriptfix` (and `--fix`) rewrites a conditional chain that opens with `elseif` (no `if` still open at that
  nesting level) into `if`, then recompiles it into `mwdialog_check - MWScriptFix.esp` (`elseif_open`). The Construction
  Set and MWRecompile compile an unmatched `elseif` as a statement that still uses the elseif opcode, so the first
  branch never runs. Nothing is a list of script ids. The existing fidelity gate still applies: the unchanged source
  must recompile to the bytecode it ships with (MWRecompile reports "unchanged", warnings allowed); only then is the
  rewritten source compiled. A chain that is never closed is left as it is. Steam load order (read-only check of
  winning script sources): 18 of 15467 scripts open a chain with `elseif`. 16 would be patched (source recompiled
  unchanged, then the rewrite compiled): `ArranVoScript` (`MCA_voiceovers.ESP`), `HentusTravel` (`Morrowind.esm`),
  `werewolf_connor` and `Werewolfwilderness` (`Bloodmoon.esm`), `VD_SoldBard_script` and `VD_TappiusBard_script`
  (`Bards of Bardenfell.esp`), `_df_EborDwrecolourhelm` (`DA_Sobitur_Facility_Clean.ESP`), `_DA_doorjourn_01`
  (`DA_Sobitur_Quest_Part_1 Clean.esp`), `cattleScript` (`Join All Vampire Clans.esp`), `KS_Jul_BMHuntscript`
  (`KS_Julan_Ashlander Companion_3.0_beta.esp`), `ek_rm_ent_comedian_sc` (`OAAB Odai Plateau.esp`, 6 chains),
  `MwG_PiP_07Trader` (`Pilgrims in Peril.esp`), `ABM_TargetCellTemple1` and `ABM_TargetMessTemple1`
  (`Privileges&Services 1.1.esp`), `LLCS_bard_lute` (`Tel_Aruhn_Chronicles.ESP`), `Thaum_II_VonoraDeathCheck`
  (`The Imperial Indoril.esp`, 6 chains). Two were left as they are: `aa_partnerStealth` (`Friends & Frens - base.esm`;
  its source does not recompile to the shipped bytecode) and `BKU_CompleteVolsTR` (`UL_3.5_TR_26.08_Add-on.esp`;
  compile error). Present but disabled pending in-game testing (uncomment the rule in `mwdialog_scriptfix.py`
  to re-enable it). Not yet checked in game.
- mwpluginpatches `alchemyChanceRefresh` (New Patches, off unless Visible Alchemy Success Chance is installed): the success chance shown in the Alchemy menu is refreshed when Alchemy, Intelligence or Luck changes while the menu is open. Visible Alchemy Success Chance writes the label only when the menu is first created (`"Chance   " .. math.round(alchemy.current + intelligence.current/10 + luck.current/10, 2)`), so a skill-up, a brewed potion, or a fortify, drain or absorb effect on those stats left the old figure. `refreshAlchemyChance()` finds the existing label whose text starts with `Chance`, writes the same formula and spacing, and updates the layout; it never creates a second label. Events: `uiActivated` MenuAlchemy at priority -10, `skillRaised` (alchemy), `potionBrewed`, `magicEffectAdded`/`magicEffectRemoved` (fortify, drain or absorb of alchemy, intelligence or luck on the player), and `equipped`/`unequipped` for the player. Nothing per frame, and nothing when the menu is closed or the label is missing. Visible Alchemy Success Chance's files are not edited.
- `--fix` and the Multipatch give Abot's Water Life fishing rod (`ab01wlFishingRod`) in place of the plain fishing
  poles, only when the rod's WEAP record is in the load order (Water Life fishing only works with that id). The poles
  are found from the data, not a list: MISC records with the rod's icon or the pole's model (`misc_de_fishing_pole`,
  `*misc_de_fishing_pole_DOCK`). The Multipatch swaps them in every NPC (restocking sign and count kept), container
  and item leveled list whose winning version carries one, and notes merchants that sell it but don't buy weapons.
  Cell Fixes swaps placed poles, turned, moved and scaled so the rod fills the pole's space. The pose is fitted from
  the two models' vertices; when the fit isn't clear-cut, or the scale would leave the game's 0.5-2.0, the pole is
  left. Left alone: anything Cyr_Main.ESM made or changed, poles a mod moved into another cell, and ids a script or
  dialogue names. `item_swaps.txt` (beside `mwdialog_load_order.txt`) lists the protected ids
  (`AF_galyn_fishing_pole`, `TR_m4_q_grumpole`, `PC_m1_Anv_WorkOrc_Pole`, `AM_FishingPole`) and the skipped plugins;
  `--no-pole-swap` turns it off. Steam load order (read-only check): 155 NPCs, 7 containers, 1 leveled list and 512
  placed poles; 14 NPCs and 47 placed poles from Cyr_Main left. Not yet checked in game.
- The Multipatch carries a voice add-on's lines to the responses that lost them, and `--fix` (Cell Fixes) deletes
  a companion standing beside a later mod's copy of it (`mwdialog_voicecarry.py`). Friends & Frens copies Morrowind
  Comes Alive's companions under new ids (`aa_comp_arran` for `_MCA_companion_arran`) and re-saves some of their
  responses under the same ids, so `MCA_voiceovers.ESP` (whose voiced responses run `set MCA_VoState to <n>` and
  `StartScript ArranVoScript`) never played. Nothing is a list of mods or ids: a voice script is one that only plays
  and stops sounds, sets numbers and stops itself, and a voice line is a `StartScript` of one or a `set` of a global it
  reads. (a) A voiced response a later plugin re-saved without the lines (its speaker the original or a copy, its
  text at least 0.80 alike) is written with the winner's speaker, text, conditions, result and place in the topic,
  and the voice lines put in front of the result. (b) A copy's own response in the same topic with the voiced text
  (the same once case, spacing and punctuation are set aside, else one clear best match at 0.90 or more) gets them
  too. A copy is an NPC with the same name, race (by the race's name) and sex as the original, made by a later
  plugin; no text is changed. In Cell Fixes, the original is deleted where it and its copy each stand once in the
  same cell, the copy was made and placed by a plugin not built on the original's, and the copy took over at least one
  of the original's responses (same response id); originals a start script names are left. Each deletion goes through
  the fix review and is listed in `mwdialog_copies_removed.txt`. `companion_copies.txt` (beside
  `mwdialog_load_order.txt`) takes `keep = <npc id>` and `no-voice = <npc id or plugin>`; `--no-voice-carry` and
  `--no-copy-dedupe` turn the two off. Steam load order (read-only check): (a) 17 responses (Friends & Frens' 15 for
  Arran, Erik and Pharakhor, and 2 Dagoth Ur greetings `WanderingIdiot.esp` re-saved without DN-GDR's voice lines),
  (b) 3 (Erik's Background, near matches: Friends & Frens shortened the text), 10 voiced responses with no
  counterpart left as they are (MCA's `travel together`, `Orders` and some of Arran's and Pharakhor's lines, which
  Friends & Frens replaced with its own; Erik's `zombie` line, rewritten); 3 originals deleted (MCA's Arran in Bal
  Fell, Erik in Samarys Ancestral Tomb, Zharna in Tel Branora, Tower Dungeon). Not yet checked in game.
- mwpluginpatches `jiubCliffRacers` (New Patches, on with Friends & Frens): Jiub's quest (`aa_FF_jiub`, stage 1 to 10) is moved on by his own dialogue, which reads `GetDeadCount "cliff racer"` into the global `aacliffkilled` and answers the "cliff racer" topic at 20 or more; that count is the player's kill count of the one id `cliff racer`, so racers from other mods and the diseased and blighted ones never counted. While the quest is below 10, a racer the player or Jiub kills that is not the plain `cliff racer` adds one to that kill count (`tes3.incrementKillCount`), so the quest advances as it does without the patch; the plain id is left to the game, so nothing counts twice. After each racer death `aacliffkilled` is set from the same count, so the 20th kill answers the first time he is asked. A racer is any creature whose model is `r\CliffRacer.nif` (any case, slash or folder) or whose id or name has `cliff racer` or `cliffracer` in it; Dak (`aa_cm_cliff_racer`) and the quest's own racer (`aa_ff_jiub_cliffracer`) never count. Kills made before, of the matched kinds, are added once per save. Event driven (death, loaded), no logging while playing, no quest or journal text changed, Friends & Frens' files not edited. Matched in the Steam load order (winning records: 17 racer ids counted, the plain id left to the game, 2 ids never counted): TR, Creatures and Critters (`aa_racer1`-`5`), AFFresh, Forgotten Ways, Pilgrims in Peril, Cutting Room Floor TR, DN-GDR, the Multipatch's diseased and blighted; no Abot creature is a racer. Not yet checked in game.
- mwpluginpatches `stuckCreatureGuard` (New Patches, on by default, MCM toggle, no restart needed): a creature that drifted into the ceiling at runtime (a Bitter and Blighted kwama forager in Abaesen-Pulu Egg Mine, which Jiub kept trying to kill) is caught by two rays from its origin: flagged when a ceiling is within 60 units above (0.8 of its height for a creature shorter than 75) or no floor is within 100 below. First flag: moved to the nearest path grid point of its cell that passes the same two rays (within 4096 units, the 8 nearest tried). Second flag (kept in the creature's own data): disabled, never deleted. Checked on `mobileActivated`, on `cellChanged` (every creature of the loaded cells, 6 a tick) and by a 1 second sweep that runs only while a creature is in combat (`combatStarted` / `combatStopped`); no timer runs otherwise and nothing runs every frame. Skipped: dead or disabled creatures, fliers, swimmers, creatures in water, levitating, falling or jumping, companions (follow or escort package), essential creatures (never disabled, logged once), and a creature whose plugin placement is itself flagged (a ceiling dweller). A handled creature is not checked again for 3 seconds. One `mwsuite.log` line per move or disable. No mod's files are edited. Not yet tried in game.
- mwpluginpatches `abotFishQuickLoot` (New Patches, off unless Abot's Water Life and More QuickLoot are installed): a dead fish no longer opens More QuickLoot's (empty) menu, so a normal activation reaches Abot's script, which gives the fish ingredient. A dead creature is matched by its script (`ab01wlcrFishFreshScript`, `ab01wlcrFishSaltScript` or `ab01wlcrSlaughterFishScript`, which also covers Abot's slaughterfish), through a higher-priority handler on More QuickLoot's `herbert:MQL.pick_container` event that sets block and claim. Live creatures and other corpses are unaffected. Event driven only. Neither mod's files are edited.
- mwpluginpatches `cleanTalesDazagh` (New Patches, off unless Clean Tales of Seyda Neen is installed): after the russula quest is finished (`den_russula` 15), den_dazagh is disabled once he is out of sight (no line of sight and more than about 1024 units away, or more than about 4096 units away), or at once if his cell is not loaded. He is not disabled while you are talking to him or while he is in combat. A save already past that stage is caught on load. The plugin is not edited.
- mwpluginpatches `stAlchemyMossWebs` (New Patches, off unless ST Alchemy's Dynamic Object Replacer table and Dynamic Object Replacer itself are installed): hanging moss (`flora_bc_moss_01` to `flora_bc_moss_21`) and spider webs (`furn_web00`, `furn_web10`) always become ST Alchemy ingredient containers. Kelp, coal piles and burnt ashtrees keep the pack's usual chance. Moss and webs already walked past and left as statics are rolled again. Neither mod's files are edited.
- `--fix` (Cell Fixes) closes terrain seams: where neighbouring exterior cells' land doesn't meet, the cell from
  the later-loading plugin is reshaped to meet the other, or gets back an earlier plugin's land that meets every
  neighbour. Each seam and each grid corner is decided once and each cell reshaped once, so corners don't reopen.
  The new LAND records (with the LTEX textures they use, renumbered, and the world-map heights moved with them) go
  into `mwdialog_check Cell Fixes.esp`. Objects, door arrivals and outdoor pathgrid points on changed land move
  with it (the reshaped-land step's guards: under 16 units, over 400 above the land, or into the sea, they stay);
  float drops and pathgrid repairs see the new land. Seams over 2048 units (a plugin made for other land), cells
  too steep for the height format, and seams whose corner can't change are left and listed. Steam load order: 185
  visible seams, 140 closed. Regenerate MGE XE's distant land after a run that changes land. Not tested in game.
- `--sort` records the date and size of every active plugin it leaves behind, in `generated\mwdialog_sort_snapshot.json`
  (beside `mwdialog_load_order.txt`, never in Data Files). Before it starts the game, `--play` compares the mods
  with it. A mod updated (new file date or size) or added since the last `--sort` that would load among or after our
  generated patches (the load order lists it after the first of them, or, for an `.esp`, its file date is later than
  the earliest patch's) stops `--play` with exit 6, naming the plugin and the reason and telling you to run `--sort`
  first. Nothing is written and the game is not started. A changed mod that still loads before the patches only gets
  one warning line. `--play-anyway` starts regardless, with a warning and no prompt. Before the first `--sort` with
  this version, plugins whose dates aren't ones `--sort` gives count as updated (when most are). Our own patches are
  left to the hash check.
- mwpluginpatches `readBooksTake` (New Patches, off unless Book Worm is installed): activating a book you have read
  (on Book Worm's read list, or a skill book abot's Tooltip marks) takes it like plain paper, without opening its
  window. A key opens it anyway (default Left Shift: Alt never reaches the game, and Ctrl is sneak, which mwcriminal
  uses for stealing); books with a script and magic scrolls always open; notes and letters opened in the scroll
  window join Book Worm's list. Ownership, the stolen flag and the theft crime are kept: the take is mwcriminal's
  plain-paper take, moved to core and shared as `interop.takeAsPaper`. Neither mod's files are edited. Plan and
  findings: docs/dev/No-Pack/READ_BOOKS_PLAN.md.

### Changed
- `--scriptfix` `elseif_open` is present but disabled pending in-game testing. The rule (a conditional chain that
  opens with `elseif` rewritten to `if`) remains in `mwdialog_scriptfix.py` and can be re-enabled by uncommenting
  it. Nothing is patched by this rule until then.
- mwpluginpatches quest tidy: a started quest that only named people can finish is now left off the journal's
  Active and All quest lists as soon as all of them are gone, instead of being closed for good after they had
  been disabled for 72 game hours. Gone means dead, deleted, or disabled by another plugin; the quest is listed
  again the moment one comes back. The quest and its journal entries are not changed (the old close is undone
  in saves that had it). The list entries are removed when the journal opens and when Quests, Active or All is
  picked, under vanilla, abot's Smart Journal (prefixed names, search box) and Better Questlist; nothing per
  frame. A disabled person counts as gone when a script in the load order disables them by name and nothing
  enables them (new `disables` list in `mwpluginpatches_quests.json`, written by `mwdialog_check --fix`), when
  this save has already seen them in the world, or for Hrisskar Flat-Foot built in (Note to Hrisskar,
  `NTH_Hrisskar`, after The Vanilla Quest Tweaks' warn-Fargoth ending or AFFargoth's bad-behaviour ending
  disables him), so someone a quest switches on later does not hide their quest. New switch "Hide Quests Whose
  People Are Gone From the Quest Lists" (Quests page); "Hide Finished Quests' Topics" keeps the topic rule.
- mwcriminal: a door is not night-locked if its owner NPC is dead, disabled or deleted, if a faction
  owner has no living member in the loaded destination, or if an unowned door's destination household
  is all dead. The rule is applied before Intruder's trespass check and before the fallback evening
  rules, so a dead owner's shack is not locked when Intruder would match 'Shack'. A lock mwcriminal
  placed is removed and the flag cleared; an ESP or script lock is left in place. Loaded cells are
  also refreshed when an NPC dies (nothing per frame).

- mwcriminal: the door and container Blacklist stops those objects being night-locked. It no longer skips crime
  or lockpicking when they are used, so an ESP or script lock stays locked and is not made legal to pick. Adding
  an entry removes a lock mwcriminal placed (`mwcriminalLocked`) and leaves any other lock in place; removing one
  applies the evening rule again to the loaded cells.
- mwcriminal: with Intruder installed and "Lock doors on Intruder's hours" on, a door is night-locked only when
  entering its destination would be trespassing under Intruder's own check (its cell keywords, blacklist and hours,
  read live from its detectSneak handler; Intruder's files are not edited). mwcriminal's own public-name and
  SKIP_NAMES rules are not used in that mode. Blacklisted doors are never locked. A lock mwcriminal placed is
  removed when the check says no, or when the door is blacklisted. The check runs on cell load, when Intruder's
  hours start or end, and when the Blacklist changes, not each frame. Without Intruder, or with the switch off,
  the previous evening-lock rules apply.

- mwpluginpatches `shrineMenus`: every blessing button gets a spell tooltip, including labels that do not match a spell name
  (Cure Disease, Cure Blight, Cure Poison, and others). The spell is taken from the shrine script's Cast or AddSpell for that
  choice; if the script cannot be read, from the button's name or id, then a small alias table. A choice that casts several
  spells (Restore Attributes, Fortify Skills) lists them all. Yes, No, OK, Cancel and a choice that only opens another box get no tooltip.
- mwpluginpatches `readBooksTake`: plain paper, in every form the skip-to-inventory take already
  recognizes (a scroll whose text is empty once tags and whitespace are stripped, and that has no
  image), never gets Book Worm's "(Read)" suffix. It is not added to the read list; a sheet already
  on the list, or whose name, tooltip or inventory tile still shows the suffix, is cleaned on load
  and when it is shown. The test is shared as `plainpaper.isBlankSheet`, which mwcriminal also uses.
  No other hardcoded id or name exception was added or removed.
- mwscriptfix and mwsoundguard: after a load in an inn, a player-targeted environmental loop (YABS TawernAmbient01
  and other loops mwscriptfix lists as "on player") no longer starts a second copy on the player. mwscriptfix
  stops a player-targeted loop that is already playing before it bumps MWSF_Epoch, and keeps that flag set on
  activation if the loop is still playing. mwsoundguard blocks a second start of those same loops on the player;
  voices, footsteps and combat are left alone.

- Suite Lua metadata authors (MWSE *-metadata.toml package authors, MCM bylines for the suite mods, header Author/By/Credit lines, and the mwcompanionsneak and mweffectinspector credit authors) are set to MW Conflict Tools Team.
- GUI: shows only current switch names (aliases hidden); switches graded easy / advanced / dev-only, sorted by grade, with Advanced and a nested Dev-only fold collapsed by default (--add-all-esp is easy); previews run in the window with a plain summary, next step, Show details and a Stop button; a toolbar of dry-run one-click jobs (Check Game, Plan Tidy, Preview Fixes and Patches, Preview Undo) plus a Make changes menu that asks first. (d8bbb00, e6e7168)
- `--sort` runs `--fix --multipatch` after a reorder only when it changes a winner: two plugins that swapped places
  both change the same record (an object, a dialogue line, a cell's settings, one placed reference, land, a pathgrid)
  differently. Swaps of plugins with nothing in common, or with identical copies, keep the patches as they are, and
  the sort says so; otherwise it lists the pairs (up to 10) and what they share. A plugin it can't read counts as a
  change. Steam load order: a 300-place move is checked in under 2 s.
- mwpluginpatches `plantLights`: a hidden cluster light counts when a lighting mod widened it. The 256 radius cap
  skipped most Bitter Coast mushroom lights once TLAD Lights raised them to 300, so picks dimmed nothing; any meshless
  light under 512 (the coast lights) counts now. The pairing line in the log is written once a session, not on every
  cell change.
- mwpluginpatches `plantLights`: in a quiet cell, each plant's own light is 50% larger (three-quarters of the group
  light's reach, floor 72; was half, floor 48). Busy cells still use the dimmed group lights, unchanged.
- mwpluginpatches `plantLights`: in a quiet cell, each plant's own light is 10% smaller than the 50% increase
  (0.675 of the group light's reach, floor 65; was 0.75, floor 72). Busy cells still use the dimmed group lights, unchanged.
- mwpluginpatches `textFixes`: typo fixes for a journal quest also reach the journal book. The journal shows the text
  the game stored when the entry was added, which never passes through `infoGetText`, so the fix is applied to the
  page text as it is shown (registered after MenuJournal's update, so Smart Journal's own handler still runs). Only the
  differing part is replaced, so topic links stay (AFFresh: "his fried" now reads "his friend").
- mwpluginpatches `uiExpansionTopics`: the heard marks for responses that run `ClearInfoActor` are kept by response id
  and the speaker's base id, so Background greys only on an NPC it was heard from. They are stored as
  `mwpluginpatches_clearedHeardBy` in the save; the old flat table is ignored.
- mwcompanions: the share diagnostic line is gone from the log.
- `deploy.py` ships any tracked file that is missing from the target or whose working-tree content differs from
  the target's copy (line endings alone still don't count). The no-downgrade check for `lua tools\` (git history
  and file dates) is gone, so a reverted or restored file deploys like any other change. Backups, hash-checks and
  retiring removed files are unchanged. `sync.py` is unchanged.
- `--play` (and `mwdialog_paths.py --deploy-lua`) deploys `lua tools\` into Data Files by what is current only: a
  deployed file whose SHA-256 differs from its `lua tools` copy is replaced (the old one backed up), and
  `generated\mwdialog_lua_manifest.json` keeps just each file's current SHA-256 and size, no `history` list (an older
  manifest's `history` is ignored and dropped on the next write). Pruning of files that left `lua tools` still uses
  the manifest's entries. The earlier no-downgrade rule (hash lineage, then file dates) is gone from this deploy.
  `sync.py` still uses it.

### Removed
- mwpluginpatches: dropped `jiubJoinedNote` and the MCM option "Friends & Frens: Jiub's Journal Note" (`jiubJoinedNote.lua` and the `jiubJoinedNoteEnabled` setting). The patch wrote a hardcoded journal entry when Jiub joined, and typos.txt had a line for older wording of that note. The dated note, the typo line, and the stage-1 rewrite (already removed) are gone. `jiubCliffRacers` and the Jiub delayer are unchanged.

### Fixed
- mwpluginpatches `readBooksTake`: notes and letters are marked read even if the scroll window opens before
  `bookGetText`. Book Worm only watches `MenuBook`, so the hook adds a scroll to its list when `MenuScroll`
  opens, using the book stored from `bookGetText`. When the menu activated first, that book was still empty
  and the note was missed (vanilla scroll `bk_a1_1_elone_to_Balmora`, Elone's Directions to Balmora: the
  window opened, Morrowind Achievements counted the read, and Book Worm's "(Read)" tag never appeared).
  The note is now recorded when either event arrives, as long as the scroll window is open; plain paper
  and magic scrolls stay off the list. Tests: `tests/test_read_books_take.py`.
- mwpluginpatches `textFixes`: typo fixes for a journal quest now also reach abot's Smart Journal All Quests hover.
  The hover (`getHint`) reads `info.text` and caches the built string in `qd.hint`, so a typo could stick after the
  first look (AFFresh: "his fried" stayed in the tooltip). When there are journal typo fixes, quest-list rows are
  wrapped with `registerAfter('help')` and the tooltip label is rewritten from the same typo list on every hover,
  around that cache. Smart Journal's files are not edited, and nothing is registered if it is absent or there are
  no journal typo fixes. Journal `infoGetText` matches a journal INFO by identity against `tes3.findDialogue{topic}`'s
  infos, and the first miss is logged, so a journal typo still applies when `info:findDialogue()` does not.
- mwcompanions: a companion no longer keeps restarting a fight that goes nowhere, so its Attack and Hit lines no
  longer repeat: it backs off from that target for 30 s, and a fight it restarts within 10 s mutes its Attack and Hit
  lines for 3 s. There is no in-combat test on the lines themselves; the existing "Smart Companions mute on cell
  change" still mutes followers' Attack and Hello lines for 3 s after a cell change. Jiub (aa_comp_jiub) kept
  playing his Attack and Hit lines because `joinPlayersFight` restarted his fight against whatever was on
  the player's hostile list every second, and the engine plays the Attack line at each start. The log showed
  'aa_comp_jiub joins the player's fight against ab01bat0200000000' once a second: abotWhereAreAllBirdsGoing's
  bat (a flier, about 715 units above the player) stayed in combat with the player out of anyone's reach, and
  cliff racers, muckleeches and the unreachable ab01firefly01 did the same. New switch `backOff` (Companion
  Aggression page, on by default, still needs the master switch): a follower no longer starts or restarts a
  fight, from our 1 s sweep or from the engine's own `combatStart`, against a target more than 350 units above
  it (a flier also more than 350 below), or against one it started three times within 10 s with no hit either
  way, and backs off from that target for 30 s with one MWSE.log line per back-off, not per second. Starts
  after the first within 10 s mute that follower's Attack and Hit lines (`infoFilter`) for 3 s. A hit between
  the follower and the target (the `damage` event) ends the back-off and the mute at once, so he still
  defends himself, and Attend Me orders go through as before. The 1 s sweep is the existing one; the state
  is in weak tables and nothing runs per frame. It is a height and repeat test, not a path search (the
  pathgrid can't be queried from Lua), so a follower with a bow or a spell is also held back from a target
  more than 350 units up. Tests: `tests/test_mwcompanions.py`.
- `plainpaper.isBlankSheet` (mwcriminal's skip-to-inventory take and mwpluginpatches `readBooksTake`):
  reading `book.text` for the blank-sheet test fired `bookGetText`, which AstralPocket and
  dejespreplacements use as their read trigger, so the 'mage trapped' and 'planted evidence'
  journal entries started on load when `readBooksTake` cleaned leftover paper. The result is
  cached per book id, filled on the player's own read, and any needed scan (load cleanup,
  tooltip, tile, or taking a sheet) claims `bookGetText` at top priority so other mods never
  see it. Nothing per frame.
- mwpluginpatches `plantLights`: a harvested plant in an exterior (Seyda Neen mushrooms) got its
  glow back on returning to the cell, even though the mushroom was still gone. Graphic Herbalism
  clears `ref.data.GH` when the engine restocks the container; plant lights rebuilt at priority -10
  and lit the plant, then the respawn delay patch (priority -100) put the harvested mesh back.
  Lights are memory-only and were never saved; they were attached again on the rebuild. A plant
  still in the respawn cooldown (`GH_harvestDay`) is treated as picked, and the rebuild runs after
  the respawn patch (priority -110).
- mwpluginpatches `plantLights`: blighted kwama egg sacks in Abaesen-Pulu Egg Mine (`AbaPulu_egg_blight`,
  BitterAndBlightedRemastered.ESP) are organic containers with a script, so they were skipped, and the mine's
  `eggsack_glow_256` lights stayed at full brightness after Graphic Herbalism picked them. Graphic Herbalism
  harvests them because they are on its whitelist; plant lights now uses the same rule (unscripted, or scripted
  and on that whitelist, and not on its blacklist). The mesh has no light of its own: its blight aura sits under
  the HerbalismSwitch NORMAL branch and is hidden when the plant is picked. The plugin's files are not edited.
- mwpluginpatches `plantLights`: the glow in the Bitter Coast stayed on and never dimmed. A plant we had lit in a cell that
  then unloaded is a dead ref, and touching it raised an error on every cell change (MWSE.log: plantlights.lua:83, 'self'
  argument is lua_nil), so the rebuild stopped before pairing the new cells and their hidden lights kept shining. Every
  plant we had lit is now checked inside pcall, and lights no longer wanted are dropped after the new pairing instead of
  before it. Exterior cells always give each plant its own light, whatever the count; only interiors with more than 40
  glowing plants keep the dimmed group light. A plant or light with no scene node yet (an exterior still loading in) is
  looked at again up to three times, 1.5 s apart. Nothing runs per frame.
- mwpluginpatches `shrineMenus`: the blessing box's Cancel button and spell tooltips were never applied
  (every shrine left alone, for example Furn_shrineVelothcure_Elayne_U). The lookup used
  `MenuMessage_button_0`, which Morrowind.exe does not have. It now finds the button row by the engine's
  `MenuMessage_button_layout`, or the parent of `MenuMessage_button` if that is missing.
- Multipatch NPC merge: when race, head and hair merge into a look no plugin has, and the head or hair belongs
  to another race or sex (read from the BODY records), the race and female flag from the last plugin that changed
  them are kept, and head and hair come from the last plugin whose parts fit that race and sex. Mendel Eves was a
  Dark Elf (Patch for Purists and NOD) with a Nord head (Original Faces); he stays a Dark Elf, with NOD's Dark Elf
  head and hair. Baadargo was a Senche-Raht (New Khajiit Diversity) with a Khajiit head (Luce's FCOT-OAAB NPC
  Distribution and NOD); he stays a Senche-Raht, with that plugin's Senche head and hair. Adanja and Dahleena stay
  Cathay (Diverse Khajiit), with that plugin's Cathay head and hair, not Luce's later Khajiit group. A look one
  plugin sets, even a deliberate cross-race head, stays, and so does a mix of two plugins' changes that fits the
  race and sex.
- Multipatch merged inventories no longer carry two wearable items for one equipment slot when only the merge put
  them together (Baadargo's two pairs of pants). The slot comes from the clothing (pants, shirt, shoes, belt,
  robe, gloves, skirt, amulet) or armor type; the item a later plugin added stays and the earlier plugin's goes.
  Items one plugin lists together stay (two outfits on purpose), and so do rings (two slots), anything not
  wearable, and ids no plugin defines. New inventory entries are written in sorted order, so the Multipatch is the
  same bytes on every run. Dry run on the Steam load order: 6 NPCs' looks and 87 NPCs' inventories (228 items)
  would change, 2 merged records are no longer needed. The live Multipatch changes when it is next regenerated.
  Not tested in game.
- mwpluginpatches `textFixes`: typo fixes for a journal quest still reach the journal book when a page wraps
  the line (a newline after "fried," or inside "Sky-Crest"), and the page is laid out after the text is
  changed so the new wording is drawn. Smart Journal's own handler still runs first. The start-up log names
  how many of those journal-book fixes were built.
- mwpluginpatches `mcaSitters`: a seat counts as under a sitter when the pelvis is over it (or the seat is within
  24 units of the origin) and the seat's base is at the origin's height, not only when the model's top is just below the
  pelvis. A chair's model top is its back, so the Seyda Neen census office writer, placed squarely on his chair, was
  moved and turned to face the other way. A posed sitter that does need a seat keeps its own facing. Someone on a
  seat is left exactly as they are (position, facing, animation); a facing an older version saved is not undone.
- `deploy.py` skipped a `lua tools\` file when the target had a later committed version than an uncommitted or
  older-looking restore in the working tree. It now deploys anything that doesn't match.
- `--play` did not deploy a Lua file that was reverted in `lua tools\`: its hash was already in the manifest's
  `history`, so the deploy took it for an older version and left the newer live file (mwcriminal's reverted
  `main.lua` kept requiring the pruned `redtake.lua`). It now deploys anything that doesn't match what is live.
- mwpluginpatches storeEntranceChimesExit: the exit chime now rings the way Store Entrance Chimes' own script does. R0_doorchime_scr runs `PlaySound3D` on the chime, a placed object with a 3D model, in the cell the player is in. Ours played through `tes3.playSound` on the destination door marker (no model), which was cut short at 0, 1 frame, 0.5 s and 0.75 s. It now runs the engine's own `PlaySound3D` (`tes3.runLegacyScript`) on the door the player just came out of in the arrival cell (nearest door whose destination is the shop, with a model, within 1024 units), or on the player if there is none; `tes3.playSound` on the same object only if the script will not run. One log line per ring names the sound, the object (door or player) and whether it started. Not tested in game.
- mwpluginpatches Trainer Log (dad0438): a trainer's training topics are no longer hidden from strangers who would still train (Jimbob in The Undergod Cult). `tes3dialogue.getInfo` on Service Refusal matched vanilla Info Refusal, so the hook now uses the Training service check (`tes3.checkMerchantOffersService`) instead.

## [0.97.1-beta] - 2026-12-05

Tests: 3.15 2677 passed, 44 skipped; 3.9 2714 passed, 7 skipped; 3.14 2714 passed, 7 skipped (also in mwdialog_version.TESTED).

### Added
- mwcompanions: "Show what companions wear in their inventory" (off by default). In Companion Share, worn items get the equipped frame your own inventory uses, and armor tooltips give the rating from the companion's Armor skill instead of yours.
- mwpluginpatches (New Patches): Command spells hand-off. When a Command Humanoid/Creature hold ends, the engine sends the actor back to where the command found it, even later, when a script's follow package goes. An actor a script took over meanwhile is kept where it stood. Shipyards of Vvardenfell: Lalaine vanished from the tomb and stood back home (6 in 10). The Scroll of Lost Souls' command is also padded to 480 s (in memory; the plugin is not edited).
- mwhangwatch: logs a follower that turns up in another cell than the player's, with the Lua caller of the move, or "engine or an mwscript".
- mwpluginpatches Friends & Frens: once Jiub joins, his quest's stage 1 is entered again with new text (he hunts cliff racers; ask him after twenty common ones), so the quest no longer ends on "I should talk to him". Replaces the separate dated note.
- mwpluginpatches (New Patches): Hidden Robe Armor hides every part of a pauldron or bracer under a robe. 138 pauldrons (Tamriel_Data, MCA, OAAB rebalances...) draw the shoulder on the upper-arm slots, which it left showing; NPCs are covered too (it only covers the player).
- mwcompanions: "Companions wear no hoods" and "Companions wear no robes" (both off by default). A hood Robe-n-Hood put on a companion (over Jiub's helmet, even while following) is taken away so the helmet goes back on.
- mwpluginpatches (New Patches): carried items whose script has no variables (Bitter and Blighted's empty vials, `MW_BAB_RuinedScript`) drop their empty item data and stack.
- mwpluginpatches (New Patches): UI Expansion's ingredient search matches an ingredient's name or an effect you know (of Alchemical Knowledge's filtered kind, when set), not an undiscovered one, and keeps its text for the next ingredient slot until the alchemy menu closes.
- mwpluginpatches Trainer Log: mwsuite.log names the refusal that hides a trainer's training topics.
- mwpluginpatches storeEntranceChimesExit: the exit chime waits 0.75 s (was 0.5 s); it was still cut short.
- mwpluginpatches (New Patches): shrines from any mod get a Cancel on their blessing box when it has none (resets the shrine's QuestionState), and blessing buttons named after a spell show its tooltip.
- mwexitguard: "Exit saves to keep" slider (1 to 100, default 35). After each exit save is written, the oldest
  `exitsave_*.ess` files past that count are deleted; other saves are never touched.
- mwpluginpatches `plantLights` (New Patches, on with Graphic Herbalism): each hidden plant-group light dims by the
  share of its glowing plants still unpicked, so every pick counts and an unreachable plant keeps only its share.
  Which plants glow comes from the game data (108 kinds over this load order, against about 35 in Harvest Lights'
  list), scanned once per load order. Adds no lights. Replaces Harvest Lights, and stays off while it is on.
  Plan and scan results: docs/dev/No-Pack/PLANT_LIGHTS_PLAN.md.
- mwconsole: while the console is open (and completion is on), a game action bound to Tab is not run, so Tab
  completes without the HUD or menus toggling behind the console.
- mwcompanions: a companion told to wait (wander package, its script's `companion` = 1, or an Attend Me
  companion) is knocked out by a killing blow like a follower, and goes on waiting when it gets up (Jiub died
  waiting in Thelas Ancestral Tomb). Every enemy targeting a companion that goes down now turns to the
  player, not only the one that struck (a second ancestral ghost kept hitting Jiub while he was down). A hit on a protected companion or escort is
  now blocked outright (`e.block`), not only zeroed when positive, so spell and splash damage no longer gets
  through, before or after they go down. A companion down has 10000 health until it gets up (then the collapse
  health), so nothing that slips past can kill it. A watched companion's death is logged with its last hits, each with source,
  health and whether it was following.
- mwpluginpatches `uiExpansionStatDamage` (New Patches, on with UI Expansion): a red attribute or skill lowered by
  damage that outlived its spell (no active effect) showed no reason, as UI Expansion hides its tooltip part when no
  spell is listed. The unexplained difference is added as a Damaged line and the part is shown.
- mwpluginpatches `jiubJoinedNote` (New Patches, on with Friends & Frens): Jiub's quest says "talk to him" and
  then waits, unannounced, for twenty cliff racer kills and a question about cliff racers. Once he follows while
  the quest is at 1, one journal entry says so (an entry of its own; Lua can't add a stage to a plugin's quest).
- mwpluginpatches `pandsfixes`: Privileges & Services' "scout's services" topic (companions asking to come along on
  a scout's trip) is hidden while mwcompanions' warp, or Attend Me's, brings companions to the player anyway.
- mwpluginpatches `intruderKeyholder` (New Patches, on by default, needs Intruder): while you carry a key that
  opens a door in the interior you are in, Intruder does not treat you as a trespasser there (Seyda Neen Coast
  Guard Quarters, with the captain's attic key, was attacked at 19:00). The cell goes on Intruder's blacklist in
  memory only: taken out while a menu is open and when you leave, so Intruder's settings never keep it.
- mwcompanions **Warp Now** (Following, a button): when the menu closes, every companion seen following you who is
  in another cell or beyond the warp distance, knocked out or not, is brought behind you; they are kept in the save
  (`tes3.player.data.mwcompanionsKnown`), dropped once seen not following. A companion whose cell is unloading is
  no longer reported as having lost its AI package.
- mwpluginpatches seated NPCs (New Patches, on by default, MCA not needed): an NPC with its own animation whose
  live pose is sitting on a chair (pelvis 20-65 units up, a knee level with it, so not standing, kneeling or on
  the floor) and with no seat under its pelvis is moved onto the nearest free stool, chair or bench on its floor,
  pelvis over the seat, facing its way. Animated Morrowind's hand-placed sitters in interiors Cell Fixes rebuilt
  sat in mid-air. The pose is read from the NPC's bones a second after it loads; MCA's own sitters keep their
  own handling, and a seat taken by any sitter is not shared.
- mwcollide Mod Config: a "Clipping Items List" tab, paged like the Doubled Objects List, lists the items
  "Move clipping items aside" works on (the data file's `spread` part, by plugin and cell, each with the
  unrelated object it may clip). The Doubled Objects List leaves out any object that is also there
  (`mwcollide.spread.splitLists`), so the two lists never repeat each other.
- `--defer-pathgrids`: with `--fix` or `--all`, keep the other checks but skip rebuilding pathgrids (the previous `mwdialog_pathgrid_fixes.txt` is left alone). A later `--full` rebuilds them on its last `--fix`.

### Changed
- Exit Guard: **Save Before Exiting** now writes a new "Exit Save (date time)" file each time
  (`exitsave_<date-time>.ess`), so earlier exit saves are kept. The 0.97-beta release overwrote a
  single `exitsave.ess`.
- `--full` speed, same results: the plugin read cache (256 MB) no longer drops the oldest file to make room.
  Every step reads the load order in the same order, so with more plugins than fit (706 MB active on the test
  install) the oldest-out cache dropped each file just before the next step wanted it, and got no hits. Now it
  fills once and keeps what it has (the big masters first), so about a third of the bytes come from memory after
  the first step (simulated on that load order, not timed). The error check before the auto-merge also scans
  once: the errors it counts are classified as fixable or not from that same scan, not a second one. The reset
  step turns plugins back on without starting a nested run. With `--yes`, an auto-merge byte for byte the one
  the last run built (sha256 in `mwdialog_merged_built.txt`) is used again without its before/after error check,
  two scans of the whole load order; with `--yes` that check never changed what is applied.
- `release.py` puts `dist\Release Notes vX.Y[.Z] Beta.md` at the zip root (and fails if that file is
  missing). `--check` allows that one root file beside the `conflict-tools\` tree, and still flags
  anything else outside it, or a second notes file.

### Fixed
- mwcompanions share: the gold frames are loaded from `Textures\\mwsuite\\` (the path the engine uses for UI images), not from under `MWSE\\mods`. `--play` already copied the files there, but `contentPath` would not load them, so companion tiles stayed on the grey frame.
- mwcompanions share: worn items use unique copies of the vanilla gold frames (`menu_icon_equip_gold.dds`), not the game path `Textures\\menu_icon_equip.tga`. That name still resolved to Kezyma's UI Remastered grey `.dds` and replaced the player's gold BSA frame in the shared texture cache.
- mwcompanions: a companion collapses only on a hit that would kill it. A magic hit used to collapse any companion under half health, however small: Jiub, saved at 23.7/48, was knocked out by the first tick of an effect after a load, and getting up at 40% health put him under half again, so he never stayed up. mwsuite.log now has a line for each collapse (hit, attacker, health) and each recovery.
- mwcompanions share: the companion is also found through the menu's actor (`MenuContents_Actor`); with debug logging on, each opening logs the owner found and the first tile's frame.
- mwpluginpatches `diseasesRestoredStats` (New Patches): Diseases Restored's creature scripts add +15/+20 to attributes on every cell change, so a diseased creature's bonus piled up (a Decayed Skeleton at 895 Agility could not be hit). An `h11_dr_` creature now keeps at most one bonus over its record; piled-up ones are brought back.
- mwcompanions: a collapsed companion gets up only once the player is out of combat.
- mwpluginpatches `plantLights`: in a cell with at most 40 glowing plants each plant gets its own small light (the group light's colour, half its reach), out when picked and back when regrown; busier cells keep the dimmed group lights.
- mwpluginpatches `shipyardsTombDoor` (New Patches): Shipyards of Vvardenfell's door over Thelas Ancestral Tomb is disabled once the kidnap quest reaches 90, so the real tomb can be entered.
- mwcompanions share: worn items use the game's own frame paths (`menu_icon_equip.tga`); loading the `.dds` directly picked up Kezyma's UI Remastered grey frame and turned the player's equipped frames grey too.
- Scripted item stacks (`scriptedItemStacks`) returned its stack count from its `loaded` and `menuExit` handlers. In MWSE any returned value claims the event, so every later handler was skipped: Modernized 1st Person Experience's sneak add-on never reset the player's scale after a load (camera at the floor, paperdoll at two-thirds height), and other mods missed their load setup. The handlers now return nothing; a test checks that no suite handler on load, menu, cell or frame events returns a value.
- Release review (2026-12-04): `--dry-run` with `--restore`, `--restore-dates`, `--restore-unused`,
  `--clean-up-undo`, `--longpaths-undo`, `--merge-plan` or `--update-saves-undo` ran the real action; these have
  no preview and are now refused (exit 2, nothing changed). `--play --dry-run` on its own no longer deploys the
  Lua suite and starts the game.
- `--update-saves` re-sorted a split `[Exact]` group (`--sort --yes`, plugin dates changed) before it could refuse;
  it now refuses with "Run --sort first" and writes nothing. `--update-saves-undo` skips that check.
- `--update-saves`: a plugin cut short (a partial record header, or a record past the end of the file) passed for a
  complete scan, so objects it defines were taken out of saves as gone; it now counts as unreadable and nothing is
  taken out as a lost object or script. An unreadable BSA no longer proves a mesh gone (no meshless objects are
  taken out). A FRMR of other than 4 or 8 bytes fails only its own save (named; the rest go on; exit 1) instead of
  stopping the batch with `struct.error`.
- `--play` with no `mwdialog_load_order.txt` and no Morrowind.ini crashed (`TypeError`); it now refuses (exit 2).
- Double-clicking `mwdialog_check.bat` now runs `--dry-run`, so it really changes nothing (its start-up checks could
  repair a cut-off INI or re-sort a split group).
- `release.py` checks the zip it built holds one `conflict-tools/` tree; `python release.py --check ZIP` checks a
  zip repackaged by hand (the 0.97-beta upload held a second `conflict-tools-v0.97-beta/conflict-tools/` tree).
- README: how to update (extract over the folder; never delete its `backups\`, `plans\`, `generated\`); the GUI is
  marked source checkout only.
- mwconsole selection details: an NPC's class (name, id, plugin), or "none" when no loaded plugin defines
  it. (2026-12-04)
- mwcriminal: the steal-standing key (default K) is pressed, not held: pressed while standing and looking at
  something owned, it takes or opens it as a theft. (2026-12-04)
- mwpluginpatches plant lights now dim as plants are picked. The plant kinds were judged once over every cell
  at start, when no cell's herbs are loaded, so none qualified; and GH picks on a blocked activate, so the
  containerClosed it listened for never came. Lights now pair with the herbs near them in the loaded cells,
  and a pick is seen one frame after the activate. (2026-12-04)
- --sort: a plugin whose NPCs use a class, race, faction or spell that only one other plugin (not
  its master) defines loads after that plugin (RepopulatedMorrowind.ESM after NOD - Core.esm). Listed
  in [Context]. Terrain seams of one height step or wholly under water are no longer reported. (2026-12-04)
- One fix log: most writers used --fix-log as given (the game folder) while others used
  conflict-tools\generated\, so two logs grew and the end-of-run trim reported twice. --fix-log is
  now resolved once to generated\. The old game-folder copy is no longer written. (2026-12-04)
- --fix no longer tells you to activate its patches yourself or to load the placeholder patch LAST:
  --fix puts them in the load order and --sort places them (the placeholder patch loads before the
  script fixes and the Multipatch). The merge and Multipatch messages say the same. (2026-12-04)
- luafix KB54: Keep This 2.13 no longer crashes on its mark key (F4). It read the item data of every
  inventory tile it had drawn, and data the game had freed since (a stack used up or merged) crashed it
  after a long hang. It now rebuilds the open menus' tiles instead. Run luafix to apply. (2026-12-04)
- MWSE Lua suite (from Copilot's review; not tested in game):
  - mwpluginpatches: plugin- and object-based defaults (MCA, Coast Guard, Ysmir, Friends & Frens, Lost Heir,
    Trainer Log, Kill Merta, Semperio...) are filled again on `initialized`; at file load the game data isn't
    there yet, so they could read as off, and the first settings save kept that.
  - mwdialogtrace: the "log topic population" switch is saved (it reset at every start).
  - mwcompanions: a follower a few steps away across an outdoor cell border no longer warps; different cells
    count only when one is an interior (warp, Warp Now and the engage range). Friendly fire is checked before a
    collapse, so a lethal hit from the player or another follower is canceled instead of knocking the follower
    out. Getting up gives back the follow or escort order the companion had (an escort keeps its destination),
    and an Attend Me companion told to wait goes on waiting.
  - mwpluginpatches `jiubDelay`: the post-census count starts again after a second load in the same session.
  - mwpluginpatches `potionDrinkSound`: the game's Drink sound (a `tes3sound`, not a table) is recognized, so the
    gulp is no longer doubled.
  - mwconsole: in the plain console (no UI Expansion) a vanilla function name (`set`, `position`, `unlock`,
    `coc`...) goes to the game, not to the suite's command of the same name. `coc("Balmora, Guild of Mages")`
    keeps the comma inside quotes. `emptyinventory` on an object with no inventory says so instead of erroring.
  - mwcriminal: a door opened by knocking stays open for the player only while they are in its cell or behind
    it; going anywhere else (or loading) ends that, so evening locking applies to it again. The old saved flag is
    cleared. Optional mods (Attend Me, Stealth Overhaul) are looked up once, and Intruder's "household dead"
    check is kept a second per cell. The Blacklist is now added to with a key, Shift+K by default ("Blacklist
    key" in its settings), on the door or container under the crosshair: Shift+activate blacklisted chests the
    player only ran up to, Shift being the run key. Key binds match their modifiers exactly, so the inspector's
    K no longer also fires on Shift+K. "Never locked inside" leaves an exit locked when its lock needs a key or
    the door has its own script (a jail cell, a quest door); plain locks and mwcriminal's own evening lock still open.
  - mwteleportguard: a dialogue result with two PositionCell lines takes the player to the last one.
  - mwpluginpatches `ysmirShield`: when a fight ends only the patch's own Shield spell is ended, not a Shield the
    Nord cast himself.
  - mwpluginpatches `autoStartup`: only message boxes naming Morrowind Comes Alive are answered (a bare "mca"
    matched other mods' boxes).
  - mwpluginpatches `mapFastTravel`: the world map's click handlers are added once per map, not on every update.
  - mwhangwatch: the now-playing scan holds safe handles, so a cell change mid-scan can't reach an unloaded object.
  - Metadata: mwpluginpatches and mwwarnsuppression used `author =`; they and three others credited
    "Antigravity" or "MWSE Team". All now `authors = ["dej (dejunai)"]`.
- `--update-saves` (from Copilot's review): plugin names are written in `--encoding` with the safe fallback, not
  strict cp1252 (a name outside it stopped the run); refused (exit 2) when no plugin from Morrowind.ini's list is
  found, instead of fitting saves to the tools' own order; exits 1 when any save couldn't be read or repaired, not
  only when all failed; reports `.mwdtmp` files left in `Saves`, and undo says a save the run never replaced was
  never replaced (not "saved over since"); the save header's record count drops with the records taken out; two
  runs in the same second get separate backups (`-2`), so the second no longer overwrites the first's undo record.
  Saves are fitted to the order the game loads (Morrowind.ini's active plugins by date, masters first), not to the
  ini's listed order, which can differ on an install these tools never sorted; a listed plugin missing from Data
  Files is refused instead of skipped (its scripts and objects looked gone and were taken out). The docs say to
  start with `--dry-run` on such an install.
- mwpluginpatches UI Expansion topics: Background stayed amber for good with Djangos Dialogue. Its responses run
  ClearInfoActor (to stay out of the journal), which also wipes the heard mark UI Expansion checks. Such a response is
  now remembered once heard (its id, in the save), and its row is grayed a frame after UI Expansion colors it.
- `--capture-logs` only takes effect with `--play`. It no longer starts the game on its own, and `--full` never captures logs (even `--full --play --capture-logs` starts the game without a capture; run `--play --capture-logs` for that). The GUI lists the current `--scriptfix` names, not the old `--soundfix` aliases.

## [0.97-beta] - 2026-12-04

Tests: 3.15 2584 passed, 43 skipped; 3.9 2621 passed, 6 skipped (also in mwdialog_version.TESTED).

### Added
- mwpluginpatches `qcvlSemperioHello` (Quests for Clans and Vampire Legends): Semperio Elayne in Seyda
  Neen's census office must say his Hello for the fallen tree blocking an entrance to be removed, and the engine's
  greeting timer let players walk past him. While `QCVL_PlayerSexVar` is 0 he says it as soon as the player is in
  his greeting range; if the global is still 0 two seconds later, it is set and his dialogue opens. Tested in
  game; on the Quests page.
- mwconsole: a user snippet can have a key. Set it in the Add form or under Developer > Snippet keys; it runs
  the snippet on an exact match in a loaded game, never while typing or in a menu (like the quick toggle keys).
  The key is kept with the snippet in user_commands.json. Tested in game.
- Exit Guard: **Save Before Exiting** (off by default) saves as "Exit Save" (`exitsave.ess`) before every Exit Guard
  exit (Exit button, Alt+F4). A save a handler holds or blocks (Save Guard while the world settles, WBSR during
  a song) asks "Exit without saving / Cancel" instead of quitting unsaved.
- `--update-saves [N|all]` brings the 15 most recent saves (or N, or all) up to date after a run changed the load
  order: renamed patches (MWSoundFix to MWScriptFix) are renamed in the save, plugin sizes updated, the save's changes
  to references `Cell Fixes` now deletes dropped (they would come back), and the locals of scripts `--scriptfix`
  rewrote padded with zeros, and plugins no longer loaded (gone or merged) taken out of the save's plugin list with
  their changed references (the game drops those anyway), and the list written in the current load order with every
  reference key remapped: no "masters don't match" warning, and no reload of every plugin on load (a list that
  differs only in order triggers it, and that reload crashed; the order is Morrowind.ini's). Scripts and objects
  no loaded plugin defines any more are taken out with their references, saved states and variables, and so are
  objects the game made whose mesh is gone (a removed mod's); a made object an inventory holds stays. It reports what it can't repair yet: other scripts whose locals changed. Reads saves with more than 255 plugins
  (8-byte reference keys). The originals are moved into one zip per run (backups\saves\update-saves-<date>.zip,
  checked first); a repaired save keeps its date; refused while Morrowind runs; `--dry-run` only reports;
  `--update-saves-undo` puts the last run back. A cut-off plugin list in Morrowind.ini is refused (it never
  re-sorts the load order to fit saves to it). Works on any load order, even one these tools never managed. Also
  answers to `--unscrew-saves` and `--unfuq-saves` (not listed in `--help` or the other docs). Plan:
  docs/dev/No-Pack/UPDATE_SAVES_PLAN.md. (5fc21fb, 0de758d)
- Teleport Guard uses the missing-door list generated by `--fix` to disable freestanding doors and matching
  casing or jamb references. It locks doors in place when removal could leave an architectural hole or their
  surroundings cannot be verified, and tells the player the doorway is blocked on activation. Each affected
  door gets one notice in `MWSE.log`, with the source, destination, authored deletion, and reason in `mwsuite.log`.
  The guard restores its own changes when a destination returns or the generated list no longer matches the
  installed load order. The December 3 Steam deployment generated data for 49 doors across 834 active plugins.
  The detailed log names the authored mod responsible when it can be identified, even if Cell Fixes carries
  the deletion forward. (c58e199)
- Teleport Guard MCM: a "Doors that lead nowhere" switch, and a Doors list (100 a page) of the doors left in place:
  grouped under the plugin that placed each door, then the door, then the plugin that removed its destination and
  why the door stays (taking it out would leave a hole in the building). Script Repairs: one tab per kind of fix
  ("Sound Fix", "Recursion Loop: Add/Remove Item"). (456bc66, 38262df)
- mwcustomclasspersistence: the chargen name box starts with the previous character's name, and the birthsign
  menu starts on the previous birthsign. Tested in game. (d2138a1)
- mwpluginpatches: a "New Patches" heading on the first Patches page; a new patch stays there until it is tested in
  game, then moves to its own page. (d2138a1)
- mwpluginpatches Trainer Log: trainers Trainer Log does not name (added by other mods; 1,491 of 1,793 in a large
  load order) answer the "Training - <skill>" topics of the three skills they teach, in Trainer Log's wording, from
  their own skill and location. A trainer who would refuse you training (Elone until you join the Blades, low
  disposition) answers none of them, Trainer Log's own lines included. (e9227c6, 7f8b9f7)
- mwpluginpatches Animated Dialogue: when furniture or other people block the dialogue close-up and the camera
  would end inside the speaker's head (cramped rooms such as The Dirty Anchor in Seyda Neen), it stays at the
  player's view and turns to the speaker. (e9227c6)
- mwpluginpatches SSQN (off by default): a button gives quests that have no SSQN icon one of SSQN's generic icons
  when a plain word in the quest name says what it is about (Vampire, Bounty, Ring, Map, Letter...); the rest keep
  the default icon. The guesses are kept and used at every start. (e38e2e3)
- The checker reports malformed pathgrids, broken placed-door destinations, missing NPC class/race/faction/spell
  links, and height differences along adjacent winning LAND records. See the December 3 repair follow-up, docs/dev/No-Pack/RECORD_REPAIR_FOLLOWUP.md,
  for the findings still open in the Steam load order. (2053332)
- Suite development: after editing or refreshing the **lua tools** payload, run
  **python mwdialog_paths.py --deploy-lua** from **conflict-tools** with the game closed. This runs the same
  backup and hash-tracked Lua deployment as **--play** without launching the game. A blocked copy returns
  exit 2. Make suite changes in the payload so deployment keeps the installed files and their hashes in sync. (a48f7d6)
- mwpluginpatches robenHoodHelmets: Robe-n-Hood marks an NPC it first saw bareheaded as never owning a helmet. On
  every weather change and load after that, it deletes whatever helmet the NPC wears (`tes3.removeItem`) and
  puts on a hood or weather hat. A helmet the player gave Jiub vanished that way, more than once; Robe-n-Hood
  only spares followers while they are on a follow package. Now, just before its handlers run, an NPC wearing
  a helmet that isn't one of its hoods or weather hats (read from its own staticConfig and leveled lists) is
  marked as owning it, so Robe-n-Hood leaves it on. MCM: Robe-n-Hood: Keep Given Helmets. (aa4bda1)
- mwcriminal: hold `K` while standing to take owned items with "Must sneak to steal" on. This helps with
  high shelves or the back of a counter. When both actions share `K`, tap it while sneaking to open the
  detection inspector. The two keys can also be bound separately in the MCM. (58662f5, 4b58b0b)
- mwpluginpatches immersiveTravelBubble: during an Immersive Travel trip (silt strider, boat), any actor within
  about half a cell of the player, or hostile to the player, gets Fight 0 and its combat stopped. A cliff racer
  could take aggro mid-trip while the player could not fight back. Its own Fight comes back when the trip ends
  or it is left behind (kept in `ref.data`, so a save or cell unload mid-trip still restores it). Companions and
  Immersive Travel's own crew and passengers are left alone. The trip is read from Immersive Travel's own
  `isTraveling`, found through its save handler as mwsaveguard does. MCM: Immersive Travel: Safe Trips. (1dd2778)
- Cell Fixes: a placed object one mod moves and another mod, not built on it, replaces in place (another object
  at the original spot) is put together: the replacement goes where the mover put it, whichever of the two
  loads last. The mover's own copies of the original object left at the original spot get the replacement
  too. A later plugin built on both is left to decide. This builds what the hand-made
  "The_Stolen_Sweetrolls - Seyda Neen Patch.esp" did (the Sweetrolls house and window with Shabby Seyda Neen
  and abotWindowsGlow) and 568 more such clashes on this load order (window, kelp, menhir, creature and
  sound-emitter replacers against mods that moved the same objects).
- mwpluginpatches quest tidy, for every quest plugin: `mwdialog_check --fix` reads the load order's dialogue
  into `MWSE\config\mwpluginpatches_quests.json`. A topic only one plugin has, that tests one quest's journal
  only and that nobody teaches outside that quest, is hidden once the quest is finished. A started quest that
  only named speakers can finish is closed when all of them are dead or have been disabled for 72 game hours
  (for example Note to Hrisskar after Vanilla Quest Tweaks' warn-Fargoth ending disables Hrisskar). It opens
  again if one of them comes back. This replaces the Clean Tales of Seyda Neen "illegible handwriting" and
  Bitter and Blighted "Abaesen-Pulu Egg Mine" patches; both topics are caught by the general rule.
- mwpluginpatches: dialogue and journal typo fixes through infoGetText (no plugin is edited), switched by "Fix
  Dialogue and Journal Typos" (Plugin Patches, Quests page). The fixes are plain text, one per line
  (`plugin | topic | wrong text | right text`): the suite's own in `mwpluginpatches\typos.txt`, and the user's
  in `MWSE\config\mwpluginpatches_typos.txt`, made with notes on first start and never overwritten. A fix only
  changes a line that still comes from that plugin, under that topic, and still holds the wrong text. Fixes so
  far: Clean Tales of Seyda Neen, Iyani's "those eggs" line after Egg Hunt ("the mea thatl I cooked"); AFFresh's
  "his fried, Sky-Crest" journal entry and Fine-Mouth's "He is true friend of"; Service Requirements' refusal
  "obligated to server you". (3e14d46)
- mwconsole: a "Clear stuck combat" quick key (unbound by default) for when the engine keeps the player in
  combat after every fight is over: every actor on the player's hostile list stops combat, then the player.
- mwcustomclasspersistence: the race, sex, face and hair accepted in the race menu are saved and picked again
  the first time that menu opens in a later new game (can still be changed there; MCM "Remember race, sex,
  face and hair", on by default with the mod).
- `--cell-conflicts` / mwcollide: unrelated objects that clip are spread, never hidden. The data file's new
  `spread` part lists loose, unscripted items within 64 units of an unrelated mod's visible object (the later
  mod's item when both are items; never ivy, webs, banners, rugs and other mostly empty shapes). In the game,
  with "Move clipping items aside" on (off by default), an item whose bounding box is at least 20% inside the
  other's (an object at most 40 times its size) is moved at most 48 units, away from it first, onto a flat
  surface within 12 units of its old height, with room above and clear of everything near it; with no such
  spot it stays. Items already moved from where their mod put them are left alone; switched off or no longer
  listed, a moved item goes back unless moved again since. Live dry run: 512 candidates in 89 cells.

### Changed
- mwpluginpatches Ruins'n'Relics: on a new game the Old Journal goes into the inventory of Oris Palius
  (`rnr_dead_npc`), the dead man the mod places north of Seyda Neen, whose journal it is, once his reference loads.
  The book has no script, so QuickLoot takes it like the loot menu does. Without him it still goes on the census
  office table. Tested in game; on the Quests page.
- luafix: the `report-high` confidence is now `report-serious`. Those findings (G5 file I/O every frame, H1 handler
  registered inside a handler, H2 timer restarted without its handle, G7 per-frame rayTest without maxDistance) have
  no safe automatic repair, so no `--level` patches them; "high" read as if they would be fixed.
- mwconsole: the snippet fields and the Add button on the Developer tab are greyed out until user script commands
  are turned on. (38262df)
- mwcriminal: only doors and containers can go on the locking blacklist; anything else already on it is taken off
  at start. (027a075)
- `--full` started from the batch file closes on its own after a clean run (the "Press Enter" pause stays when there
  is something to read), and ends with a line recommending `--update-saves` when saved games exist. (1f19918, 877480d)
- deploy.py refuses while a conflict tool is running from the target (it would load new modules mid-run). The
  "is Morrowind running?" check before writing saves or MWSE core files, and deploy's check, are one helper now, and
  when Windows can't list running programs they count the game as running instead of writing. (36256a6)
- Asset scans reuse relative paths and find empty folders that need ASCII renames during the same walk.
  The plugin read cache tracks its byte total as files are loaded, replaced, or evicted. (afae413)
- Routine MWSE suite messages go to the suite and module logs. Errors remain visible in `MWSE.log`. (d812087)
- Dialogue Trace leaves routine topic population off by default and distinguishes confirmed results from
  results whose post-response event never arrived. Hang Watch repeats detailed reference rankings only when
  the census changes or a slow frame triggers a report. (25e8f1e)
- `--undo-all` also undoes the asset changes. After `--restore-all`, `--redundant-undo` and `--reenable` it runs
  `--remove-generated` (stand-ins out) and `--restore-textures` (reduced textures back to full size). It then
  runs `vortex_tidy --undo` once for every `--apply` in tidy's journal (its moves, Lua patches and asset
  repairs), as a separate process, until none is left or one can't be put back (exit 2, and it says so). With
  `--dry-run` it only reports how many tidy runs there are. (b2d8d60)
- `mwdialog_check.py` no longer imports 65 names it never uses (Copilot audit D2). The 38 that other code reads
  through it (tests, `mwdialog_assets`, `vortex_tidy`, `mwdialog_longpaths`, MWManager) stay, listed in a comment. (b2d8d60)
- Review of 0.96-beta (Perplexity, 44be920):
  - Cell Fixes' objects-adrift rule also keeps a build in the sky. Four or more of one plugin's high objects
    within 2048 units of each other, at any heights, now count like a stash, so a sky island's lowest piece is
    kept. Before, the height-band rule protected the pieces above it, but the bottom piece could be deleted.
  - `--preserve-saves=basic`: README, MORE_INFO and `--help` now say outright that it still rebuilds Cell
    Fixes. Objects adrift in the sky and doubled objects can be deleted, and unowned things given owners,
    mid-playthrough. Only `strict` leaves Cell Fixes alone.
  - luafix: an in-place write (kept so Vortex's hard links stay shared) that fails now writes the original
    bytes straight back before raising, so neither name is left half written.
  - Tests outside Windows: LuaJIT tests use a `luajit` on PATH or skip, and the tes3conv, texconv and
    MWRecompile tests skip, since the bundled tools are Windows programs.
- deploy.py retires files an earlier deploy shipped that the project no longer has (renamed or deleted, per git
  history): backed up like an overwrite, then removed, and ROLLBACK.ps1 puts them back. A copy changed in the
  target is kept, with a warning. Before this, the old `mwsoundfix` helper stayed in the deployed lua tools
  after the rename, and `--play` put it back into Data Files on every launch, so its MCM page still showed.
- `--soundfix` is now `--scriptfix` (it fixes more than sound loops); the old switches (`--soundfix`,
  `--soundfix-report`, `--soundfix-undo`, `--soundfix-loop-mode`, `--no-soundfix`) still work. Its patch is
  `mwdialog_check - MWScriptFix.esp`, its data `MWSE\config\mwscriptfix_data.json` and its MWSE helper
  `mwscriptfix` (MCM page "Script Repairs"). The next build removes `mwdialog_check - MWSoundFix.esp` (backed
  up) and `mwsoundfix_data.json`, and `--play` prunes the old helper. A save made with the old patch names it
  as a missing file once on load; the game carries on. The MWSF_Epoch global and the mwsf* script variables
  keep their names, since saves hold their values.
- mwperformers MCM: "Listed Performers" shows only places with more than one performer (the others have no one
  to pick between); the summary says so.

### Fixed
- luafix --core-only reported a file that already has every part of a Known Bugs fix, with no header (KB29 on
  Dynamic Object Replacer, repaired by hand before luafix), as "MWSE fixed or changed this file". It now says
  "already fixed"; the status stays no-match ("already-patched" still means our header).
- An MWSE update run by hand (MWSE-Update.exe, not through MWManager) wiped the MWSE core patches (KB3/KB4) and
  tidy said nothing to do. Tidy now remembers `mwse-version.txt`; when it changes, the plan says so and `--apply`
  re-applies the core patches.
- Doors leading to an interior whose name ends in a space ("Impenni ", "Hawia Egg Mine, Chambers ") were listed as
  leading nowhere, and Teleport Guard removed or blocked them: the check stripped the door's destination but not
  the cell's name. 46 working doors in a large load order. (505aee6)
- `--full` works on the plugins in Data Files now: its reset step takes out of the load order the plugins that are
  gone (a mod uninstalled in Vortex), instead of stopping the run on a file it can't read. When `--full` does stop
  mid-run, it names the unfixable error(s) and says the report's other errors are ones its last `--fix` repairs (our
  patches are built on that pass), such as `Morrowind.esm`'s PNAM links. (cbac04a)
- `--full` keeps the old Cell Fixes file available for save protection and excludes its records from
  scans until the final rebuild. The final scan uses the rebuilt patch or the version save protection
  retained. A dry run previews the rebuild without treating an old patch as new. (565a709)
- Cell Fixes skips malformed pathgrids during routing and interior restoration. Multipatch excludes deleted cells
  from its fog and exterior-name passes. The Steam repair removed three redundant deletion headers for the Domes
  of Kasia, Serlyn and Udok from the backed-up generated Multipatch. Sotha Sil Expanded still supplies the original
  deletions, and the patch hash recorded for `--play` matches the repaired file. (2053332, 0050cc4)
- `--fix` and `--full` print one `Fix - <plugin>:` line for each repair that changes authored content (dialogue,
  scripts, assets, inventories, ownership, object identity), saying what changes and why. They apply it without
  asking: the review questions added in 2053332 were removed, because with nobody to answer (MWManager, the GUI,
  redirected output) an undecided repair was skipped. A change answered keep before stays kept;
  `--discard-fix-answers` forgets those. (2053332, this change)
  Dry runs defer prompts, repair writes, reports, and cache and settings updates. (2053332)
- Third-party ESP master-size synchronization requires `--sync-master-sizes`. Same-count repairs preserve the
  header record count. Byte-identical repairs skip plugin writes and backups, and unchanged generated patches
  still refresh the manifest used by `--play`. `--only` preserves shared patches. Hidden placeholder references
  retain their numbers across builds, including when objects are removed and later return. (2053332)
- Result-script checks recognize actual Journal and AddTopic commands and preserve quoted semicolons and message
  text. Mesh aliases are checked against their source before a plugin is retargeted. An overridden broken asset
  record stays in its plugin when a later working version masks it. Master-name repair uses active targets, and
  duplicate placement repair keeps a copy that another plugin edits. (2053332)
- MWConsole's Developer page shows the current user-script setting after confirmation or a redraw. Its new
  command name and Lua fields save a one-line snippet directly from the MCM. (099f450)
- Bard dialogue uses an installed third-person animation set with an override layer when available. The borrowed
  sets only replace Idle9, so the dialogue uses the actor's normal Idle without MWSE's missing-layer warning. (4b58b0b)
- Float Fix warns when the hide confirmation targets a static object that could be architecture. Closing the
  console clears its previous selection from consideration for the hide hotkey. (4b58b0b)
- Quests for Clans and Vampire Legends: the placed Fake Gold Coin uses a non-currency ID to avoid the engine's
  unknown-gold warning. Its appearance, value and ownership are carried over. Previously collected coins keep
  their original ID. (68a60ee)
- Store Entrance Chimes waits half a real-time second after leaving a shop to give the cell transition time
  to finish. Another cell change or save load during that delay cancels the pending chime. (68a60ee)
- SSQN uses its existing fallback for quest icons whose image files are missing. (25e8f1e)
- `--scriptfix` also guards explicit weather-driven sound loops with a per-reference flag so the same loop
  starts once until its script stops it. (25e8f1e)
- Copilot review of 0.96-beta (89fc292):
  - `mwdialog_check` stops with "needs Python 3.9 or newer" on an older Python, instead of failing later with
    an unclear error. `mwdialog_check.bat` and `vortex_tidy.bat` skip the Windows Store `python.exe`
    placeholder, which only opens the Store, and use the first real Python on PATH.
  - A `<plugin>.mwdtmp` left in Data Files by a plugin write that failed or was cut off is reported at the
    start of each run, with which copy reads as a whole plugin (delete the leftover, or rename it over a
    damaged plugin). Nothing is changed.
  - mwconsole's "Safe mode for scripts" now says it guards against mistakes, not a script written to get
    round it (scripts can still reach the unblocked functions through `_G`).
  - Report scrubbing no longer replaces a Windows account name that is very short or an ordinary word (User,
    Admin, Owner...) everywhere it appears as a word; the profile folder path is still replaced.
- mwpluginpatches enchantingRealismSpells: when an enchanter answers "- to enchant", Enchanting Realism gives the
  player every spell Magicka Expanded tracks, to fill the enchanting menu. That included the Weather Magic pack's
  Ash Shell Paralysis, a disease. The player was left paralysed after the conversation, and Modernized 1st Person
  Experience's view roll built up into a slow lean while they couldn't move (Galbedir). Any spell it gives that
  acts just by being had (disease, ability, curse, blight) is now taken back at once; castable ones stay for the
  menu. MCM: Enchanting Realism: No Paralysis From Enchanters. (b6bf89f)
- mwpluginpatches UI Expansion topics: UI Expansion keeps, on each topic row, the response the topic gave when it
  first coloured the list, and greys the row only once that response has been heard. A conversation that moves a
  quest on (Caius Cosades's orders) changes a topic's response, so asked topics stayed amber while others greyed.
  The kept response is now cleared before each refresh, so UI Expansion looks up the current one.
  (0264313, changelog 6502e6e)
- Cell Fixes: a rebuilt interior's lighting/fog (AMBI) and water height are the winner's, written out in the
  patch's CELL head. Before, the head was copied from the last plugin other than the loser; when that head had
  no AMBI the game kept the one loaded before it, which could be the loser's (loser after the winner, then a
  plugin that only adds an object). `--fix` also lists the rebuilt interiors in
  `MWSE\config\mwpluginpatches_rebuilt.json`. (88b750e)
- mwpluginpatches ltbdRebuiltCells (new): Let There Be Darkness sets an interior's ambient, fog and sun colour
  from a table by place name, tuned for the original layout. Balmora, South Wall Cornerclub as
  South Wall_TG_Hideout.esp builds it (ambient 55,35,35, no sun) got ambient 20,20,20 and a blue sun: dark
  corners and glaring lamps. The interiors Cell Fixes rebuilt are taken out of that table (module table only,
  LTBD's files untouched), so LTBD scales the rebuilt room's own colours with its sliders. (88b750e)
- mwpluginpatches mcaSitters: a sitter (eater or MCA drinker) with no seat where it was placed sits in mid-air
  when a layout mod, Cell Fixes or mwstranded moved its stool (MCA's drinker in the Cornerclub was 126 units
  from the nearest one). It is moved onto the nearest free stool, chair or bench on its floor within 192
  units, facing the seat's way, one sitter per seat; if none is free it is left and logged. Done in the game,
  not offline: MCA's sitters come from levelled lists, the seat offset depends on the deployed .kf, and which
  seats are taken depends on who is in the cell. (88b750e)
- mwcompanions: the repair that makes a companion with no AI package follow again only takes one it has seen
  following the player (marked in the companion's saved data). Companions of Morrowind sets `companion = 1` on
  its people before they are hired, so an unhired Argonian on an Immersive Travel silt strider joined the player. (0203019)
- `--soundfix` (the MWSoundFix patch) also rewrites a script that names its own object as the target of AddItem
  or RemoveItem (`"NV_P_Crate"->AddItem ...` in NV_P_Crate's own script) to the implicit form, which acts on the
  running reference. The Stolen Sweetrolls' crate restocking itself that way sent the engine into endless
  recursion when you left Arrille's after sleeping, and the game ran out of stack (no MWSE crash report could
  be written). Only scripts attached to exactly one object and never started with StartScript are touched;
  27 on this load order. The usual fidelity gate applies.
- AFFresh's "his fried, Sky-Crest" journal entry and Fine-Mouth's "He is true friend of" line are now fixed by
  mwpluginpatches' typo fixes in the game; `--fix` no longer writes them into the ESM fixes patch.
- mwpluginpatches: Empty Barter Hide no longer logs "Invalid item parameter provided" for each leveled list in a
  merchant's unrestocked stock. It checks the possible items in the list and keeps Barter visible if any can
  be sold or if the list cannot be resolved safely. (25e8f1e)
- mwcriminal: Intruder no longer forbids resting (or turns anyone hostile) in a home whose household is all
  dead, such as a killed owner's shack: it judges by cell name and hour alone, and there is no one left to trespass
  against.
- mwcompanions: a companion (`companion = 1`) left with no AI package at all stood still, was missing from the
  follower list and the HUD, and its script's follow part never ran (Jiub; seen live: package nil, AI on, not
  knocked down). It gets its follow on the player back after a load, a cell change, a closed menu or dialogue,
  and on the follower sweep. One told to wait (a wander package) and Attend Me companions are left alone.
  The package is checked a second later (an actor takes a new package on its next AI update). Still none: if
  the engine is not running the actor's AI, its AI distance check is forced once; otherwise the reference is
  disabled and enabled once per load so the engine builds a new planner. Each step is logged.
- mwcompanions: a collapsed companion whose object has a second reference (a clone) never got up: the recovery
  looked it up by object id and found the other one. It now finds the collapsed reference itself.
- mwcompanions: a companion that goes from following to no AI package at all is logged with the last 30
  companion events before it (dialogue results run on it, damage, collapse, recovery, combat, cell changes), to
  find the cause of Jiub's lost package; a fresh actor of his follows and survives collapse and recovery, his
  own mobile takes no package at all.
- mwcompanions resilient followers: a collapsed companion whose recovery timer was not in the save stayed on
  wander where it fell, for good (Jiub, found in the water off Seyda Neen). Its recovery is now started again
  when the save loads and whenever it comes into a loaded cell.
- mwcriminal evening locks: a home with no owner on its door whose household is all dead is no longer locked
  (no one is left to lock it). What is seen is kept in the save per cell, so it stays open after the interior
  leaves memory, until someone alive is seen there again.
- README: `--collide-radius` still described the old rule (anything within 32 units hidden).

### Documentation
- Reconciled the December 2 evening changelog and added the December 3 Steam deployment and open findings to
  the record repair follow-up, docs/dev/No-Pack/RECORD_REPAIR_FOLLOWUP.md. (311de0d, 0050cc4, cded6f0)

## [0.96-beta] - 2026-11-30

Tests: 3.15 2472 passed, 44 skipped; 3.9 2509 passed, 7 skipped (also in mwdialog_version.TESTED).

### Added
- vortex_tidy's plan ends with a "# made by:" stamp: the version and a digest of vortex_tidy.py and
  mwdialog_*.py. --apply refuses a plan made by other code (an update since, or a plan from before stamps),
  even when its lines read the same, and writes a fresh plan for review; the old one is kept as
  vortex_tidy_plan.prev.txt.
- vortex_tidy's asset check: a TGA or BMP under Textures\ that one of the mod's own world models draws gets a
  DXT DDS with mipmaps in its place (power-of-two size, BC1 unless the image has alpha); the game loads the
  .dds for the .tga/.bmp name, and the original goes to Off like every other repair (--undo puts it back).
  Skipped when a .dds of that name exists anywhere (the mod, another staged mod, Data Files or a BSA), since a
  new one could change what is shown. A TGA texconv refuses (junk colour-map fields with no colour map, as in
  The Sable Dragon) or can't read (8-bit palette TGAs, as in Better Heads) is read by the tools' own TGA
  reader, which now also expands palette TGAs, and handed to texconv as a clean true-colour copy.
- `--play --capture-logs` (also `Play Morrowind.bat --capture-logs`, which now passes its switches on to
  `--play`): when the game exits, a hidden watcher copies MWSE.log, `Data Files\MWSE\logs\`, Warnings.txt,
  the MGE XE / mgeHost64 / d3d / MSOC logs, Morrowind.ini and the Windows Application Error events for the
  game to `reports\log-captures\<date-time>[-crash]\`, so a relaunch can't overwrite them. Logs only,
  scrubbed as they are copied of the user name and folder, PC name, account id (SID) and the game's full
  path, by the same Scrubber as `--pack-report`; a file that isn't plain text is left out. Keeps the
  newest 20; pruning deletes only its own timestamped folders (`mwdialog_logcapture.py`).
  (untested in game)
- `--pack-report` also replaces the PC name (`%COMPUTERNAME%`, whole token, any case) with `<COMPUTERNAME>`
  and a Windows account id (`S-1-5-21-...`) with `<SID>` (`mwdialog_report.Scrubber`, shared with `--capture-logs`).
- A checkbox GUI in `gui/` (`Conflict Tools GUI.bat`) with a tab per tool (mwdialog_check,
  vortex_tidy, mwdialog_luafix). The switches come from each tool's own parser; Run opens the
  command in its own console. It deploys to the Steam `conflict-tools` folder;
  it stays out of the release zip until tested. (d37ad75, 2026-11-29)
- The GUI: MWManager's dark "ash and brass" theme (0757c60); vortex_tidy's tab first and luafix's set apart
  on the right, a finished plan opened in its own window, no Python placeholder shown as a default
  (3903ed7); the OpenMW conversion switches and the legacy `--patch-esm` hidden (f23dfd8, 3f4ec3a); each
  tab's everyday switches up front with the rest in a collapsible Advanced section, and a Common menu of
  one-click runs such as Build Report and Build Tidy Plan (6777349); a plain-English help line for every
  switch, the tool's own help one click away (1c4aaec). (2026-11-29)
- `--fix` deletes an outdoor object left adrift in the sky: the lowest point of its model more than a cell
  (8192 units) above the highest thing under it (land, sea or another object). 2048-8192 units up is only
  listed, as some hang there on purpose (Baar Dau's ropes). Markers, scripted objects, objects a script
  or dialogue names, actors, objects moved between cells and stashes (4 or more of one plugin's objects
  at one height) are left alone. The test install: 5 deleted (a tree at z 19057, Kogoruhn's lava fires
  near 75000), 38 listed. (c83947e, 2026-11-29)
- `--fix` checks outdoor references a later plugin put in another cell (`mwdialog_crosscell.py`).
  Things scripts or dialogue name that a plugin other than their owner moves to another cell (MVRF)
  are listed, ranked by whether a script names them and whether it is their only outdoor
  reference, not by load order slot (Relyn Sarano, moved by Concept_Arts_plantations.esp at slot
  396, and Adondasi Sadalvel, moved by Vivec Striderport.ESP at slot 178, both gave "Unable to
  find referenced object" after a load). `--cross-cell-unmove` cancels such moves in Cell Fixes; the cause is unproven, so check
  in the game. References put outside their cell without a move record are listed too;
  `--cross-cell=clamp` pulls them back inside (height and rotation kept), `--cross-cell=move`
  files them in the cell they stand in. Nothing changes without those switches. (2026-11-29)
- `--cross-cell-moves` (with `--fix`; `--all` and `--full` include it) keeps such moves where the
  mod put them: Cell Fixes deletes the moved reference and places an equal one of its own in the
  target cell, with no move record. Unproven, so check in the game. It can't be used with
  `--cross-cell-unmove`. (2026-11-29)
- A read-only Lua duplicate-function report (`python lua_fingerprint.py [--lua-dupes] [data_dir]`).
  Parallel copy of MWManager's lua_fingerprint (759249f), to be unified later. It fingerprints
  MWSE functions and event hooks, names remakes or superseded mods (for example Impact Sounds
  vs Character Sound Overhaul) and shared library code (identical in 3 or more mods), and writes
  `reports/lua_dupes.md`. The sqlite cache lives in `generated/`, not under Data Files. Mods
  are not modified. (2026-11-29)
- `mwstranded_data.json` (`--cell-conflicts`) gives each interior `rebuiltBy`, the plugins that rebuilt
  it in load order, and an object to move that is not a door `to`, `[x, y, z]`: where it stands in the
  rebuilt layout, when the rebuilding plugin moved the whole layout by one offset (at least 4 objects of
  the old layout found again in the new one, three in four of them moved alike, by 64 units or more).
  mwstranded uses `to` first, as before; without it, it still looks along the path grid from the way in.
  Both are additions to version 1: `to` is left out when there is none, and older lists still load.
  (2026-11-29)
- `--fix` (Cell Fixes) gives an owner to things a mod adds, with no owner, to an official interior that one
  person owns: at least 10 takeable things from the official master there, at most 10% of them unowned, and
  one person owning 85% or more who is still placed there and not dead (never a guard). Things with a
  script, a mod's own things a script or dialogue names (quest items), and things with an owner, faction or
  global already are left alone. Listed in `mwdialog_door_owners.txt`. Found by OAAB Ebonheart Six Fishes,
  which leaves 207 takeable things in the Six Fishes unowned; the install's dry run gives 958 their owner
  across the load order (`unowned_added_verdicts` in `mwdialog_ownership.py`). (2026-11-29)
- The asset check reads each font Morrowind.ini names (`[Fonts]`) and reports one whose texture isn't in
  `Fonts\` (a `.fnt` names it at byte 12; the game adds `.tex`): its text shows blank. Found by Better
  Daedric Font installed without its `daedric_font_obw.tex`, which left every magic scroll blank. Only a
  loose `.fnt` is read (`font_texture_problem` in `mwdialog_datatree.py`). (2026-11-30)

### Fixed
- luafix --core-only reported a file that already has every part of a Known Bugs fix, with no header (KB29 on
  Dynamic Object Replacer, repaired by hand before luafix), as "MWSE fixed or changed this file". It now says
  "already fixed"; the status stays no-match ("already-patched" still means our header).
- The tools' TGA reader skipped colour-map bytes a TGA without a colour map doesn't have, misreading such
  files (splash screens and the new texture conversion).
- A dry run (`--dry-run`) of mwdialog_check writes nothing into the game folder or Data Files, and
  the tools' caches are never kept beside Morrowind.ini. Run from outside the game install (the
  repository, or another copy of the tools), the asset check wrote `mwdialog_asset_cache.sqlite` into
  the game folder; the master check's `mwdialog_mastercheck_cache.json` and
  `mwdialog_mastercheck_facts.json`, the object and pathgrid caches and a dry run's
  `mwdialog_soundfix_report.txt` went there too, and a dry run made `mwdialog_auto-merge.blacklist.txt`
  when it was missing. The caches now go where the tools keep their own files: `conflict-tools\generated\`
  when installed in the game, the folder a caller such as MWManager routes them to, or else
  `generated\game-<name>-<hash>\` beside the tools (or under `MWDIALOG_CACHE_DIR` when that is set), one
  folder per game. A dry run uses the blacklist's
  default without writing it. A cache an older run left in the game folder is no longer used; delete it
  when you like. (2026-11-29)
- Inventory icons are checked the way the game looks for them. A `.tga` or `.bmp` name is also
  found as `.dds`, but a `.dds` name is never found as `.tga`, so a record naming `x.dds` with only
  `x.tga` there shows the default icon. The check matched icons by name without extension and
  passed them: Vanilla_TR_OAAB_Armors_Rebalance.ESP names `.dds` icons over Tamriel_Data's `.tga`
  ones (the Templar tower shield, the dwarven scrap and trollbone sets), and Price Balance - Merged
  does the same for ambergris. `--fix` now gives such a placed or used record the icon an earlier
  plugin's version uses (Tamriel_Data's `.tga`), else the same path with the extension of the file
  that is there; no placeholder icon is made over it, and a twin under the wrong extension is no
  longer copied in from Vortex or moved back from `.Orphaned`. Icons are no longer looked for
  under Textures, and book art follows the same rule (it may name `textures\` itself). Textures
  still match `.dds`, `.tga` or `.bmp` whatever the extension says, as the game loads them.
  Multipatch's icon check follows the same rule. (2026-11-29)
- The floating-items list (`mwfloatfix_data.json`) no longer lists items `--fix` already handled
  or that still rest. An item was judged by its author plugin but placed where Cell Fixes put it,
  and its support was compared with where the author saw it, never with how far the item itself
  moved: items carried along with their support or lowered with the land were listed as
  floating. Now a support (or the land) counts only when it moved differently from the item,
  the support is looked for where the item's author put it, and a deleted support doesn't
  count while an equal one (the same object or model, scale and height, within 16 units: a
  doubled-object deletion's kept copy, Repopulated Morrowind's re-placed furniture) still
  stands under the item. `--fix` records the outdoor items its floating-items pass put down or
  found resting (`mwdialog_float_settled.json`, tied to that build of Cell Fixes by size and
  FNV-1a) and the list leaves them out, so outdoors the game only checks what that pass left.
  On the current load order the list goes from 3323 items (2993 inside, 330 outside) to 3180
  (2831 inside, 349 outside) before that record exists; the next `--fix` drops the outdoor
  items it put down. (2026-11-29)
- Doubled objects (`mwcollide_data.json`, and what `--fix` deletes in Cell Fixes) no longer pair
  different things that just sit close together. Anything of the earlier mod within 32 units of
  anything of the later mod's counted, so va_imperialbank's ivy, shelf, ledgers and bookend in
  #1,-13 were all "doubled" with Dallara Ebonheart's one lantern, and Adamantium Armor
  Naturalized's helm with sb_smith's anvil activator. Now a double is the same object within 64
  units; the same model under another id of the same record type within `--collide-radius`
  (now default 8) at the same turn and scale; or another object of the same type (not land or
  buildings) at the very same spot, turn and scale (a tree swapped for a tree). Never across
  record types, with types and models read from the plugins. Pairs are one to one, surest and
  nearest first, so one kept object hides at most one other. On the current load order 86 of
  824 listed objects drop out (107 cells to 62); the 712 same-object doubles stay. Rerun
  `--fix` (or `--cell-conflicts`) to rewrite the list. (2026-11-29)
- `--cross-cell-moves`: the new references in Cell Fixes are numbered 1, 2, 3..., as the Construction
  Set numbers a plugin's own. Numbered from 0x700000, the game rejected all six at startup ("Object
  reference ... missing in master file", in the cell each was moved to: Relyn Sarano, Adondasi
  Sadalvel, dul gro-dush, cliff racer, p_fortify_luck_s, TR_m3_OE_Pack_Guar). The deletions were fine.
  Rerun `--fix --cross-cell-moves` (or `--all`/`--full`) to rebuild the patch. (2026-11-29)
- Cell Fixes copies an exterior cell's head with the name `--fix` gives back to an .esp that blanked it.
  Cell Fixes is built before that fix is written and loads after the mods, so a copied blank head could
  blank the name again. (2026-11-29)
- luafix KB53: Animated Dialogue's particle service starts again. The first KB53 listened for a
  `uiUnactivated` event that MWSE doesn't have, so the handler table got a nil key ("table index
  is nil", particlecontroller.lua:60) and particles never initialized. The dialogue window closing
  is now caught the way the mod itself does it: `uiActivated` for MenuDialog, then that window's
  `destroy` event. A file the first KB53 already patched is corrected on the next luafix run. A new
  test checks that every Known Bugs patch names only events in MWSE's own event list. (2026-11-29)
- luafix KB14: Nocturnal Moths no longer restarts its moth loop on every cell change, load and
  night/weather change. Its guard asked `tes3.getSoundPlaying`, which says a playing loop on a
  light isn't (mwsoundguard.log RUNAWAY on `light_com_lantern_02`); the mod now keeps its own
  record of the loops it started. Restore the mod's release files and re-run luafix. (2026-11-29)
- luafix now writes through Vortex hard links when it patches a file in place, so the staged file that
  wins in Data Files keeps its patch. Before this, a patched file could be split from its Vortex copy and
  the old version kept loading (the repeated Tamriel Data / KB52 errors). (2c9af6c, 2026-11-28)
- luafix KB53: Animated Dialogue 2.4.0 no longer crashes on particle controllers that were freed while
  dialogue was open. Controllers are looked up again from the live scene, dead references are dropped,
  and the per-frame handler runs only while a dialogue is open. (b2a48db, 2026-11-29)
- tidy now walks and, when safe, renames non-ASCII folder names the same way it already does
  for files, including a top-level asset folder whose transliterated name is a known game
  folder and an empty non-ASCII folder. A master, a model or another plugin that names the
  folder still blocks the rename. User lines say "file or folder name" when a folder is
  involved. (2026-11-29)
- tidy no longer leaves a file or folder in place just because a plugin names the old path.
  A `.esp` or `.omwaddon` that names it is edited in place (backed up first). A master is
  never edited; an override is inserted into `mwdialog_check - ESM fixes.esp`, recorded in
  `generated/mwdialog_ascii_journal.jsonl`, and reapplied each time that patch is rebuilt
  after checking the renamed asset is still in the active load and the referencing master
  is still in the load order. Stale journal entries are skipped and logged.
  `vortex_tidy --undo` marks the run so the next rebuild leaves those overrides out.
  A model that names the path still blocks the rename. (2026-11-29)

### Lua suite
- mwpluginpatches killMertaFix: the Guild of Vampire Hunters Vivec rumor's `Journal VH_Merta 1` now
  runs as `SetJournalIndex VH_Merta 1` (blocked on infoResponse, then run again with
  `tes3.runLegacyScript`), so the quest no longer starts or finishes from the rumor and no
  notification is shown. The journal info's Finished flag is no longer cleared and saves are no
  longer un-finished on load. The rumor is also hidden from speakers whose script has a NoLore local
  (Imperial Employment Office's Augustus Severinus told it). Ordinators are still blocked.
  (2026-11-29)
- mwcriminal (MWS-29): evening knocks stay open; a knock may or may not be answered, mainly from
  disposition; a real knock sound now ships (the Pixabay recording replaces the generated wav).
  (be8250e, e9cfd48, e9e8334, 2026-11-28)
- mwpluginpatches (MWS-31): items marked with Keep This are blocked from barter offers. (148762d)
- mwpluginpatches (MWS-32): Glow in the Dahrk window lights no longer stack. (12e94aa)
- mwcompanions (MWS-33): companion aggression controls. (18f03dd, 2026-11-29)
- mwcriminal (MWS-29): a successful knock also takes the player inside. (6f1f200)
- mwcriminal: after-hours shop doors are locked from public interiors; ladders and sewer hatches are
  never evening-locked; hostile or wild creature detection is no longer suppressed. (1e4b03c, cb046bf,
  fd8f382)
- mwpluginpatches: the Abaesen-Pulu Egg Mine topic is hidden after Bitter and Blighted ends; any
  Warehouse Shipping Log counts for AFFresh; Store Entrance Chimes ring when leaving a shop; map fast
  travel only goes to visited places, and works through map icons; the Immersive Travel save warning is
  hidden for autosaves; Kill Merta is no longer completed from the rumor; drinking a potion plays a gulp.
  (b6074e8, 2ec36bc, 6660bc4, 383320e, 3ae28b5, 5b1b81c, 2e3ae90)
- mwpluginpatches: with Sorry We're Closed installed, Immersive Travel's "Take me to..." uses that mod's
  service refusal for the NPC at the current hour; a refused service shows the refusal line and the travel
  menu does not open. (a1970f7)
- mwcriminal: sneak-witness protection covers creature followers and non-hostile creatures (such as
  Seyda Neen farm animals); hostile creatures always detect the player, and hostile ids are scrubbed from
  the saved list. (b47ffee)
- mwcriminal: sneak-witness protection for ordinary creatures now covers only those with fight
  30 or less (Seyda Neen farm animals stay covered); unlisted wild creatures from 31 up detect
  the player again. Creature followers stay protected below 50. (edec90a, 2026-11-29)
- mwcriminal: the knock sound is now abot's knockdoor.wav from Door Locks, used with permission,
  in place of the Pixabay clip. (ac4abd1, 2026-11-29)
- mwexitguard: a new exit.lua ends the game by flushing the C runtime buffers and calling
  TerminateProcess, falling back to ExitProcess if that fails, so DLL shutdown does not run.
  The Exit button, the confirm box and Alt+F4 all use this path. That avoids the exit crash
  (ucrtbase 0xc0000409, fail-fast code 7) from MGE XE's d3d8.dll destroying its still-joinable
  FixedFuncEmu shader-precache thread during shutdown. A new MCM switch, "Skip Renderer
  Shutdown on Exit", is on by default; turning it off restores the old ExitProcess path.
  (66e75cd, 2026-11-29)
- mwconsole: the qqq command now exits through mwexitguard.exit.now, with ExitProcess kept as
  the fallback if that module cannot load. (24e8178, 2026-11-29)
- mwpluginpatches (MWS-32): the Glow in the Dahrk window-light patch no longer walks windows
  every frame. Duplicate lights are cleaned up when a window is activated, when GITD resets or
  updates a light, and on cell change. Extra lights are unlinked from the nodes they light
  before they are removed. On exterior cell changes, only windows whose cell has unloaded are
  cleaned; interiors still get a full cleanup. deleteDynamicLightAttachment(true) is never
  called. Friends and Frens' Jiub delay is now a 1-second timer instead of a per-frame clock.
  (780a596, 2026-11-29)
- mwconsole (MWS-47): selection details collapse the Variables section behind "Variables (N) [+]",
  add a Combat target line, and list attached animation files (base and custom .nif/.kf) under
  the Mesh line, marked loose or BSA. No per-frame work. (2026-11-29)
- mwdialogtrace (MWS-48): a new read-only dialogue trace, off by default (Dialogue Trace tab). It
  logs which reply each lookup picks, whether each reply's result script runs, is blocked or is
  skipped, and the choice-button count, to `MWSE\logs\mwdialogtrace.log`. It never reads reply
  text and changes nothing. (2026-11-29)
- mwpluginpatches (MWS-44): Immersive Travel's "Take me to..." is hidden when any Service Refusal
  info matches the speaker (Sorry We're Closed night hours, vanilla cases such as Blatta Hateria,
  or any other plugin), not only Sorry We're Closed's. (6360802, 2026-11-29) A click now shows a
  short generic refusal; the refusal's own text is never read, so Hide the Skooma no longer stashes
  the player's skooma. (2026-11-29)
- mwpluginpatches (MWS-49): Barter is hidden when the speaker has no barter gold and nothing the
  engine would currently sell, including stock in containers they own in the same cell; equipped
  items, gold coins and sold-out restock slots do not count. On by default. (2026-11-29)
- mwpluginpatches (MWS-50): Morrowind Comes Alive bar sitters keep their facing when clicked (Small
  QoL Improvements' turn is put back; pickpocketing still works), and MCA eaters are lifted onto
  their stool when Danae's Edits' or Repopulated Morrowind's seat-rooted `AM\xAM_Eater.kf` wins over
  MCA's own; with MCA's version deployed nothing changes. (2026-11-29)
- mwpluginpatches (MWS-49): fixed a crash when talking to an NPC with no barter gold and no stock
  (Augustus Severinus, 10:04 PT). The Barter button belongs to the engine, which shows or hides it
  whenever the topic list is rebuilt; the patch destroyed it, so `ui_updateDialogueTopics` hit a missing
  element. The button is now only hidden, never destroyed, and no layout is forced. Only NPCs whose AI
  services offer Barter are checked; the decision is made once each time the dialogue menu is
  activated, and later menu updates only re-hide the button from that decision without scanning
  containers again. (2026-11-29)
- mwdialogtrace 1.0.1: TEXT lines are written only during a choice click or for a watched info; other
  text fetches (about 10,500 during one save load) return before reading the info's id from disk.
  Lookups, results and walks outside a click are buffered instead of flushed line by line; click,
  watched, verdict and warning lines are still flushed at once, and the buffer is flushed when a menu
  is left and when the log is closed. (2026-11-29)
- mwpluginpatches affreshShippingLog: fixed greetings and Choice answers running
  `Journal AF_BraggingRights 10` instead of their own result scripts (Augustus Severinus' register
  step, the skooma seller's "Yes"). The patch read each candidate's text and result in infoFilter;
  on a real info that loads the line into the engine's shared buffer and replaced the result the game
  was about to run. The three AFFresh lines are now recognised by INFO id only, after the topic and
  the stage-10 check, and the prompt is only forced for Raflod. A new test fails if any mwsuite module
  that handles a dialogue event reads an info's text or result; no other module did. (2026-11-29)
- mwdialogtrace 1.0.2: TEXT lines name the Lua file and line that read the text ("read by engine"
  otherwise). A verdict warns when Lua read another INFO's text during the click before the result,
  and when the result's command is the same as one a different INFO already ran; RESULT> lines mark
  the latter too. The trace still never reads text or results itself. (2026-11-29)
- mwpluginpatches (MWS-50) mcaSitters: which `AM\xAM_Eater.kf` is deployed is now read from the file's
  own idles, once per session, and logged with its size; the actor's animation layers also carry the
  base animation's Idle3/Idle4, which gave a false "MCA's own eater animation is deployed" at 10:53 PT.
  Danae's Edits' own eaters (such as Farys in Pelagiad's Halfway Tavern) are lifted onto their stool
  too; Repopulated Morrowind's own eaters are left alone. MCA's bar drinkers, whose animation has only
  Idle8/Idle9 and no Idle, loop their seated drink as their resting pose instead of standing up
  between drinks; a fight hands their AI back. Lowering eaters when MCA's file wins is not done.
  (2026-11-29)
- mwconsole (MWS-47): selection details list animation files in game again. niSequence.filename is
  empty at runtime, so the sequence name is used when it ends in .kf, and the game's naming rules fill
  in the rest: the base animation (female and beast variants) and, for an actor with its own
  animation, `xname.kf` and `xname.nif` next to its mesh, each only when the game can find it.
  (2026-11-29)
- mwfloatfix, mwcollide, mwperformers: a read-only list page in each one's Mod Config tab (Listed
  Items, Doubled Objects List, Listed Performers) shows its `MWSE\config\*_data.json` from
  `--cell-conflicts`: the plugin that placed each object as a header, each cell under it (indented,
  bulleted), its objects under that (indented further), 100 objects to a page with Previous/Next as
  on mwsoundfix's page. The file is read only when the page is opened and kept until it changes. The
  performers page starts with a note that in a place with more than one bard, one is picked at random
  for each playthrough. Shared code in `mwsuite\suitelistpages.lua`. (2026-11-29)
- mwstranded: the same kind of list page, Listed Objects, for `MWSE\config\mwstranded_data.json`: by the
  plugin that placed each object for the interior's old layout, then the interior, then each object with
  what it is and what happens to it (brought into the rebuilt layout, hidden, or left where it is).
  (2026-11-29)
- List pages and mwsoundfix's Repaired sound scripts page: indented lines no longer start with a run of
  'A'-circumflex. The indents were UTF-8 no-break spaces, whose lead byte the game's fonts draw as a
  letter; they are now each label's left border, with an ASCII '- ' bullet. Floating Items' Moved / Never
  move page uses '-' for its bullets too. A test keeps every string in the suite's Lua ASCII (one known
  exception: mwpluginpatches' '(target)' topic name with its degree sign, waiting on the pending
  mwpluginpatches change).
- mwperformers' Listed Performers page is grouped by place: each place is the header with its count,
  and each performer is a '- ' line under it with the plugin that placed them after it. (2026-11-29)
- mwcriminal (MWS-52 crab, 16:49 PT; fish, 16:56 PT): whole plugins can be listed as sneak witnesses
  to ignore, on a new Detection Plugins page, as mwcompanions does for followers. Creature ids are
  read from each listed plugin file and matched on the base object, so spawned copies count too. A
  listed creature is ignored while it is not fighting you and its Fight is at or below a cap (default
  70, MCM slider). Preset: abotWaterLife.esm, abotWaterLifeTRaddon.esp, abotWhereAreAllBirdsGoing.esp,
  Clean_Waterfowl_Of_Morrowind_Expanded.esp and Cait's Critters Unleashed 2.0.esp; Creatures and
  Critters.ESP is left off (it changes vanilla creatures and guards). The hermit crab (Fight 40, 60
  after its script's ModFight 20) and the Red Parrotfish (Fight 50) were above the old Fight 50 / 30
  limits. A dead detector now counts as not detecting and its Stealth Overhaul suspicion is cleared,
  and the [k] inspector also lists actors with partial suspicion, which is what Stealth Overhaul's
  crosshair shows. (2026-11-29)
- mwconsole (MWS-47): selection details list Fight, Alarm, Hello and Flee, live with the base value
  when they differ. (2026-11-29)
- mwpluginpatches (MWS-44) immersiveTravelHours: Take me to... is never removed. A click on it asks
  the engine's Travel service check (the one the vanilla Travel button makes); when that refuses,
  Immersive Travel is not started and the click goes to the vanilla Travel button, so the NPC gives the
  same refusal reply (a short generic line in the dialogue without that button). The earlier version
  removed the button from a bare Service Refusal topic filter, which matched in daylight too. (2026-11-29)
- mwpluginpatches (MWS-44) immersiveTravelHours: in open hours Take me to... opened the vanilla travel
  menu. The engine check asked for `tes3.merchantService.travel`, which MWSE doesn't have (travel comes
  from destinations, not a service flag), so it never ran and every click fell back to the bare filter,
  which refused in daylight and handed the click to vanilla Travel. The check now leaves the service out
  and runs in the Travel context. The test had stubbed a travel flag; it uses the real table now.
  (2026-11-29)
- mwpluginpatches potionDrinkSound: the gulp was "Sound file not found: data files\sound\Sound\4NM\...".
  Its paths are from Data Files (the file check), but `tes3.playSound`'s `soundPath` starts in
  Data Files\Sound; the leading `Sound\` is now dropped when it plays. The test checked for the same
  doubled path and now checks the played path. (2026-11-29)
- mwperformers: a bard's Choice menus did nothing while you talked to him (Raflod the Braggart's
  "travel across ..." and AFFresh's "fetch a book"; the same menus worked with Elone). The bard's own
  script is held through `scriptExecute` during the dialogue, and a dialogue result runs in that script's
  context, so his results were blocked too and Choice made no buttons. A result (`e.info` set) is now
  always let through. (2026-11-30)
- mwdialogtrace 1.0.3: follows a result's script into `scriptExecute` (highest and lowest priority,
  registered only while a result is pending). A script a handler stops or blocks there is logged as
  `!! RESULT SCRIPT STOPPED` / `!! RESULT SCRIPT BLOCKED` (and the click verdict says so) instead of
  `RESULT RAN`, which postInfoResponse alone had reported for Raflod's blocked results. `RESULT RAN` now
  ends with ", its script ran" when the script was seen to run. (2026-11-30)
- mwguard: mwdialogtrace is in its default exempt mods, like the rest of the suite, so the trace's own
  hooks are never watched as another mod's. (337fb1d, 2026-11-29)
- mwpluginpatches storeEntranceChimesExit: the chime on leaving a shop was cut short. It started inside
  `cellChanged`, in the middle of the cell load, and the rest of the load cut it off. It now starts on the
  next frame (a real-time timer), still at the arrival door, or beside the player if that door is gone by
  then. (2026-11-30)
- mwcriminal: evening locks locked Seyda Neen's PrisonMarker (Morrowind.esm), a door object whose
  destination is the Census and Excise Office. The lock (FLTV) was saved on a marker with no 3D, and every
  save holding it crashed on load (EXCEPTION_ACCESS_VIOLATION in RecordsHandler::readSaveMasterList). A
  location marker (`object.isLocationMarker`) is now never locked or unlocked, even with an old
  mwcriminalLocked mark: tes3.unlock leaves a lock node too, and that is saved. Saves made before this
  still hold the lock. (2026-11-30)
- mwcriminal: with Intruder (Syanide) installed, evening locks also lock a door where Intruder would call
  entering trespassing (its cell keywords, blacklist and hours, read from its own detectSneak handler and
  live config, never copied). Doors into places mwcriminal called public ("hall", "district"...) or left
  open stayed unlocked and Intruder turned the people inside hostile. Access, quest scripts, ladders and
  never locking the player in still come first. If Intruder's rule can't be read, one MWSE.log line says so
  and mwcriminal's own rule applies. mwsaveguard's event-table reader moved to `mwsaveguard/events.lua`,
  shared by both. (2026-11-30)
- mwcriminal: a player let in by an answered knock is a guest, not an intruder. Intruder's detectSneak,
  activate and uiShowRestMenu handlers are wrapped in place (their own priorities, Intruder's files not
  edited) and passed over while the player is in the cell the knock opened; leaving it or loading a game
  ends that. With Intruder's hours set to start when doors lock, a knock answered in the evening no longer
  turns the household hostile. (2026-11-30)
- mwcriminal: knocks used the raw base disposition for an NPC behind the door. Such an NPC is usually not
  loaded, so MWSE has no effective disposition for it, and an NPC at 30 in dialogue (50 base) passed the
  "willing at 33" gate and answered nearly every knock. The disposition is now worked out the way the engine
  does (OpenMW's getDerivedDisposition, game settings as installed): race, personality, faction reaction and
  rank, bounty and disease. A loaded NPC still uses MWSE's own value. Changes made earlier in play
  (ModDisposition, persuasion) are not known for an NPC that was never loaded. (2026-11-30)
- mwcriminal: a "Lock doors on Intruder's hours" switch (off by default; greyed out without Intruder).
  When on, doors lock from Intruder's trespass start until the hour after its end, read live from its
  own settings, and the "doors lock at" / "doors open at" sliders are greyed out (EasyMCM checkDisabled
  when drawn, disable/enable when the switch is flipped). The knock cutoff stays mwcriminal's. (2026-11-30)
- mwpluginpatches (MWS-49) emptyBarterHide: after a topic click the hidden Barter button came back
  drawn but dead (17:36 PT). The engine shows and lays out the button when it rebuilds the topics; the
  update hook hid it after that layout. A re-hide now asks for one menu layout on the next frame (not
  from inside the engine's update), so the button stays hidden across every refresh. (2026-11-29)
- mwpluginpatches (MWS-52) affreshShippingLog: book names match without regard to capitals or spaces,
  and Raflod's "fetch a book" logs its stage and the Warehouse Shipping Logs carried, once per change.
  mwpluginpatches' MCM text is now plain ASCII (the stray topic is named '(target)'), so the ASCII test
  has no exceptions left. (2026-11-29)

---

## [0.95-beta] - 2026-11-28 (published 19:46 PT)

Tests (post-release): 3.15 1739 passed, 85 skipped; 3.9 1767 passed, 57 skipped.

### Fixed
- luafix --core-only reported a file that already has every part of a Known Bugs fix, with no header (KB29 on
  Dynamic Object Replacer, repaired by hand before luafix), as "MWSE fixed or changed this file". It now says
  "already fixed"; the status stays no-match ("already-patched" still means our header).
- Asset check: when a model names a texture the game cannot find, `--fix` first looks for a real texture
  with the same file name (in `.Orphaned`, an undeployed Vortex folder, another Data Files folder, Vortex
  staging or a BSA) and copies it to the path the model names. A grey placeholder (or flat normal map)
  is used only when no real source exists, and a grey stand-in from an earlier run is replaced once a
  real one turns up. (0c78940)

### Changed
- Docs: dialogue response links are now described the way the checker handles them. INFO responses are a
  doubly linked list (INAM/PNAM/NNAM); placement goes by PNAM; a broken NNAM is a note (a self-pointing
  NNAM is cleared); only a loop in one plugin's own PNAM links is an error. (16178ff)
- Version string set to 0.95-beta. (ee472c6)

---

## [0.94-beta] - 2026-11-28 (published 17:43 PT)

Tests (post-release): 3.15 1731 passed, 85 skipped; 3.9 1759 passed, 57 skipped.

### Added
- luafix A6: a `cell.region` read is guarded when the value is provably a cell (a cell's region is nil in
  interiors and in exteriors no region covers). (4abdbf2)
- luafix A7: `spellResist`, `magicEffectRemoved`, `magicEffectActivated` and `activate` handlers get a
  nil guard on `.target.mobile`. (4abdbf2)

### Fixed
- luafix --core-only reported a file that already has every part of a Known Bugs fix, with no header (KB29 on
  Dynamic Object Replacer, repaired by hand before luafix), as "MWSE fixed or changed this file". It now says
  "already fixed"; the status stays no-match ("already-patched" still means our header).
- `test_version.py` still collects in a checkout that does not vendor `release.py`. (3ad8705)

### Changed
- `docs/dev/LUA_MOD_BUGS.md` uses relative links. (3a65162)
- Version string set to 0.94-beta. (2ba4f5d)

---

## [0.93-beta] - 2026-11-27 (published 22:42 PT)

Tests (post-release): 3.15 1719 passed, 82 skipped; 3.9 1745 passed, 56 skipped.

### Added
- A version string (`0.93-beta`): `--version` prints it, and it appears in each tool's run header and
  in the pack-report summary. (a3e074a)
- A bare `mwdialog_check --full` that finds `.ess` saves now asks `[y/N]` before rewriting plugins and
  the load order and suggests `--preserve-saves=strict`; `--yes` skips the question; with no console
  and no `--yes` it refuses and changes nothing. (a3e074a)

### Changed
- `vortex_tidy.bat` tries `py -3` and then `python`, and only pauses when double-clicked; `Play
  Morrowind.bat` uses the same pause rule. (a3e074a)
- Blacklists and other user-edited text lists ignore a byte-order mark. (a3e074a)
- Docs: Python 3.9 minimum; download the release zip, not "Source code"; what makes up the ~24 MB zip;
  the OpenMW converter is optional and not included. (a3e074a)

---

## [0.92-beta] - 2026-11-27 (published 20:20 PT)

Tests (post-release): 3.15 1710 passed, 82 skipped; 3.9 1736 passed, 56 skipped.

### Added
- Default `vortex_tidy_blacklist.txt` and `mwdialog_auto-merge.blacklist.txt` are generated when
  missing. An existing file is never overwritten or added to. (b45e6cc)
- `docs\dev` ships in a deploy too (it was already in the 0.91 zip). (b45e6cc)

### Fixed
- luafix --core-only reported a file that already has every part of a Known Bugs fix, with no header (KB29 on
  Dynamic Object Replacer, repaired by hand before luafix), as "MWSE fixed or changed this file". It now says
  "already fixed"; the status stays no-match ("already-patched" still means our header).
- README: the tes3conv line now says tes3conv is bundled under `tools\tes3conv\`; `tes3diff.py` is a
  developer script and is not deployed. (b45e6cc)

---

## [0.91-beta] - 2026-11-27 (published 19:46 PT)

Tests (post-release): 3.15 1708 passed, 82 skipped; 3.9 1734 passed, 56 skipped.

### Changed
- `docs\dev` ships in the package for the first time.
- Lua suite settings menus refreshed and a player guide added. (07a6fd0)
- The Lua suite guide moved into `docs\`. (9067855)

---

## [0.9-beta] - 2026-11-27 (published 19:12 PT) - first public beta

Tests (post-release): 3.15 1706 passed, 83 skipped; 3.9 1732 passed, 57 skipped.

The first packaged release (`conflict-tools-v0.9-beta.zip`, tag on 6a1c227). Everything in the weekly
sections below is in it. The main commits of the release day (24 in all):

### Added
- A plain-language quick start guide. (317ff46)
- `--undo-all`; `--restore-all` honours `--dry-run`; the quick start points to `--pack-report`. (b68c0f0)
- luafix U1: lists of every object drawn at once are paged. (f0f68ec)
- mwcompanions: never-followers come from plugin lists, with a whitelist. (47d654b)

### Changed
- Beta blockers fixed; shipping default for the OpenMW converter; converter wording. (8034c7b)
- Tidy ends with a short summary; Purge before `--apply` is optional. (7f2bcc4)
- A changed plan at `--apply` is a friendly note, not REFUSED. (c35660f)
- Examples write `--preserve-saves=strict` (the `=` form). (c32b038)
- The suite's own Lua follows the rules luafix sets for other mods; mwfloatfix works by known cells;
  `--play` plugin check. (8ba5870, 0442a6c)
- mwperformers works from a list of known bards per interior. (e3d0f97)
- HUD Companion Health Bar mirrors mwcompanions; guard checks read `isGuard` from the instance. (6a1c227)

---

## Development history before the first release (git)

### Week of 2026-11-23 to 2026-11-27 (before v0.9-beta)

#### Added
- `--soundfix`: sound scripts guarded by GetSoundPlaying are rewritten and recompiled with MWRecompile;
  nested guards get their own state; skip reasons recorded. (d11d49d, c4252c0, c8c1072, 11-24)
- `--preserve-saves[=strict]`: hold back fixes that would break a game in progress. (dfac7d4, 11-24)
- Broken models are moved out and replaced with stand-ins from Morrowind.bsa; models whose links point
  past the header's block count are reported. (32ee5d9, 962bffb, bd701d4, 11-24)
- luafix Known Bugs KB10-KB13 (post-new-game nil weather/UI errors), KB14-KB17, KB19, G1 unregister,
  log shim v6. (6c85d3f, 5fb0f11, 11-24)
- luafix frame-drain and safe-handle patches. (f23d8a8, 11-25)
- Vortex `state.v2` is read as a real LevelDB, with a marker fallback; `--staging` flag. (59ec2da, 11-25)
- mwdialog_check: dialogue tests, a 1024-plugin warning, duplicate and deleted-record fixes. (941a543)
- Tidy `--undo` restores original assets; broken-asset dummies. (9841f3e, 11-25)
- mwconsole (console commands, Tab completion, selection panel, effect inspector). (f95bce2, 05a1d7c)
- luafix `--core-only` for the MWSE core Known Bugs; KB rules from a hand-edit survey; KB51 (MUSE);
  generic tuning rules G2S, G8, U1. (bcf8d59, e38d114, 218c7c7, 11-25)
- Tidy `--no-coins`; a non-blocking warning when core files were altered. (10df85e)
- OpenMW-only mods are handed to the omw2mwse converter (hybrids stay MWSE-first); `--undo` reverses a
  conversion; unconverted packages go to `Off\`. (336a350, 55a6081, f31470a, 2cbb3f4, 0a2bbdd, ffa7ed5,
  193acde, 11-25/26)
- Cell conflicts can mark a plugin as always losing, and an INCOMPATIBLE choice's loser is remembered.
  (08a9014, 1ddb6c3, 52296ab, aedd725)
- `--play` hash check of core files and patches; `--rebaseline-hashes`. (fcf7fef, 6824890, 11-26)
- `deploy.py`, `doc_scan.py` (documented switches checked against the code). (e37ed96, 985951f, d1a4160)
- `tes3diff.py` (optional tes3conv diffs); tes3conv v0.4.1 vendored, later moved to `tools\tes3conv`.
  (510b0b8, 61e3c50, eb9cdba)
- Multipatch gives beast-race NPCs the beast skeleton, grafting bones into a pose model that lacks them.
  (ddd1a0f, 54f7eec)
- Tidy `--pack-report`: one scrubbed archive of logs for a bug report (CT-42). (6834d75)
- luafix KB52: Tamriel Data's Detect Invisibility nil loop (CT-45). (dd31d7e)
- Asset check quarantines actor models whose bounding box crashes the blood splash; every deployed
  model's textures get stand-ins, not only those records name. (477be48, fd2ee3c, 11-27)
- In-game master warnings after reinstalling TR, Tamriel Data or Sky_Main are handled (CT-50). (5c4ce42)

#### Changed
- Install reorganised into subfolders; redistributable tools bundled (texconv, LuaJIT, static audio-only
  FFmpeg, 7-Zip) with MIT LICENSE, GPLv3 text and exact sources. (d88c933, 837839d, 1532786, 1e8f63e,
  8751fcf, 11-23)
- The tools' own files live in `conflict-tools\generated\`; one backup beside generated and plan files;
  no rules file ships. (df89bfe, ad575f1, 11-23/24)
- `--fix` puts the ESM fixes and Placeholder patches back in the load order. (1e9b2c8)
- Suite data: `--fix` rewrites mwfloatfix/mwcollide/mwstranded data last, Cell Fixes as the last word.
  (40ff5a2)
- Bug reports keep tidy sections, attribute mesh textures and omit normal maps. (4dd3cd3)
- `--play` deploys newer Lua tools files; MWSE core fixed only by KB patch; an older version never goes
  over a newer one. (ba85517, 6f13e7d)
- Performers Patch removed; mwperformers keeps one performer per inn. (df8c934, 6983d8e, 11-25)
- One "Off" layout for everything set aside: `Off\<plugin>\<reason>\<path>`. (858adb1, 9969229)
- Release tidy: docs in `docs/`, dev notes in `docs/dev/`, nothing generated in the checkout.
  (0f34b5b, cb8c611, c0a1636, 11-26)
- luafix: general rules run before Known Bugs; 7 KB ids retired; KP1-KP4 removed (now mwpluginpatches
  intercepts); no icon or texture rules (I1, KB20, KB25, KB26 removed). (73de61f, 56783b9, d0bbe6d)
- Tidy works on staged files only; Data Files is left to deploy (CT-41). After a successful MWSE update
  only the core patches are re-applied. (bed3bbd, e30fc09, 11-26)
- `--full` runs pathgrids once, after `--clean` and the last sort, and builds its generated patches once
  (CT-48). (bd1156f, e7aa23e, e352f2d)
- `sync.py` moved into the repo as a one-way tool (repository -> MWManager). (db4a85b)

#### Fixed
- Cell conflicts replay saved answers fast; a kept incompatible plugin wins its other pairs. (40b70c6)
- A wrong header record count no longer rewrites a released plugin. (4c9590c)
- Never edit a master: ASCII renames skip `.esm`, and in-place writes refuse one. (a666ff1)
- Pathgrid cache survives unrelated edits and CRLF deploys (CT-43); console title cleared (CT-49).
  (5b5713a, 6b4227a, 086c845)
- Four issues from MWManager's GUI stress test. (2d754ac)

#### Lua suite
- mwsoundfix MCM page; mwguard address-space readout; mwhangwatch measures address space; one Guard &
  Hang Watch MCM; wall-clock or elapsed MWSE.log timestamps. (3d0e607, 80a432a, e8ea653, 27942c6)
- Personal Effects becomes a mwpluginpatches patch. (0b76018)
- mwpluginpatches intercepts: Watch the Skies, Party Alchemy, Keg Drip, Essential Indicators, Magican't,
  Ahead of the Classes equip pass, Ruins'n'Relics Old Journal; one-shot intercepts unload when done.
  (ee88714, 182a56b, 917ed26, a423689, 71d3049, 079f5c5, 0d186f8, 61aea25)
- mwcriminal: a picked loading door only unlocks; faction goods at rank -1; knocks (MWS-29).
  (dd0b122, b56ce51, 551e034)
- mwexitguard blocks a second New Game in one session. (52d8a93)
- Bard fixes (MWS-27): save guard, WBSR deferred save block, performers restore and timing.
  (0481919, 61888ca, 5aa9353, 778106d, 1ee2f2a)
- Credits for borrowed mods and ideas; Lua bug log author credits corrected. (523679b, f056b67, 473c88f)

### Week of 2026-11-16 to 2026-11-22

#### Added
- Data safety: atomic writes, undo limit, keep the only copy, timeouts; moves journaled before they are
  made; safe record writes and a run lock. (8f781f4, 70f053e, 2556ed8)
- `--fix` re-matches renumbered master references and renamed interiors, and uses Tamriel Data's rename
  map (Translation.txt). (bf12da9, d882f81)
- Master check finds patches the updated master already covers. (a962488)
- luafix rules L1/M1/V1, H7, K1 (exact fixes), S1, A5; door-owner check; Lua bug notes; aggressive log
  shim; Known Bugs KB1-KB4. (1798bd2, 492a57c, b7b71aa, 751ed9d, 9fd81f6)
- Hooks for downstream manager extensions (MWManager). (4322d7e)
- Tidy splash rule: RLE TGA, cap 2048, 24-bit, re-encode only when 10% smaller. (b6a2822, 7362df2)
- Pathgrid repair with a per-cell cache. (756a346)
- Merge recommendations; `mwdialog_auto-merge.blacklist.txt`; auto-merge allows plugins with scripts.
  (8926bf7, dd6c46d, 6e19094)
- Safe choices required for incompatible plugin families (11-23). (76053db, 8bc43c7)
- mwcompanions, the companion core; Companion Sneak absorbed. (8a6a22a, fd0b072)

#### Changed
- Faster default check (ASCII fast path, master-check facts cache). (a0032db)
- Plugins left with nothing are taken out. (034561d)
- Conflict prompt confirms an `.esm`-vs-`.esp` winner and asks again when last time's answer no longer
  fits. (804340f, 40be43e)
- MGE XE grass plugins left out of every run. (e8477a0)
- CELL reference repairs moved from tidy to `--fix`; `--fix` findings go in bug reports. (297a042,
  4768c30, 5781a63)
- Every mw* mod starts disabled; master switches; suite consolidated; own mods use native logging.
  (cd0299c, 5594b5c, 565eaa9)

#### Fixed
- Non-ASCII asset names take their base from cp1252 bytes. (66f9dfb)
- Full-size texture kept in place until its smaller copy is swapped in. (faf1924)
- Audit fixes: no WAV-to-MP3; no repair loses an update; shared game lock. (2f1fa59, a3936b7)

#### Lua suite
- Save-safe UI timers, config after the save, Lua images to real DDS; conditional teleports, floatfix,
  performer keys, save guard, Lost Heir; mwquicktoggle; settings pages; door-lock exits; Graphic
  Herbalism respawn; sound guard MCM; hang watch; P&S, Tales of Seyda Neen and Trainer Log patches.
  (3f47cc1, f46b050, dde179d, 0ce5aeb, 806f7d1, 5d7b73a, 7f58b91)

### Week of 2026-11-11 to 2026-11-15 (git history starts)

#### Added
- First commit of mwdialog_check.py, mwdialog_assets.py and vortex_tidy.py. (26557a6, 11-11 06:39)
- Asset pass speed-ups: sqlite cache, cached model textures, one walk. (b4335a9)
- `--redundant` / `--redundant-auto` / `--redundant-undo`: find plugins doing the same job as another;
  `--full` runs it early and asks. (8b8877a, 0a99686, 25f98e7, 7b288ec)
- Mipmaps only for textures a world model draws; `mwdialog_mip_exempt.txt`. (abddb63)
- Long paths: assets over Windows' 259-character path move to `lp\`; `--longpaths-undo`. (29ea759)
- Master mismatch guard; `--disable-mismatched`. (432526f)
- mwdialog_luafix: static checker and in-place patcher for MWSE Lua habits, wired into tidy; log shim;
  nil guards A1-A4. (97cb9d7, bbab3d7, a34509e)
- Plans are blanked after `--apply`; strict `--apply` enacts only the reviewed plan. (344c1a9, 84930b7)
- README, configs, launchers; relative and Vortex-derived paths; LuaJIT under `tools/`. (dd6eae7, f828118)
- MWSE mod suite (mw* mods) added to the repo. (2f5249c, 11-14)

#### Changed
- AutoMerge measures merged records by their input's masters. (b796749)
- Tidy moves a normal map only when its diffuse exists; normal-map pack folders matched in any
  spelling. (4bee78e, 2b81f2c)
- Human-readable output wrapped at 115 characters. (50a2a8c)
- mwdialog_check.py split into modules; shared TES3 reader; Patch for Purists becomes a sort rule;
  `[NearStart]/[NearEnd]` are `[Order]` rules. (1c251e9, 30be84a, 08ca20d, 874c069)
- mwdialog_multipatch split out; Lua suite optimisations. (5a8f92f, 5ebb53d)

#### Removed
- `mlox_user.txt` (user rules belong in `mwdialog_check.rules.txt`). (2df68b0)
- mwespreplacements (personal load-order patches). (f094ef6)

#### Fixed
- Review fixes: quadratic reads, stderr leak, broad tests, unused imports (PR #1). (27c7810)

---

## Before git (2026-10-28 to 2026-11-10, approx.)

No commits exist for this period. Dates come from the first appearance of each kind of fix in
`fixes.archive.txt` (382 runs, 2026-10-28 16:19 to 2026-11-25), the sort undo log (first entry
2026-10-30 08:26), the legacy script backups, and file creation dates in the Steam install. A feature
was in use by the date given; it may be older.

### 2026-11-09 to 2026-11-10 (approx., from 45 pre-change script backups)
- Backups moved into one folder (`mwdialog_backup`); the fix log is capped at 20 MB and older runs go to
  `fixes.archive.txt` (archive created 2026-11-09 06:00).
- Conflict prompt: answer all, re-ask on a slip of the keyboard, save after each answer, postpone with
  `[s]`, revisit postponed pairs; `--conflict-all-places`; pairs that only overlap a few objects are left
  to mwcollide and counted, not asked.
- Rules file decides `[Order]` pairs, and `.esm`-vs-`.esp` pairs are not asked.
- Asset checks: found-clean cache keyed by size and date; non-ASCII names renamed (and look-alike
  Cyrillic/Greek letters); MP3 tag stripping; power-of-two; repairs done in one ordered pass per file.
- Tidy: OpenMW-only content to `Off\OpenMW\`, BAIN option folders, `Off\<plugin>\<feature>` layout,
  normal maps named by pack, screenshots prefixed with the mod's name.
- Missing normal maps get a flat stand-in; missing icons a visible grey icon; vanished masters dropped
  from patches (2026-11-10).
- Missing meshes get a copy of `mwdialog_dummy.nif`; KF text keys rewritten with Windows line endings
  (2026-11-10 03:59).
- A merged copy for MWManager was set aside as `*.discarded_mwmanager` (2026-11-09 12:11).

### 2026-11-05 to 2026-11-07 (approx.)
- Cell Fixes patch (first run 2026-11-06 05:02); quest name entries without text fixed (11-06).
- Performers Patch (11-05); oversize textures reduced (11-05); `.omwaddon` masters renamed to `.esp`
  (11-05); `mwdialog_check.rules.txt` and cell winners in use (backups from 11-06).
- Tidy in use by 11-06 (`vortex_tidy_blacklist.txt`); normal-map handling reworked (11-07).
- Sound files with junk in front are no longer used; broken textures repaired from Vortex staging;
  unused assets moved out; empty files set aside (11-07). Dummy NIF/KF assets created (11-07).

### 2026-11-01 to 2026-11-03 (approx.)
- AutoMerge (`mwdialog_check AutoMerge.esp`, first 11-01 13:42).
- Cell names that are only spaces fixed; deletions of records other plugins still place undone (11-02).
- mlox rules used in sorting (mlox_user.txt backup 11-02).
- Asset check: missing models, icons, textures and sounds get stand-ins; files Vortex did not deploy are
  copied from the mod folder; files sent to `.Orphaned` brought back (11-03).

### 2026-10-28 to 2026-10-31 (approx.)
- First recorded `--fix` run (2026-10-28 16:19): orphaned and dead dialogue responses, missing journals
  and topics in conditions and result scripts, PNAM/NNAM re-linking, PNAM loops, missing voice files,
  unnamed topics, QSTR flags, edits to master references that no longer exist, persistent/temporary
  mismatches. The `mwdialog_check - ESM fixes.esp` patch is written from the first day.
- First `--sort` with an undo log (10-30 08:26).
- Multipatch, PlaceholderCell patch, placeholder objects for things scripts need, header size sync,
  record cleaning, header record counts (10-30). bsapack.dej.exe built (10-30).
- Missing enchantments and inventory items repaired (10-31). `Play Morrowind.bat` created (10-31).

---

## Sources and gaps

Sources: git history (310 commits, 2026-11-11 to 2026-11-29); GitHub release pages v0.9-beta to
v0.95-beta (current text); `dist/RELEASE_NOTES-v*.md`; `backups\fixes.archive.txt` and
`mwdialog_fixes.log`; `generated\mwdialog_loadorder_undo.txt`; `backups\legacy\scripts\` and
`backups\legacy\mwdialog_backup\legacy\`; `_deploy_backups\` (2026-11-25 onward); MWManager's
`tools\steam-upstream\previous-*` copies; file dates in the Steam install.

Gaps:
- Early October to 2026-10-27: nothing found. The Steam install itself dates from 2026-10-18, and the
  fix archive starts 2026-10-28. Any work on another install or machine before then is not recorded here.
- 2026-10-28 to 2026-11-06: features are dated by first appearance in logs only; no code copies exist.
- Pre-git backups are named for the change about to be made, so each date is when work started on that
  change, not when it was finished.
- Deploy backups start 2026-11-25 and only add deploy times; they show no changes git lacks.
