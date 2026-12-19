# Morrowind Conflict Tools: Architecture and Function Reference

This file explains how the Python tools and the Lua suite are built: which module owns each job, the main entry points, and the switches that trigger them. The full switch reference is in [README.md](../README.md). Real fix examples and totals from a test install are in [FIELD_GUIDE.md](FIELD_GUIDE.md). Third-party Lua bugs are in [dev/LUA_MOD_BUGS.md](dev/LUA_MOD_BUGS.md).

The tools are by dej (dejunai). Python 3.9 or newer, standard library only.

## Contents

1. [Overview and module map](#1-overview-and-module-map)
2. [Plugin integrity and cleaning](#2-plugin-integrity-and-cleaning)
3. [Dialogue and INFO chains](#3-dialogue-and-info-chains)
4. [Cell conflicts, land moves and footing](#4-cell-conflicts-land-moves-and-footing)
5. [AutoMerge and Multipatch](#5-automerge-and-multipatch)
6. [Performers](#6-performers)
7. [ScriptFix and sound repair](#7-scriptfix-and-sound-repair)
8. [Asset checks and stand-ins](#8-asset-checks-and-stand-ins)
9. [Vortex staging (vortex_tidy)](#9-vortex-staging-vortex_tidy)
10. [Lua analysis and KnownBugs](#10-lua-analysis-and-knownbugs)
11. [Load order, rules and --play](#11-load-order-rules-and---play)
12. [State, backups and undo](#12-state-backups-and-undo)
13. [MWSE suite notes](#13-mwse-suite-notes)
14. [Files, exit codes and environment](#14-files-exit-codes-and-environment)
15. [Keeping a game in progress](#15-keeping-a-game-in-progress)
16. [Bringing saves up to date](#16-bringing-saves-up-to-date)

---

## 1. Overview and module map

The suite has three scopes:

- **Staging (`vortex_tidy.py`)**: works on Vortex mod folders before deploy. It sorts files, repairs assets, and runs the Lua checker on staged mods.
- **Plugins (`mwdialog_check.py`)**: works on `Data Files` and the load order. It checks plugins, fixes records and dialogue, sorts, builds patches, and starts the game.
- **Lua (`mwdialog_luafix.py`)**: parses MWSE Lua into a syntax tree, finds risky patterns, and patches them.

`mwdialog_check.py` and `vortex_tidy.py` are the entry points. Most logic lives in helper modules, and the main scripts import the helper names back so tests and other modules can still call them by their old names.

| Module | Job |
| --- | --- |
| `mwdialog_tes3.py` | Read, check and write plugin bytes; record and subrecord parsing; safe writes |
| `mwdialog_records.py` | Cell, reference and land helpers; record merging; clean checks |
| `mwdialog_patchfile.py` | Build and write generated patches (`mwdialog_check - ESM fixes.esp`, placeholders) |
| `mwdialog_multipatch.py` | Build `mwdialog_check Multipatch.esp` |
| `mwdialog_mergeplan.py` | Suggest plugin merges (`--merge-plan`) |
| `mwdialog_scriptfix.py` | Rewrite and recompile bad scripts (`--scriptfix`) |
| `mwdialog_lua.py` | Pure-Python Lua 5.1/LuaJIT lexer and parser |
| `mwdialog_luafix.py` | Rules, KnownBugs and patching for MWSE Lua |
| `mwdialog_luafix_kb.py` | KnownBugs rules KB23 and KB29-KB50 (data only) |
| `mwdialog_cellfix.py` | Cell conflict analysis, the conflict session, suite data writers and the Cell Fixes builder (`fix_cell_winners`); used by `mwdialog_check.py` |
| `mwdialog_footing.py` | 3D collision raycasting, footing rescue, float drops, adrift objects |
| `mwdialog_crosscell.py` | References moved between outdoor cells |
| `mwdialog_cellmods.py` | Data files for the in-game suite (`mwcollide`, `mwfloatfix`, `mwstranded`, `mwperformers`) |
| `mwdialog_cellorder.py` | Load-order rules from dialogue cell filters |
| `mwdialog_anthology_override.py` | Detect moved land between incompatible landscape mods |
| `mwdialog_ownership.py` | Ownership checks shared by the check and Cell Fixes |
| `mwdialog_pathgrid.py` | Pathgrid repairs for `--fix` |
| `mwdialog_seams.py` | Close land seams between neighbouring cells |
| `mwdialog_voicecarry.py` | Carry voice add-on lines to re-saved responses; companion copy rules |
| `mwdialog_bsa.py` | Read BSA archive file lists |
| `mwdialog_media.py` | DDS, NIF and sound checks; placeholders; stand-in files |
| `mwdialog_assets.py` | Asset checks, texture reduction, dummy rules for staged mods |
| `mwdialog_dummies.py` | Stand-in files for broken assets (made in code, or core game file copies) and core game file lookups; used by `vortex_tidy.py` |
| `mwdialog_assetjournal.py` | Keep asset originals before repairs and put them back on `--undo`; used by `vortex_tidy.py` |
| `mwdialog_staged.py` | Read a Vortex staging folder and its mod files |
| `mwdialog_offlayout.py` | Off folder layout and reason names |
| `mwdialog_loadorder.py` | Rule parsing, ini game files, load order file, sort snapshot |
| `mwdialog_sortcheck.py` | Does a new order change which version of a record wins? |
| `mwdialog_masters.py` | Master lists, added masters, master check for `--play` |
| `mwdialog_redundant.py` | Find redundant plugins and unneeded records |
| `mwdialog_restore.py` | Restore, clean-up and date restore commands |
| `mwdialog_generated.py` | Files `--fix` puts in or changes in Data Files |
| `mwdialog_datatree.py` | Data Files tree and archive lookup |
| `mwdialog_bugreports.py` | Author bug reports (`<plugin>.bugreport.txt`) |
| `mwdialog_hashes.py` | Hashes of core files and our patches; patch hash hook |
| `mwdialog_quests.py` | Quest data for the suite |
| `mwdialog_mgeghosts.py` | MGE XE distant-land overrides for hidden objects |
| `mwdialog_console.py` | Console questions, window title, fix log rotation |
| `mwdialog_text.py` | Line formatting, printing |
| `mwdialog_planfile.py` | Atomic plan file writes |
| `mwdialog_logcapture.py` | Archive game logs after `--play` (`--capture-logs`) |
| `mwdialog_fullreport.py` | Per-step summary of `--full` |
| `mwdialog_ascii_journal.py` | Journal of ASCII renames for patch rebuilds |
| `mwdialog_longpaths.py` | Shorten paths over MAX_PATH |
| `mwdialog_ourplugins.py` | Names and load slots of generated plugins |
| `mwdialog_state.py` | Small record files: merged, disabled, winners, answers |
| `mwdialog_backup.py` | Backup paths and lookup |
| `mwdialog_paths.py` | Path helpers, run lock, Vortex folders, Lua deploy |
| `mwdialog_report.py` | Report output and `--pack-report` zipping |

Other files: `.bat` launchers run the Python tools. `tests\` holds the pytest suite; run it as `pytest tests` (a plain `pytest` also finds old copies under `_backup\`). `MW_SRC` points the tests at another copy of the scripts. `diag\` is local, untracked, and not part of any workflow.

---

## 2. Plugin integrity and cleaning

Morrowind plugins hold records (`CELL`, `INFO`, `ACTI`...) with subrecords. Dirty edits are common: evil GMSTs, identical-to-master records, duplicate placements, junk cells and out-of-order `XSCL` subrecords.

`mwdialog_tes3.py` reads and writes plugin bytes without loss. Strings use a CP1252 codec that round-trips any byte. `mwdialog_records.py` holds the record checks. `mwdialog_patchfile.py` writes fixes for masters. `record_at` and `check_unchanged` refuse a stale offset when a plugin changed after the scan: Cell Fixes and Multipatch use them before slicing saved offsets, so a redeploy mid-run gives a warning and leaves that plugin's fixes out instead of writing a wrong record. Cell Fixes writes at most 255 masters and names any left out; a rules file it cannot read prints a warning.

- `.esm` files are never rewritten. Master fixes go to `mwdialog_check - ESM fixes.esp`.
- `run_clean` (`--clean`, `--all`, `--full`): removes evil GMSTs, duplicate references, duplicate records, redundant `AMBI`/`WHGT`, empty CELL records that have no references, no `LAND` or `PGRD` record in the plugin and whose name no dialogue cell filter, `not cell` condition or script looks up (like TESTool), and ITM junk cells (such as `ToddTest`). `--preserve-saves=strict` keeps them.
- `clean_cell`, `rewrite_cell_refs`, `drop_cell_refs`, `misplaced_duplicates`: cell-level clean and duplicate handling in `mwdialog_records.py`.
- `late_scales`: moves out-of-order `XSCL` scale subrecords back to their legal place.
- `write_patch`: writes `mwdialog_check - ESM fixes.esp` for master-level problems.
- `_check_empty_master_cells` (`--fix`): the same empty-cell rule for third-party masters. A master's CELL record with no references, no header settings besides `NAME`/`DATA`, no region data (`RGNN`), no `LAND` or `PGRD` record for that cell in any loaded plugin, not defined by another plugin (no override), and not named by a door, script, dialogue cell filter or `not cell` condition gets an `item_fixes` entry with `delete_in_patch`; `apply_item_fixes` adds a CELL record to `mwdialog_check - ESM fixes.esp` that holds the cell's `NAME`/`DATA` header and `DELE`. Official masters (`Morrowind.esm`, `Tribunal.esm`, `Bloodmoon.esm`) are never cleaned. The master is not changed.
- `master_usage`, `unused_masters`, `remove_unused_masters` (`mwdialog_masters.py`; `--remove-unused-masters`, and every `--full` run): remove a master an `.esp` header lists but nothing uses (no CELL reference index, no record/cell/topic override, no used name it defines; kept when the master is not installed or a reference is malformed). CELL `FRMR`/`MVRF` master numbers of later masters are renumbered; `remap_master_refs` does that for a plugin's bytes. `.esm` is never edited; `.bak` first, date kept.
- `apply_item_fixes`: fixes broken item models in place. For records that do not exist it only collects corrected copies for the Multipatch (`dangling_overrides`).
- `read_td_renames`: reads Tamriel Data `Translation.txt` and follows old IDs.
- `_check_headers`: syncs master sizes only. A wrong record count is INFO and is fixed only when the plugin is rewritten for a real repair.
- `--sync-master-sizes` updates third-party master size fields with backups; `--full` always does this.

Tracked object IDs with `--trace`. Author and description are shown or set with `--header`, `--set-author`, `--set-description`.

---

## 3. Dialogue and INFO chains

A topic (`DIAL`) holds responses (`INFO`). Each response has its own ID (`INAM`), a previous link (`PNAM`) and a next link (`NNAM`). The checker reads both links, but places responses by `PNAM`. That is how the game merges them: file by file, each after its previous link.

`scan` builds the graph across all active plugins. `plan_fixes` groups repairs by plugin. `apply_plan` and `run_fix` (`--fix`) apply them.

- A `PNAM` that points to itself, to a missing response, or to a deleted one is an ERROR. It is re-linked: past deleted responses to their old slot, else to the response before it in the same plugin, else to the end of the topic, else to the top.
- A broken `NNAM` is a note and is left alone. A self-pointing `NNAM` is cleared.
- A loop is an ERROR only when all its links come from one plugin. It is broken by re-linking to a response outside the loop.
- A response outside any topic, with no ID, or a duplicate (the earlier copy) is deleted. When a response is deleted, every `PNAM` and `NNAM` in that file that pointed at it is re-pointed to its own link.
- `_check_hidden` reports a response that can never play because a catch-all line from another plugin sits above it and matches every case it matches. Multipatch moves that catch-all below the hidden lines (see section 5).
- Result scripts that add a topic or set a journal that does not exist are commented out.
- Voice paths (`SNAM`) are checked against loose files and BSAs. Missing files are reported or removed; `--no-sounds` skips the sound checks.
- Conditions are checked: speaker, race, class, faction, cell, rank, sex, disposition, global, journal, item, and `Local`/`NotLocal` variables against the speaker's script. A missing variable names the plugin that supplied the script.
- Topics with no live response and quest flags on non-journal responses are reported or cleaned.

---

## 4. Cell conflicts, land moves and footing

Cell conflicts come in three forms: disagreeing cell attributes (name, region, lighting), moved land by major overhauls, and lost footing for actors and objects.

`mwdialog_cellfix.py` owns this work: `run_cell_conflicts`, the conflict session, `write_suite_data`, `moved_and_replaced` and `fix_cell_winners`. `mwdialog_check.py` imports those names back.

- `run_cell_conflicts` (`--cell-conflicts`) ranks conflicting plugin pairs. It writes the suite data files (`mwcollide_data.json`, `mwfloatfix_data.json`, `mwstranded_data.json`, `mwperformers_data.json`) and asks about hard conflicts in a console. `--only-incompatible`, `--only-new`, `--fresh-answers`, `--use-answers`, `--conflict-min`, `--conflict-top`, `--conflict-all`, `--conflict-all-places`, `--collide-radius` and `--no-interactive` shape this step.
- `mwdialog_anthology_override.py` finds hard landscape moves by script coordinates (`SetPos`, `PositionCell`) and pathgrids. Incompatible pairs must lose one side.
- Choices `[7]` and `[8]` (`<plugin> always loses`) add a dated line to `generated\mwdialog_check.conflict.blacklist.txt`. Listed plugins get no conflict questions and `--sort` loads them early. Delete a line to take a plugin back.
- A plugin turned off in an INCOMPATIBLE pair is recorded in `generated\mwdialog_incompatible_losers.txt`. While the winner is active, the loser stays off in its other incompatibilities without asking.
- `mwdialog_footing.py` raycasts against NIF collision geometry (`RootCollisionNode`) and `LAND` heights. `find_footing` searches 128 units around, then up to 4096, for dry level ground, at most 64 units from the old height. It runs inside `fix_cell_winners` during `--fix`.
- `find_float_drops` lowers loose items and small statics onto what is under them now, into Cell Fixes. Interiors are handled in game by `mwfloatfix`.
- `find_adrift` deletes objects that float more than 8192 units above everything under them and lists those between 2048 and 8192. Markers, scripted objects, actors and stashes are left alone.
- `find_cross_cell` reports outdoor references a later plugin put in another cell. `--cross-cell=clamp` or `move` handles references with no move record. `--cross-cell-unmove` and `--cross-cell-moves` cancel or keep moves of scripted or dialogue-named objects.
- `fix_cell_winners` builds `mwdialog_check Cell Fixes.esp`: doubled objects, footing moves, terrain seams, float drops, pathgrids, owner fixes, rebuilt-interior winners and copied-companion cleanup. `mwdialog_patch_inputs.json` records which plugins it was built with.

---

## 5. AutoMerge and Multipatch

Morrowind loads at most 255 plugins; MWSE and MGE XE load at most 1024. A list over 255 gets a note, over 1024 a warning, and a scan adds a WARN on plugin 1025. Merging frees slots.

- **AutoMerge** (`run_auto_merge`, `--auto-merge`): merges active `.esp` plugins that have no cell, land or pathgrid edits and do not change what wins against other plugins. The output is `mwdialog_check AutoMerge.esp` (or `--merge-name`). Inputs are deactivated. `mwdialog_auto-merge.blacklist.txt` lists plugins that are never merged; it is created with `XE Sky Variations.esp` when missing and is never overwritten.
- **`--merge`** (`run_merge`, `build_merge`): merges named inputs into one output plugin. `--merge-all` and `--merge-with` adjust the checks.
- **`--merge-plan`** (`mwdialog_mergeplan.py`): suggests merges for plugins with cells, land or pathgrids. Writes `mwdialog_merge_plan.txt` and `.json`. `--plan-size` sets the group limit.
- **`--unmerge`**: turns the merged inputs back on and removes the merged plugin. Refused with `--preserve-saves=strict`.
- **Multipatch** (`run_multipatch`, `--multipatch`, `--all`, `--full`): builds `mwdialog_check Multipatch.esp`. It merges leveled lists, sets fog density 0 to 0.01, keeps exterior cell names, flags known summoned creatures persistent (`summon_persist_fixes`: the tes3cmd/TES3Merge list, when the winning `CREA` record lacks the persistent flag), and merges objects field by field unless `--no-merge-objects`.
- NPC merges keep the race and sex from the last plugin that changed them and take a head and hair that fit that race and sex. A second item for one slot that the merge alone produced is dropped.
- Beast-race NPCs with no model or a humanoid skeleton get the beast skeleton `base_animkna.nif` (`beast_skeleton_fixes`). Beast-race NPCs with a pose model lacking beast bones get a copy with the bones grafted (`beast_pose_fixes`). `--no-beast-skeleton` turns both off.
- Dangling references (an enchantment, script, item, spell, faction, head, hair, sound, owner, key, trap or soul that no plugin defines) are removed by override records in Multipatch. `--fix` lists them.
- A catch-all response that hides other lines is deleted in Multipatch and re-added under a new ID below the hidden lines. A response a plugin re-linked after its own new lines is moved the same way.
- `mwdialog_voicecarry.py`: `carry_voices` puts a voice add-on's start lines back on responses a later plugin re-saved, and on copied companions with the voiced text (`--no-voice-carry` turns it off). `placed_copies` deletes a companion's original where a later mod's copy stands in the same cell (`--no-copy-dedupe`). `companion_copies.txt` takes `keep = <npc id>` and `no-voice = <npc id or plugin>`.

---

## 6. Performers

Several overhauls place bards in the same tavern. No plugin is built for this. `mwdialog_check` writes `MWSE\config\mwperformers_data.json` (by `--cell-conflicts` and `--fix`), listing each interior that has performers and who they are.

The in-game `mwperformers` module picks one performer per listed interior at random and keeps that pick on the player. The others stop playing through `scriptExecute`, a plain animation and a stopped song. Nobody is disabled or deleted, and they can still be talked to.

`retire_performers_patch` (`--fix`) sets aside a `mwdialog_check Performers Patch.esp` from an earlier version and removes it from the load order. `--preserve-saves` skips this.

---

## 7. ScriptFix and sound repair

Morrowind's `GetSoundPlaying` returns 0 for some object sounds even while they play. A script that tests it every frame and restarts `PlayLoopSound3D` runs every frame and causes stutter.

`mwdialog_scriptfix.py` (`run_scriptfix`, `--scriptfix`, also inside `--fix` unless `--no-scriptfix`) makes three changes:

- `rewrite`: replaces a `GetSoundPlaying` polling loop with a state variable.
- `self_target`: makes `AddItem`/`RemoveItem` implicit when the line names the script's own object.
- `elseif_open`: turns a conditional chain that opens with `elseif` into `if`. An `elseif` that follows an `endif` that closed an earlier conditional is reported only.

The fixed, reported and left cases go to `MWSE\config\mwconditionals_data.json` for the suite's Conditionals page. `run_mwrecompile` compiles rewritten scripts with `tools\MWRecompile\MWRecompile.exe` into `mwdialog_check - MWScriptFix.esp`. A script is changed only when its unchanged source recompiles to its shipped bytecode. `--scriptfix-report` writes the report only; `--scriptfix-undo` removes the patch; `--scriptfix-loop-mode` chooses `flag` (default, with in-game re-arm) or `restart` (also on cell change). `--mwrecompile` sets the compiler path. `--preserve-saves` skips the step because it adds script variables.

`--repair-sounds` (`run_repair_sounds`) re-saves damaged sound files the active plugins play (24/32-bit or odd WAVs, damaged or huge MP3 tags) with bundled ffmpeg, keeping the original under `Off\<plugin>\<path>`. No plugin is changed. Missing files get silent stand-ins from `--fix` or `--asset-check`.

`write_sound_cache` (`mwdialog_soundcache.py`) writes `Data Files\MWSE\config\mwsoundguard_data.json` at the end of a `--fix` that changed something.

---

## 8. Asset checks and stand-ins

`mwdialog_media.py` reads DDS headers, NIF structure and sound formats. `mwdialog_assets.py` checks loose files and BSAs (`mwdialog_bsa.py`, `mwdialog_datatree.py`).

- `--asset-check` checks models, textures, icons, sounds, music, videos and fonts named by records, scripts and `Morrowind.ini`.
- Textures over 2048 pixels are reduced unless `--no-reduce-textures` or `--no-reduce-splash`. `--restore-textures` puts them back.
- Unused textures and sounds move to `Off\<plugin>\unused assets\`; `--restore-unused` puts them back.
- Missing files get stand-ins: a small code-made texture, icon or sound, or a copy of a core game file. The list is `mwdialog_generated_files.txt`; `--remove-generated` removes them when their size is unchanged.
- Models with no model or a broken model get the Dwemer coin from `Morrowind.bsa`, or an empty model made in code (`--no-coins`), or always when the coin is missing. A one-time warning says when core game files are altered.
- `mwdialog_mip_exempt.txt` lets the user exempt textures or meshes from mipmap checks. `mwdialog_longpaths.json` records paths shortened to fit MAX_PATH (`--longpaths-undo`).
- Bug reports: `--bug-reports` writes `<plugin>.bugreport.txt`; `--no-bug-reports` turns them off.
- A failed actor-model or mipmap pass is a WARN in the report, not a silent gap. Asset repairs journal a move before it is made (`--restore-unused` still finds it after a crash); the `broken` repair keeps a dated copy when a mod update puts a new file over the first kept original; an unknown repair kind is left as it is.

---

## 9. Vortex staging (vortex_tidy)

`vortex_tidy.py` reads mod folders in Vortex staging (from Vortex settings or `--staging`). It writes a plan to `plans\vortex_tidy_plan.txt`. `--apply` recomputes the plan and refuses (exit 2) when it differs from the reviewed plan. `--undo` reverses the last apply. `--force` lets undo overwrite files changed since.

- **File layout**: documents go to `Docs\` and root images to `Screenshots\`, both renamed `<mod name> - <file>`. Everything else that is not game data goes to `Extras\`. Game folders, plugins, archives, `*-metadata.toml` files and `Off\` stay. Mods that install into the game folder (an `.exe`, `.dll` at root) and blacklisted mods are left alone. `--only` and `--skip` filter folders.
- **Off folder**: everything set aside goes to `Off\<plugin>\<reason>\<path>`, one fixed layout. `docs\dev\OFF-LAYOUT.md` lists the reasons. Older layouts in a mod are migrated in the same plan and journal.
- **Grass plugins**: MGE XE grass plugins (only statics and cells) move to `Grass\`.
- **OpenMW content**: OpenMW-only files of a mod that has MWSE Lua go to `Off\<plugin>\OpenMW\`. An `.omwaddon` with no `.esp` or `.esm` and no OpenMW scripts is renamed `.esp`.
- **OpenMW-only mods**: a mod with `*.omwscripts` and no MWSE Lua of its own is handled by the optional `omw2mwse` converter if it is found on PATH or beside the tools. Nothing ships it. `--convert-omwscripts=normal` or `hardcode` picks the mode; `--no-convert-omwscripts` turns conversion off. The plan shows a preview. `--apply` checks a preview digest and refuses when it changed. A blocked or failed conversion writes nothing and is noted. Without conversion, the whole package moves to `Off\<plugin>\OpenMW\`.
- **Normal maps**: OpenMW-only normal maps whose diffuse texture exists move to `Off\<plugin>\normal maps\`.
- **Broken assets**: empty, wrong-format, truncated, crashing or silent files move to `Off\<plugin>\broken\` and a small valid stand-in takes their place, marked `<original>.tidy-dummy`. The stand-in builders and core game file lookups live in `mwdialog_dummies.py`. `--no-coins` chooses the invisible model over the Dwemer coin.
- **Asset journal**: `mwdialog_assetjournal.py` (`AssetJournal`) keeps every file a repair can change before the repair, and `--undo` puts the originals back.
- **Lua**: the Lua check runs on staged mods (or only with `--lua-only`); `--no-lua` skips it. See section 10.
- **Console output**: progress stays short: one line per mod for moves and asset repairs, one line for the normal-map note, and one heading with one line per Lua file. Lua findings print by degree and rule (`reported 2 [A3], 1 [G5]`; then `reported-serious`, `medium ...`, `high ...`). `high` findings are patched by `--apply`; `medium` findings need medium confidence (`--lua-level medium`); the rest are reports. `Lua findings by rule` and the patch count print above the summary block, which ends with plain-English lines. Full details stay in the plan file.
- **Empty bugreports**: an empty `bugreports\` folder that tidy made or emptied in this run is removed at the end.
- **Safety**: Data Files and the game folder are refused as staging paths. A write over a staged file replaces it, so a Vortex hard link is broken, not written through. Names from plugins, models, archives and staging packages are checked to stay inside their own folder. In-place writes keep hard links but refuse symbolic links and junctions. Reads and pattern matches on untrusted data have size and time limits. `--pack-report` packs logs and generated files into a zip with paths, user name, PC name and SID replaced.
- **After MWSE update**: `--after-mwse-update <code>` with `--mwse-version-before` re-applies the core KnownBugs patches only when the update succeeded and `mwse-version.txt` changed. A hand update is noticed on the next run through `vortex_tidy_mwse_version.txt`.

---

## 10. Lua analysis and KnownBugs

`mwdialog_luafix.py` parses each `.lua` under `MWSE\mods` with `mwdialog_lua.py` (a real tokenizer and parser, not regexes). Each finding has a confidence: `high` is patched by `--apply`, `medium` only with `--level medium`, the rest are reported. The console groups each file's findings by degree and rule: reported, reported-serious, medium and high, with counts in brackets. A patch is a few token edits; encoding, line endings and line numbers stay the same. A patched file is written only when LuaJIT (or `luac`, or `lupa`) compiles it. Results are cached by content (`--no-cache` reads again).

- `--staging`, `--luajit`, `--no-syntax-check`, `--diff`, `--json`, `--all`, `--include-own`, `--log-shim-always`, `--lua-log` shape the run.
- `--core-only [FOLDER]` checks and patches only the MWSE core files named by a KnownBugs rule (KB3 and KB4 in `exclusionspage.lua`). It uses no plan file and returns one status per file: `applied`, `already-patched`, `no-match`, `partial` or `refused`. Exit codes: 0 done, 1 lock held, 2 refused, 3 partial, 4 no such folder.
- `--apply` takes the reviewed plan; `--undo` puts patched files back from the journal (a changed file stays unless `--force`).
- The suite's own mods (listed in `ownmods.json`, plus `exemptMods`) are skipped. With `--include-own` only A1-A5 and F1 apply to them.
- Rules run before KnownBugs. A KnownBugs part applies only where no rule matched. A new KB entry must state why no rule can express it.

### Rules

| ID | Finds | Action |
| --- | --- | --- |
| G1 | Event priority 10000 or more in absolute value | Compress to 9000-9999, order kept (`priorityMode` `keepOrder`), or 1000-1999 (`clamp`) |
| G2 | Per-frame handler that only polls state | Run every `minInterval` (0.35 s) |
| G2S | Per-frame handler that scans the world and shows nothing frame-critical | Run every `minInterval` |
| G3 | Repeating timer under 0.35 s that only polls | Raise to 0.35 s |
| G4 | One-shot handler that never unregisters | Unregister when done |
| G5 | Per-frame costs: uncached lookups, file I/O, allocations, message boxes | Report |
| G6 | `tes3.getReference` in a frequent handler or fast timer | Report |
| G7 | `tes3.rayTest` every frame or in a frequent handler without limit | Report |
| G8 | Same message box in a combat-event handler | Show at most once per `messageInterval` (10 s) |
| A1-A8 | Nil-unsafe access: `ref.data`, keybind, lookup results, event fields, `.head`/`.hair`, cell `.region`, `e.target.mobile`, `.animationController` | Nil guard |
| B1 | UI element used after `:destroy()` | Report |
| C1 | Console command sent through `tes3.runLegacyScript` | Report |
| D1 | `infoFilter` handler doing costly work before checking `e.passes` | Early return |
| F1 | Log spam | Log shim |
| F2 | Logger at DEBUG or TRACE | Set to INFO |
| F3 | Boolean concatenated into log text | `tostring()` |
| H1 | `event.register` inside a handler that runs again | `isRegistered` guard for named handlers; report for anonymous |
| H2 | Repeating timer started again and never cancelled | Cancel old timer (medium) or report |
| H3-H7 | Accidental globals, game data read at load, `require` cycles, message box in a loop, missing table field | Report |
| I2, I3 | UI timer running through a save; config written in a save handler | Skip while saving; write after |
| L1 | Link-walking or counting `while` loop with no limit | Cap at 10000 turns |
| M1 | `enterFrame` handler with no UI work | Return in menu mode |
| HK1 | Input handler that does world work without a menu check | Return in menu mode |
| P1 | `ref.data` written on a non-actor without `ref.modified` | Report |
| R1 | Timer callback holding an unguarded reference | Safe handle; return when gone |
| S1 | `tes3.getSoundPlaying` on a non-player reference to decide a restart | Report (`mwsoundguard` caps it) |
| T1 | Named timer callback with no `timer.register` | Report |
| U1 | Per-frame `.text` write with the same value; list drawn all at once | Write only when changed; page at 100 rows |
| V1 | Number before a vector in `*`, `+`, `-` | Move the number after the vector |
| Y1 | Syntax LuaJIT always rejects: `(` on a later line, missing `,` | Move `(` up; add the comma |

### KnownBugs and reference-safety patches

KnownBugs are exact text replacements for a named third-party mod or MWSE core file. Each applies whole or not at all, and only where no general rule matched. Ranges in use: **KB1-KB4, KB6-KB17, KB19, KB23, KB29-KB50, KB52-KB54**. There is no KB18. KB5, KB28 and KB51 were retired because a rule now covers them.

- KB1-KB4: Attend Me followers, UI Expansion dialogue cache, MWSE core `ExclusionsPage` crash and unbounded list (pages of 100).
- KB6-KB17 and KB19: specific nil and logic bugs in OpenUI, Friends & Frens, Tamriel Data, Directional Sunrays, Robe'n'Hood, Nocturnal Moths, UI Expansion, Keg Drip and others.
- KB23 and KB29-KB50: listed in `mwdialog_luafix_kb.py` (`WHAT` and `PARTS`). Main themes: missing globals, nil checks before cell and reference reads, handlers that register again every load, stacking timers, read-only item data, wrong event fields, NPC items on the player.
- KB52: Tamriel Data `magic.lua` keeps stale references between saves in its invisibility pass.
- KB53: Animated Dialogue 2.4.0 caches particle controller pointers across a freed object during dialogue.
- KB54: Keep This does not refresh its tile icon when an item is marked or unmarked in the inventory.
- KR1-KR3: reference-safety patches for AURA's fade timer and Attend Me's follow and recall timers. Applied by default; `skipKnown` leaves a named patch out.

### Settings and log shim

luafix reads its defaults, then `Data Files\MWSE\config\mwguard.json` (shared keys and its `luafix` section), then `generated\mwdialog_luafix.json`. Keys include `priorityLimit`, `priorityMode`, `priorityClampTo`, `minInterval`, `messageInterval`, `exemptMods`, `enabled`, `logSpamGuard`, `logShimWhenMwguard`, `skipKnown`, `skipRules` and the `log` table (`scope`, `perSecond` 25, `maxMB` 2, `keepOld` 1, `flushSeconds` 2, `lifecycleMax` 5, `keepPatterns`).

The log shim (F1) wraps `print` and `mwse.log`. A mod's routine lines past its allowance go to `Data Files\MWSE\logs\<mod>.log`, which starts new each session (the last one is kept as `<mod>.old.log`). Errors and lifecycle lines still reach `MWSE.log`. The shim is version 8. Lua files are read as bytes, so CRLF line endings stay as the mod shipped them.

---

## 11. Load order, rules and --play

`--sort` orders active plugins: masters first, then rules. The order is written to `generated\mwdialog_load_order.txt`, and plugin dates are set one day apart from 2000-01-01.

- Rules come from `generated\mwdialog_check.rules.txt` (`[Order]`, `[NearStart]`, `[NearEnd]`, `[Exact]`), then `mlox\mlox_user.txt` and `mlox_base.txt` in the game folder. A rule that contradicts an earlier one is skipped. `--no-mlox-rules` uses only the tools file.
- `--sort` writes a `[Context]` section into the rules file for patches. `mwdialog_cellorder.py` adds rules from dialogue cell filters. `--no-content-order` turns these off; `--no-add-masters` keeps only the order rule.
- `compute_order`, `run_sort`, `content_rules`, `run_update_rules` live in `mwdialog_check.py`. `--update-rules` comments out contradicted mlox steps in a copy, with backups, and never edits your own file.
- `--add-all-esp` turns on every plugin in Data Files except MGE XE grass plugins, merged-away plugins and plugins turned off by `--fix` or `--redundant`.
- `--restore-dates` undoes the last sort's dates.
- **Follow-ups**: when a sort changes which version of a record wins, and after `--auto-merge` or `--unmerge`, `--fix --multipatch` runs. `--no-follow-up` / `--no-follow-fix` skips it. `mwdialog_sortcheck.py` decides whether a swap matters. Inside `--full`, sorts carry `--no-follow-up`; when swapped plugins change the same record, the sort lists them and prints `--fix and --multipatch are deferred to the end of --full.`

**`--play`** starts `Morrowind.exe` directly, skipping the launcher, after any other steps, or alone:

1. `check_masters_for_play`: every active plugin's masters must be active, present and loaded before it. Else refuse with exit 3 (`PLAY_REFUSED 3 masters`). `--play-anyway` starts it anyway.
2. Sort snapshot check: a mod added or updated since `--sort` that would load among or after our patches is refused with exit 6 (`sort_needed`). `--play-anyway` starts it.
3. `check_plugins_for_play`: plugins added, removed or resized since our patches were built refuse with exit 5 (`plugins_changed`). In a console it asks `[y/N]`. `--play-anyway` starts it.
4. Hash check (`mwdialog_hashes.py`): core `.esm`/`.bsa` files and our patches must match `mwdialog_play_hashes.json`. Else refuse with exit 4 (`hash_check`). `--play-force` starts anyway; `--rebaseline-hashes` accepts the current files.
5. Write `Morrowind.ini`'s `[Game Files]` from the list, then deploy `lua tools\` into Data Files (`deploy_lua_tools` in `mwdialog_paths.py`), with backups. Files an earlier deploy made for items no longer in `lua tools\` are removed, backed up and listed; `mwdialog_paths.py --undo-lua-prune` puts them back.
6. Start the game with `SteamAppId` set (`--steam-appid`, `--exe`).

`--capture-logs` with `--play` starts a hidden watcher. It copies and scrubs `MWSE.log`, logs, `Warnings.txt`, `Morrowind.ini` and crash events into `reports\log-captures\<date-time>\` when the game exits. Folder names end in `-crash` on a crash. The newest 20 captures are kept.

`mwdialog_check` also reads `--plugins`, `--ini`, `--openmw-cfg` (never writes the ini; skips ScriptFix and suite data), `--only`, `--encoding`, `--csv`, `--min-severity` and the Vortex options (`--vortex-dir`, `--staging`, `--no-vortex`, `--vortex-downloads`, `--downloads`, `--no-archive-lookup`).

---

## 12. State, backups and undo

- **Plan then apply**: `vortex_tidy` and `mwdialog_luafix` write a plan first and apply it only when a fresh plan matches.
- **Backups**: plugin changes keep a `.bak` beside the original. Tidy and luafix keep originals under `backups\tidy\<run>\` and `backups\luafix\<run>\`. Journals are `generated\vortex_tidy_journal.jsonl` and `generated\mwdialog_luafix_journal.jsonl`.
- **Run lock**: `mwdialog_paths.py` takes `mwdialog.lock`. MWManager passes its lock token through `MWMANAGER_DELEGATED_LOCKS`.
- **Undo switches**: `--undo-all` runs `--restore-all`, `--redundant-undo`, `--reenable`, `--remove-generated` and `--restore-textures`, then `vortex_tidy --undo` once per journaled apply. Others: `--restore`, `--unmerge`, `--scriptfix-undo`, `--clean-up` / `--clean-up-undo` (prunes old `.bak` files, journaled), `--longpaths-undo`, `--update-saves-undo`, `--undo-lua-prune`.
- **Start-of-run clean-ups**: each run drops added masters that are gone, turns back on a plugin whose winner is gone, and rebuilds Cell Fixes when a rival mod is gone.
- **Logs and reports**: `mwdialog_fixes.log` records dated fixes and is trimmed at 20 MB into `backups\fixes.archive.txt`. `mwdialog_report.txt` holds the last scan report. `--full` trims progress lines, remembered-answer echoes and repeated detail blocks from the console only. `mwdialog_cell_conflicts.txt` holds the complete cell-conflict list and its resolutions by context or saved answers; each `--cell-conflicts` run overwrites it with no backup.

---

## 13. MWSE suite notes

The suite is in `lua tools\MWSE\mods\mwsuite\` (163 Lua files, 22 modules) with `*-metadata.toml` files and `MWSE\config\mwguard.json`. `--play` deploys it to Data Files. The player guide is [MWSUITE-README.md](MWSUITE-README.md).

- Large modules: `mwpluginpatches` (75 patch files, one per mod or feature), `mwconsole`, `mwcriminal`, `mwcompanions`.
- Small modules: `mwcollide`, `mwfloatfix`, `mwstranded`, `mwperformers`, `mwinfoloop`, `mwdialogtrace`, `mwsaveguard`, `mwsoundguard`, `mwscriptfix`, `mwteleportguard`, `mwexitguard`, `mwguard`, `mwhangwatch`, `mwmouseguard`, `mwwarnsuppression`, `mwmanagermenu`, `mwquicktoggle`, `mwcustomclasspersistence`.
- Patches hook other mods from outside. They do not edit the other mod's files.
- Settings are under **Mod Config -> MW Conflict Tools**, one tab per module. The suite's own mods log to `Data Files\MWSE\logs\` and are listed in `ownmods.json`.

### mwpluginpatches patch files

A patch for a mod runs only when that mod is detected. A suite fix runs in any load order. Each file is `lua tools\MWSE\mods\mwsuite\mwpluginpatches\patches\<name>.lua`.

| Patch | Works with | What it does |
| --- | --- | --- |
| `abotFishingRod` | Abot's Water Life | A fishing pole you get becomes Abot's fishing rod, the only item its fish react to (one rod at most). |
| `affreshShippingLog` | AFFresh | Any book named Warehouse Shipping Log counts for Raflod's fetch-a-book quest. |
| `aheadOfTheClassesEquip` | Ahead of the Classes | Starting gear. |
| `aiVoicesConsole` | Voices of Vvardenfell | Hides its routine console lines. |
| `alchemyChanceRefresh` | Visible Alchemy Success Chance | The shown success chance is refreshed when Alchemy, Intelligence or Luck changes while the Alchemy menu is open. |
| `alchemySearch` | UI Expansion | The ingredient search matches all four effects. |
| `animatedDialogueCamera` | Animated Dialogue | Blocked close-up camera in cramped rooms. |
| `animatedDialogueGuard` | Animated Dialogue | Drops particle controllers and lights that left the scene, so a torch put away mid-greeting does not crash the game. |
| `attendMeRays` | Attend Me | The command wheel shares one eye ray per frame. |
| `attendMeRecruitLabel` | Attend Me | The recruit label refreshes every third frame. |
| `autoStartup` | Morrowind Comes Alive, Ebonheart Underworks | Answers their startup questions. |
| `bardicInstruments` | Bardic Inspiration | Which items count as musical instruments. |
| `cleanTalesDazagh` | Clean Tales of Seyda Neen | den_dazagh is disabled out of sight once the russula quest is finished. |
| `coastGuardContraband` | Seyda Neen Coast Guard | Bulk contraband turn-in. |
| `commandHandOff` | Any (suite fix) | An actor a script took over while commanded is not sent back to where the command found it. |
| `companionLevelerInnate` | Companion Leveler | Innate abilities and powers in its ability list. |
| `contrabandIcon` | Buying Game | Items the merchant would report get a red mark while you barter. |
| `diseasesRestoredStats` | Diseases Restored | A diseased creature's bonus is applied once. |
| `emptyBarterHide` | Any (suite fix) | Hides Barter when the speaker has no barter gold and nothing to sell. |
| `enchantingRealismSpells` | Enchanting Realism | No paralysis from enchanters. |
| `essentialAttackerFilter` | Essential Indicators | The prophecy warning only for the player's own hits. |
| `etheralGhostsSolid` | Etheral Ghosts | A ghost turns solid at low health and when it dies. |
| `fakeGoldCoin` | Quests for Clans and Vampire Legends | Fake gold coin fix. |
| `friendsAndFrensLore` | Friends & Frens | Restores generic dialogue for converted vanilla NPCs. |
| `g7ContainersLinkCache` | MWSE Containers Extended | Finds each linked container once. |
| `gitdWindowLights` | Glow in the Dahrk | Interior window lights are kept to one per window. |
| `graphicHerbalismRespawn` | Graphic Herbalism | Multi-day herb respawn delay. |
| `hiddenRobeArmorParts` | Hidden Robe Armor | Hides every pauldron and bracer part under a robe. |
| `hudCompanionMirror` | HUD Companion Health Bar | Its blacklist and mwcompanions' never-followers list are kept the same. |
| `immersiveTravelAutosave` | Immersive Travel | The cannot-save-while-travelling message is hidden for autosaves only. |
| `immersiveTravelBubble` | Immersive Travel | Safe trips: actors near the mount or hostile to you get Fight 0 until the trip ends. |
| `immersiveTravelHours` | Immersive Travel | When the Travel service check refuses the speaker (any Service Refusal info), Take me to... gives the same refusal. |
| `immersiveTravelPassengers` | Immersive Travel | Corpses are not picked as passengers. |
| `intruderKeyholder` | Intruder | You are not a trespasser in a room while you carry a key to it. |
| `jiubCliffRacers` | Friends & Frens | Every cliff racer kind counts for Jiub's hunt. |
| `jiubDelay` | Friends & Frens | Jiub companion delayer. |
| `jiubJoinedJournal` | Friends & Frens | Jiub's quest advances once he has joined. |
| `keepThisSale` | Keep This | Marked items stay out of a barter offer. |
| `kegDripCadence` | Keg Drip | Refreshes every 3 seconds instead of every second. |
| `killMertaFix` | Guild of Vampire Hunters | The rumor stage of Kill Merta does not finish the quest. |
| `koCompanionBars` | Seph's Enemy Bars, HUD Companion Health Bar | A knocked-out companion's bar shows 1 health. |
| `lostHeirDelay` | The Lost Heir | Delayer: people and creatures wait until Mehra Milo vanishes. |
| `ltbdRebuiltCells` | Let There Be Darkness | Interiors Cell Fixes rebuilt keep their own lighting. |
| `mabrDist` | Mabrigash Distribution | Startup pop-up suppression. |
| `magicantMenuGuard` | Magican't | The fill-bar check pauses while a menu is open. |
| `mapFastTravel` | Mechanics Remastered, Improved Global Map Markers | Map fast travel only to visited places, and from map icons. |
| `mcaSitters` | Morrowind Comes Alive | Bar sitters keep their facing and seat; an NPC sitting on nothing is moved onto a free seat. |
| `mwcaInterop` | Animated Containers Rewritten | MWCA interop stub. |
| `npcBirthsignsContextGuard` | NPC Birthsigns | Script instance guard. |
| `pandsfixes` | Privileges & Services | Guard and topic fixes. |
| `partyAlchemyModuleBox` | Party Alchemy | Hides the Switched to module message. |
| `personalEffects` | Personal Effects | Its Census and Excise scripts run in Lua. |
| `plantLights` | Graphic Herbalism | A glowing plant group's light dims as you pick it. |
| `potionDrinkSound` | Any (suite fix) | Drinking a potion plays a gulp. |
| `qcvlSemperioHello` | Quests for Clans and Vampire Legends | Semperio says his Hello as soon as you are in range. |
| `questTidy` | Any quest plugin (suite fix) | Topics and journal entries of finished or unfinishable quests are tidied. |
| `quickLootScriptedCorpses` | More QuickLoot | No QuickLoot menu on an empty corpse whose script has an OnActivate block. |
| `readBooksTake` | Book Worm | Read books go straight to the inventory. |
| `robenHoodCompanions` | Robe-n-Hood | Leaves companions alone. |
| `robenHoodHelmets` | Robe-n-Hood | Keeps given helmets. |
| `ruinesRelicsJournal` | Ruins'n'Relics | The Old Journal is on Oris Palius instead of a pop-up. |
| `scriptedItemStacks` | Any (suite fix) | Scripted items with no variables stack in the inventory. |
| `shipyardsTombDoor` | Shipyards of Vvardenfell | Thelas tomb door. |
| `shrineMenus` | Any (suite fix) | Shrine blessing boxes get a Cancel button and spell tooltips. |
| `ssqnIcons` | Skyrim Style Quest Notifications | Missing icons. |
| `stAlchemyMossWebs` | ST Alchemy | Hanging moss and spider webs always become ingredients. |
| `storeEntranceChimesExit` | Store Entrance Chimes | Leaving a chimed shop rings the chime once. |
| `stuckCreatureGuard` | Any (suite fix) | A creature stuck in the ceiling or off the floor is moved to a clear spot. |
| `textFixes` | Any plugin (suite fix) | Typo fixes from the typo list. |
| `trainerLogUnlock` | Trainer Log | Auto-unlocks training topics. |
| `transferUnequipGuard` | Any (suite fix) | Item transfers do not hand freed item data to unequip handlers (Static Set Bonus crash). |
| `uiExpansionStatDamage` | UI Expansion | Tooltips list stat damage no active spell explains. |
| `uiExpansionTopics` | UI Expansion | Topic colors wait until the topic list exists. |
| `wtsMetadataLog` | Watch the Skies | Missing metadata is logged instead of stopping the mod. |
| `ysmirShield` | YARR | Ysmir combat shield only while fighting. |

---

## 14. Files, exit codes and environment

When the tools sit in `<game>\conflict-tools\`, records, caches, journals and reports live in `\generated\` inside that folder. If run from somewhere else, they live in the game folder.

| Path | Written by | Holds |
| --- | --- | --- |
| `plans\vortex_tidy_plan.txt`, `plans\mwdialog_luafix_plan.txt` | tidy, luafix | Reviewed plans |
| `generated\mwdialog_load_order.txt` | `--sort`, `--add-all-esp`, merges, turn-offs | Active plugins in load order |
| `generated\mwdialog_check.rules.txt` | you; `--sort`, `--cell-conflicts` | Order rules |
| `generated\mwdialog_loadorder_undo.txt` | `--sort` | Previous dates for `--restore-dates` |
| `generated\mwdialog_added_masters.json` | `--sort` | Masters added to patches |
| `generated\mwdialog_merged.txt`, `mwdialog_merge_rebuild.txt`, `mwdialog_merged_built.txt` | `--auto-merge`, `--redundant` | What each merge replaces; hashes |
| `generated\mwdialog_merge_plan.txt`, `.json` | `--merge-plan` | Suggested merges |
| `generated\mwdialog_disabled.txt` | `--fix`, `--cell-conflicts` | Plugins turned off (for `--reenable`) |
| `generated\mwdialog_redundant.txt`, `mwdialog_unneeded.txt` | `--redundant`, `--full` | Redundancy choices; unneeded-plugin report |
| `generated\mwdialog_conflict_answers.json`, `mwdialog_new_conflicts.txt` | `--cell-conflicts` | Saved answers; unanswered pairs |
| `generated\mwdialog_check.conflict.blacklist.txt`, `mwdialog_incompatible_losers.txt` | `--cell-conflicts` | Always-loses list; incompatible losers |
| `generated\mwdialog_auto-merge.blacklist.txt`, `companion_copies.txt` | created if missing; you edit | Never-merge list; copy/voice rules |
| `generated\mwdialog_cell_winners.txt`, `mwdialog_cell_fixes.txt`, `mwdialog_doubled_deleted.txt`, `mwdialog_door_owners.txt`, `mwdialog_copies_removed.txt`, `mwdialog_cell_conflicts.txt` | `--cell-conflicts`, `--fix` | Cell Fixes decisions and reports; full cell-conflict list and answers (fresh each run) |
| `generated\mwdialog_pathgrid_fixes.txt`, `mwdialog_pathgrid_cache.json` | `--fix` | Pathgrid repairs and cache |
| `generated\mwdialog_play_hashes.json` | `--play`, patch writers, `--rebaseline-hashes` | SHA-256 of core files and our patches |
| `generated\mwdialog_patch_inputs.json` | `--fix` | Plugins each patch was built with |
| `generated\mwdialog_generated_files.txt`, `generated\dummy\` | `--fix`, `--asset-check` | Stand-ins put in Data Files; core dummy sources |
| `generated\mwdialog_reduced_textures.txt`, `mwdialog_unused_assets.txt`, `mwdialog_longpaths.json`, `mwdialog_short_meshes.txt`, `mwdialog_ignored_normal_maps.txt` | `--fix`, `--asset-check` | Asset repair records |
| `generated\mwdialog_mip_exempt.txt` | you | Exemptions from mipmap checks |
| `generated\mwdialog_master_sizes.json`, `mwdialog_mastercheck_*.json` | master check | Original sizes and cached analysis |
| `generated\mwdialog_object_cache.json`, asset cache | scans | Caches keyed by content |
| `generated\mwdialog_scriptfix_report.txt` | `--scriptfix`, `--fix` | Scripts changed or left, and why |
| `generated\mwdialog_report.txt` | `mwdialog_check.bat` | Last scan report |
| `generated\mwdialog_fixes.log` | writing steps | Dated fix record |
| `generated\mwdialog_fix_answers.json`, `mwdialog_luafix.json` | fixes; you | Saved keep answers; luafix settings |
| `generated\mwdialog_luafix_known_bugs.txt`, `mwdialog_luafix_journal.jsonl`, `vortex_tidy_journal.jsonl` | luafix, tidy | KnownBugs report; undo journals |
| `generated\mwdialog_lua_manifest.json`, `vortex_paths.json` | `--play`; path lookup | Deployed Lua hashes; last Vortex folders |
| `generated\mwdialog_cleanup_journal.jsonl`, `mwdialog_ascii_journal.jsonl` | `--clean-up`; ASCII renames | Undo records |
| `Data Files\MWSE\config\mw*_data.json`, `mwpluginpatches_rebuilt.json` | `--cell-conflicts`, `--fix`, `--scriptfix` | Data for the in-game suite |
| `Data Files\MWSE\config\mwguard.json`, `mwsoundguard_data.json` | you; `--fix` | Runtime settings; sound durations |
| `Data Files\MWSE\logs\` | game and suite | Suite and mod logs |

### Exit codes

| Tool | Code | Meaning |
| --- | --- | --- |
| `mwdialog_check` | 0 | Done, no ERROR left |
| | 1 | ERRORs reported; or lock held; or a step had nothing to do |
| | 2 | Failed or refused (bad rules file, missing Vortex folders, `--full` stopped, and so on) |
| | 3 | `--play` refused: a master is missing, off, or loads after its plugin |
| | 4 | `--play` refused: hash check failed |
| | 5 | `--play` refused: mods added, removed or updated since patches were built |
| | 6 | `--play` refused: mod added or updated since `--sort` would load among or after our patches |
| `vortex_tidy`, `mwdialog_luafix` | 0 | Done |
| | 1 | Lock held; nothing to undo; an undo refused or left items; some actions not applied |
| | 2 | No plan, plan mismatch, Vortex folder not found, or (luafix) no syntax checker |
| `mwdialog_luafix --core-only` | 0-4 | Done; lock held; refused; partial; no such folder |
| `mwdialog_check.bat` | 9009 | Python 3 not found |

### Environment variables

| Name | Used for |
| --- | --- |
| `MWRECOMPILE` | Path to `MWRecompile.exe` |
| `APPDATA` | Where Vortex settings are read |
| `MWDIALOG_PAUSE` | Set by `.bat` from Explorer: wait for Enter at the end |
| `MWMANAGER_DELEGATED_LOCKS` | Lock token passed by MWManager to child tools |
| `MWDIALOG_CACHE_DIR`, `MWDIALOG_PLAY_HASHES_DIR`, `MWDIALOG_DUMMY_DIR`, `MWDIALOG_COMPANION_COPIES_DIR`, `MWDIALOG_OUR_AUTHORS` | Caller-chosen state folders and extra author names (MWManager) |
| `TES3CONV` | Path to tes3conv for `tes3diff.py`; `off` skips lookup |
| `MW_SRC` | Tests only: folder of scripts to test |

---

## 15. Keeping a game in progress

`--preserve-saves` means `basic`; `--preserve-saves=strict` adds more. The bare flag still treats a following path as Data Files.

A bare `--full` with `.ess` saves in `Saves` asks `[y/N]` first. `--yes` skips the question. With no console and no `--yes`, it refuses and changes nothing.

**`basic`**:
- No topic renames.
- ScriptFix is skipped (it adds script variables). `--scriptfix` alone exits 1.
- Cell Fixes is not rebuilt in the one case where the new build would stop deleting an object the current build deletes while all its plugins are still active.
- An old Performers patch is not set aside.
- Cell Fixes is still rebuilt otherwise, so new objects can be deleted (doubled objects, objects in the sky) or gain owners.

**`strict`** adds:
- Active plugins stay as they are. `--unmerge` and `--reenable` are refused (exit 2). `--auto-merge` keeps the merge. `--fix` doubled check and `--redundant` only report.
- No start-of-run re-enables or Cell Fixes rebuild from `release_lost_winners` / `release_lost_doubles`.
- Cell Fixes is not rebuilt at all; `mwdialog_patch_inputs.json` is not written.
- `--clean` leaves CELL records alone; `fix_cell_layouts` deletes no moved references.
- `fix_ref_groups` does not move references between persistent and temporary groups.
- `--full` skips unmerge, re-enable and the redundant step.

Report, ESM fixes, in-place `.esp` fixes, Multipatch, `--sort` and asset checks are not held back at either level.

---

## 16. Bringing saves up to date

`--update-saves [N|all]` repairs recent saves after the load order changes. It uses the load order file (or `Morrowind.ini` if there is none). It refuses while Morrowind runs, and refuses when a listed plugin is missing from Data Files. On an install the tools never managed, run it with `--dry-run` first.

Repairs:
- **Header**: the save's plugin list is written in the current order with current sizes. Gone plugins are removed. Renamed patches (MWSoundFix to MWScriptFix) are renamed. An order difference alone makes the game reload every plugin.
- **References**: reference keys are remapped to new plugin positions. Changes to removed plugins, to references Cell Fixes now deletes, and to objects no loaded plugin defines are dropped.
- **Scripts**: scripts no loaded plugin defines are removed. Saved locals of scripts that `--scriptfix` rewrote are padded with zeros.
- **Objects**: saved states of removed objects, and made objects whose mesh is gone, are dropped.

Not repaired yet (reported): references inside merged plugins, other scripts whose locals changed, renamed IDs and topics.

Safety: each original save goes into `backups\saves\update-saves-<date>.zip` and is checked before its save is replaced. A repaired save is read back and keeps its date. `--update-saves-undo` puts back the last run's saves, except any saved over since.
