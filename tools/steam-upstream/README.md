# Morrowind Conflict Tools

A maintenance and conflict-resolution suite for **The Elder Scrolls III: Morrowind**. It is written in Python with the standard library only. It handles plugin conflicts, dirty records, broken dialogue, cell conflicts, load order, assets, and MWSE Lua bugs.

The suite is made for large mod lists (hundreds of plugins, tens of thousands of assets). It has two main tools, one Lua checker, and an in-game MWSE suite:

- **`vortex_tidy.py`**: cleans mod folders in Vortex's staging area. It sorts files, repairs assets, and patches Lua before deployment.
- **`mwdialog_check.py`**: cleans and fixes plugins in `Data Files`. It resolves cell conflicts, builds patches, sorts the load order, and starts the game.
- **`mwdialog_luafix.py`**: parses MWSE Lua mods and fixes known bad code. Tidy runs it for you.
- **MWSE suite** (`lua tools\`): in-game modules with menus under **Options -> Mod Config -> MW Conflict Tools**.

New here? Read the [Quick Start guide](docs/QUICK_START.md) first. For module details, see [MORE_INFO.md](docs/MORE_INFO.md).

## Install (beta)

1. Install [Python](https://www.python.org/downloads/windows/) 3.9 or newer. Tick **Add python.exe to PATH**.
2. Download `conflict-tools-<version>.zip` from the GitHub Releases page. Do not use "Source code" or "Code > Download ZIP"; those hold developer files too.
3. Unzip it into your Morrowind folder, so `Morrowind\conflict-tools\` sits beside `Morrowind.exe`. The zip also puts its Release Notes file there.
4. Double-click `conflict-tools\mwdialog_check.bat`. This is a dry run (`--dry-run`): it writes a report and opens it in Notepad. Nothing in the game changes.
5. To play, double-click `conflict-tools\Play Morrowind.bat`, or copy it into the Morrowind folder.
6. To update, extract the new zip over the existing `conflict-tools\` folder. Do not delete the folder first. Its `backups\`, `plans\` and `generated\` folders hold your backups, plans, load order and records. Every undo needs them.

Vortex is optional. Without it, the tools scan `Data Files` only. Mod Organizer 2 is not supported, because its mods are not in `Data Files`.

## Contents

- [Core Tools Overview](#core-tools-overview)
- [Switch Reference](#switch-reference)
  - [vortex_tidy switches](#vortex_tidy-switches)
  - [mwdialog_check switches](#mwdialog_check-switches)
  - [mwdialog_luafix switches](#mwdialog_luafix-switches)
  - [Exit codes and environment variables](#exit-codes-and-environment-variables)
- [Plan-Then-Apply Workflow](#plan-then-apply-workflow)
- [Load Order and Starting the Game](#load-order-and-starting-the-game)
- [Key Features](#key-features)
- [MWSE Suite](#mwse-suite)
- [OpenMW Converter (experimental)](#openmw-converter-experimental)
- [Directory Layout](#directory-layout)
- [Requirements and Bundled Binaries](#requirements-and-bundled-binaries)
- [Developer Tools](#developer-tools)
- [License](#license)

---

## Core Tools Overview

### vortex_tidy.py

`vortex_tidy.py` works on each mod folder in Vortex's staging folder. It reads the folder from Vortex's settings, or from `--staging`.

**What it leaves alone**
- A mod that installs into the game folder instead of `Data Files` (an `.exe`, `.dll` or `.asi`, or a `Data Files` folder at its root, like MGE XE).
- A mod on the blacklist. `Morrowind Code Patch*`, `MCP beta*` and `NIFZER0EDIT*` are built in. A missing `vortex_tidy_blacklist.txt` is created with those patterns plus `*Breezify*`. An existing file is never changed. Add one folder-name pattern per line; wildcards work.
- Game folders (`Meshes`, `Textures`, `Icons`, `Sound`, `Music`, `BookArt`, `Splash`, `Fonts`, `Video`, `DistantLand`), support folders (`MWSE`, `MGE3`, `Shaders`, `Grass`, `MCPatch`), plugins (`.esp`, `.esm`, `.omwaddon`), `.bsa` files, `*-metadata.toml` files and `<plugin>.bugreport.txt`.
- `Extras\` and `bugreports\` are never moved or searched.

**File organization**
- Docs at the mod root (`.txt`, `.md`, `.pdf`, `.html`, `.doc`, `.odt`, `.rtf`, `.nfo` and similar) go to `Docs\`, renamed `<mod name> - <file>`. Docs already in `Docs\` that do not name the mod get the same prefix.
- Root images (`.jpg`, `.png`, `.gif`, `.bmp`, `.webp`) go to `Screenshots\`, renamed the same way.
- A root folder that holds only documents, or a readme named after the mod, joins `Docs\`. Other files in it go to `Extras\`. Other non-game files (FOMOD folders, `meta.ini`, `.bak` files) go to `Extras\<mod name>\`. The mod name leaves out Vortex's Nexus id, version and stamp.
- MGE XE grass plugins (statics, activators and cells only) go to `Grass\`. MGE XE reads them there; the game never loads them.
- OpenMW-only normal maps (`*_n`, `*_nm`, `*_normal`, `*_nrm`) whose diffuse texture exists go to `Off\<plugin>\normal maps\`.
- Each mod has one `Off\` layout: `Off\<plugin>\<reason>\<path>` (see [OFF-LAYOUT.md](docs/dev/OFF-LAYOUT.md)). Tidy moves older layouts into it and journals the moves. A file over MAX_PATH is never moved; it is listed in `Off\<plugin>\max_path_too_long.txt`.
- An `.omwaddon` with no `.esp` or `.esm` beside it is renamed to `.esp` when the mod has no OpenMW scripts. If it has scripts, `--apply` stops at it and offers to delete the mod (moved beside the staging folder, so `--undo` can bring it back).

**OpenMW content**
- In a mod that also has MWSE Lua, OpenMW files (`*.omwscripts`, `scripts`, `l10n`, `animations`, `playlists` and an old `OpenMW\` folder) go to `Off\<plugin>\OpenMW\`. The MWSE side is used.
- An OpenMW-only mod (OpenMW scripts, no MWSE Lua of its own) is converted only if the optional OpenMW converter is found. It is experimental and not shipped; see [OpenMW Converter](#openmw-converter-experimental).
- An OpenMW-only mod that is not converted moves whole to `Off\<plugin name>\OpenMW\`. That includes plugins, scripts, data folders, `Docs\` and `Screenshots\`. The mod folder keeps only `Off\` and Vortex's marker file, so it deploys nothing else. A blocked or failed conversion writes nothing, adds one WARNING line, and sets the mod aside the same way. A mod whose author opted out is also set aside; the WARNING says to contact the author. A converter that needs a newer Python than the one available counts as not found.
- Tidy never renames, moves or enables a converted mod's plugins.
- An older `Off\OpenMW\<mod name>\` package is moved to the new place on the next run.

**Bug report folders**
- Tidy makes `bugreports\` only when it writes a report. At the end of a run (`--apply`, a dry run or `--undo`), it removes a `bugreports\` folder that is empty and that it made or emptied in this run. A folder that was already empty, or is not empty, stays.

**Assets**
- Checks DDS textures for bad headers, missing mipmaps, unsupported formats and uncompressed RGBA. It adds missing mipmaps with bundled `texconv`.
- Unrepairable files (empty, wrong format for the name, truncated, crashing model, MP3 with no audio) go to `<mod>\Off\<plugin>\broken\<path>`. A small valid dummy of the same type takes their place: made in code for textures, icons and sounds, and copied from a core game file for other types. A model gets the Dwemer coin from `Morrowind.bsa`, so the gap is easy to spot. With `--no-coins`, or when the coin is not found, it gets an empty invisible model made in code. The plan names the kind. The coin fallback prints a one-time warning that core game files have been altered; it never blocks. Dummies are marked `<original>.tidy-dummy`, so later runs leave them alone. `--undo` restores the original.
- A crashing model that another copy exists for is only moved out, so the good copy wins.
- Textures and splash screens over 2048x2048 are reduced to 2048. `--no-reduce-textures` and `--no-reduce-splash` keep them full size. Splash screens are always made 24-bit RLE TGA.
- A file or folder with non-ASCII characters is renamed to an ASCII look-alike when that is safe: same length, and no model in the mod names the old path. A `.esp` or `.omwaddon` that names it is edited in place (backed up first). A master is never edited. Its override goes into `mwdialog_check - ESM fixes.esp`, recorded in `generated\mwdialog_ascii_journal.jsonl`, and is applied each time that patch is rebuilt. It checks that the renamed asset is still active and the master is still in the load order. `vortex_tidy --undo` marks the journal, so the next rebuild drops those overrides.

**Lua checks**
- Tidy runs `mwdialog_luafix.py` on the MWSE Lua files of each staged mod. It also checks the core files a KnownBugs rule names when a staged mod ships MWSE itself.
- Tidy works on staged files only. `--staging`, and every staging folder named in an `--undo` journal, is refused with exit code `2` and nothing written when it is `Data Files`, the game folder, or inside either. Paths are compared as real paths (links followed, case ignored). The converter handoff refuses the same targets. Only MWManager's initial tidy (init mode, the core install) may act on `Data Files`.
- Nothing in `Data Files` is read or written before deploy, except the base game's archives and masters and `MWSE\config\mwguard.json`. A write over a staged file replaces it, so a Vortex hard link is never written through. `Data Files` keeps the old file until Vortex deploys again.
- When `mwse-version.txt` changed since tidy last patched MWSE core files (an MWSE update by hand), the plan says so. `--apply` re-applies those patches the same way as `--after-mwse-update`.

**Console output**
- Tidy keeps progress lines short: one line per mod for moves and asset repairs, one line for the normal-map note, and one mod heading with one line per Lua file.
- Lua findings are grouped by degree and rule, for example `reported 1 [G5], 1 [G7]`. Other lines are `reported-serious`, `medium ...` (medium-confidence fixes) and `high ...` (patched by `--apply`). Findings marked `reported` are report-only.
- The `Lua findings by rule` block and the `N Lua file(s) to patch` count print above the `vortex_tidy summary` block. The summary ends with plain-English lines for checked mods, the Lua check and the result. Full details stay in the plan file.

**Safety**
- Uses the plan-then-apply model with `plans\vortex_tidy_plan.txt`. `--apply` reworks the plan and refuses, changing nothing, if any action differs.
- A Lua file changed since it was checked is not patched. A patched file is written only when LuaJIT or luac compiles it.
- Moves, Lua patches and asset repairs are journaled in `generated\vortex_tidy_journal.jsonl`.
- Before a mod's files are repaired, every file the repairs can change is copied to `backups\tidy\<run>\assets\<mod>\` and journaled with its SHA-256. This includes the file, same-named files beside it, the mod's plugins and its bug reports. A mod whose originals cannot be kept is not repaired.
- `--undo` reverts the whole last `--apply`. Asset originals go back to their own paths, written in place so hard links and plugin dates survive. Files the repair made are deleted (renamed copies, `Off\` copies, new bug reports). Then Lua patches are undone, then moves. Undo brings the file back as it was; it does not reverse the repair. Run it again to undo the apply before that. A missing or altered original, or a file changed since the apply, stops `--undo` before anything changes. `--force` overwrites changed files, but only with an original whose hash matches. `vortex_tidy` sections that `lua_apply` wrote into bug reports are not undone.
- Deploy in Vortex after `--apply` or `--undo`, so the game folder matches. Purging in Vortex before `--apply` is good practice, but not needed.

### mwdialog_check.py

`mwdialog_check.py` works on the active load order and `Data Files`. Run single steps or the full pipeline (`--full`).

**Cleaning and fixes (`--clean`, `--fix`)**
- Cleans dirty records, Evil GMSTs (such as `sTeleportDisabled`), duplicate object instances, empty CELL records with no references, no `LAND` or `PGRD` record and no dialogue, `not cell` condition, door or script that names the cell (like TESTool), and identical-to-master junk cells (such as an empty `ToddTest` cell).
- Fixes references to deleted records, misplaced exterior cell copies, and out-of-order `XSCL` subrecords.
- Masters (`.esm`) are never rewritten. Master fixes go into `mwdialog_check - ESM fixes.esp`. `--patch-esm` is an old alias of `--fix`.
- An empty CELL record in a third-party master (no references, no header settings besides `NAME`/`DATA`, no region data, no `LAND` or `PGRD` record for that cell in any loaded plugin, not defined by another plugin, and no dialogue cell filter, `not cell` condition, door or script names it) is deleted in `mwdialog_check - ESM fixes.esp` by `--fix`. The official masters (`Morrowind.esm`, `Tribunal.esm`, `Bloodmoon.esm`) are never cleaned.
- Removes masters that a plugin header lists but nothing in the plugin uses (no references, overrides or names it defines). `.esp` only; backups are made first. `--full` always does this.

**Dialogue repair (`--fix`)**
- Scans all `DIAL` topics and `INFO` responses in the active plugins.
- Repairs broken `PNAM` links, loops in one plugin's own links, and responses outside a topic, with no ID, or duplicated. Broken `NNAM` links are reported.
- Replaces missing dialogue sound files with silent stand-ins, or removes the broken speech pointers.

**Cells and land (`--cell-conflicts`, `--fix`)**
- Finds overlapping edits in exterior and interior cells and conflicting exterior cell names.
- Detects moved land and incompatible landscape overhauls (for example Anthology Solstheim vs. Tomb of the Snow Prince). It asks you which plugin tree to disable.
- For an ordinary conflict, choices `[7]` and `[8]` mean `<plugin> always loses`. The plugin is added at once to `generated\mwdialog_check.conflict.blacklist.txt` (created by the first such pick). Later `--cell-conflicts` runs skip it, and `--sort` loads it early. INCOMPATIBLE pairs do not offer these choices; one side must be off. The file is tool-managed; delete a line to undo it.
- When you turn off one side of an INCOMPATIBLE pair, the loss is saved in `generated\mwdialog_incompatible_losers.txt` (loser, winner, date). While the winner is active, the loser stays off in its other incompatibilities without asking. When the winner is gone, the record lapses. Delete a line to undo it.
- Footing rescue (`mwdialog_footing.py`): when a mod moves coast land or removes a dock, NPCs may stand over water. The tool finds them with 3D raycasts against NIF collision meshes (`RootCollisionNode`) and LAND heights. It moves them to the nearest dry, level footing, or to matching moved land. This runs in `--fix` (`fix_cell_winners`).

**Patch generation**
- **AutoMerge (`--auto-merge`)**: merges active `.esp` plugins that have no cell, land or pathgrid edits, when merging does not change what wins against another plugin. The output is `mwdialog_check AutoMerge.esp` (or `--merge-name`). The inputs are turned off.
- **Multipatch (`--multipatch`)**: builds `mwdialog_check Multipatch.esp` like tes3cmd multipatch: merged leveled lists, fog fix (fog density 0 becomes 0.01), kept exterior cell names, and known summoned creatures flagged persistent in their `CREA` record (the tes3cmd/TES3Merge list) when the last plugin's record lacks the persistent flag. It also merges objects that several mods change, field by field, unless `--no-merge-objects` is passed.
  - For a merged NPC, the race and female flag come from the last plugin that changed them. Head and hair come from the last plugin whose parts fit that race and sex. A second wearable item for one slot that only the merge produced is dropped.
  - Beast-race NPCs (the winning race's beast flag) with no model or a humanoid skeleton (`base_anim.nif`, `base_anim_female.nif`) get the beast skeleton `base_animkna.nif`, unless `--no-beast-skeleton`. So do those whose pose model lacks the beast bones (toes, tail); they get a copy of the pose with the bones added.
  - Dangling references to records that do not exist (enchantment, script, inventory or leveled-list entry, spell, faction, head or hair, sound, AI package target, and a placed reference's owner, key, trap or soul) are removed with override records that keep the record. The mods are not changed. `--fix` lists them. A placed reference in a master whose object does not exist is deleted in a CELL override. Both steps end with `N dangling reference(s) removed in M record(s); K report-only`.
  - A catch-all response that hides another plugin's line gets its turn. The catch-all is deleted in the Multipatch and added again under a new id below the lines it hid. This happens only when it changes nothing else and the catch-all is stricter than the hidden lines. Two lines with the same filters are reported, never swapped. No mod is edited.
- **Doubled performers**: no plugin is built. The in-game `mwperformers` module lets one performer per inn perform and removes no one. It works only in the interiors listed in `mwperformers_data.json`, which is written with the other suite data. An old `mwdialog_check Performers Patch.esp` is set aside as a backup and removed from the load order by `--fix`.
- **ScriptFix**: recompiles scripts with `MWRecompile` into `mwdialog_check - MWScriptFix.esp`. It rewrites `GetSoundPlaying` polling loops to use state variables, makes AddItem/RemoveItem lines that name the script's own object implicit, and turns an opening `elseif` into `if` (`elseif_open`). An `elseif` after an `endif` that closed an earlier conditional is only reported. Fixed, reported and left cases go to `MWSE\config\mwconditionals_data.json` for the mwsuite Conditionals page. `--fix` rebuilds this patch unless `--no-scriptfix` is passed. `--scriptfix` runs it alone.

**Load-order sorter (`--sort`)**
- Built-in mlox-compatible sorter. It runs in `mwdialog_check.py`; `mwdialog_loadorder.py` parses and stores rules.
- Reads `generated\mwdialog_check.rules.txt` (`[Order]`, `[NearStart]`, `[NearEnd]`, `[Exact]`; `--sort` maintains a `[Context]` section itself). Then it reads mlox's `mlox\mlox_user.txt` and `mlox\mlox_base.txt` in the game folder. A rule that contradicts an earlier one is skipped.
- Adds patch-after-mod rules and dialogue cell-filter rules (`mwdialog_cellorder.py`), unless `--no-content-order` is passed.
- Writes the order to `generated\mwdialog_load_order.txt`. Plugin dates are set one day apart from 2000-01-01.
- A run that changes the list writes it into `Morrowind.ini`'s `[Game Files]` when it ends normally. `--play` writes it again before the game starts. This avoids a cut at Windows' 32,767-character limit in Vortex's own rewrite. See [Load Order and Starting the Game](#load-order-and-starting-the-game).
- After a sort, `--fix --multipatch` runs only when two swapped plugins change the same record in different ways. Swaps of unrelated plugins, or of identical copies, keep the patches. `--no-follow-up` skips the rebuild. In `--full`, sorts carry `--no-follow-up`: when swapped plugins change the same record, the sort names them and print `--fix and --multipatch are deferred to the end of --full.`

**Assets (`--asset-check`)**
- Checks model, texture and sound references in active plugins against loose files and loaded BSA archives (`mwdialog_bsa.py`).
- Makes stand-in files for missing meshes or textures, so the game does not crash.

---

## Switch Reference

### vortex_tidy switches

| Switch | Argument | What it does |
| :--- | :--- | :--- |
| `--version` | *(flag)* | Print the version and exit. |
| *(default)* | *(none)* | Write a preview plan to `plans\vortex_tidy_plan.txt`. Changes nothing. |
| `--staging` | `<PATH>` | The Vortex staging folder. Overrides automatic detection. |
| `--only` | `<PATTERN ...>` | Tidy only these mod folder names. Wildcards work. |
| `--skip` | `<PATTERN ...>` | Skip these mod folder names this run. To always skip one, add it to `vortex_tidy_blacklist.txt`. |
| `--apply` | *(flag)* | Do the reviewed plan in `plans\vortex_tidy_plan.txt`. Refuses if it changed or is out of date. |
| `--yes` | *(flag)* | With `--apply`: do not ask first. |
| `--undo` | *(flag)* | Undo the last `--apply` from the journal: assets, then Lua patches, then moves. Run again for the apply before that. Stops, changing nothing, if an original is missing or changed. Also reverses an OpenMW conversion. |
| `--force` | *(flag)* | With `--undo`: overwrite files changed since the apply, but only when the original hash matches. |
| `--no-assets` | *(flag)* | Skip the asset check. |
| `--no-lua` | *(flag)* | Skip the Lua check (`mwdialog_luafix`). |
| `--lua-only` | *(flag)* | Only the Lua check. No moves, no asset check. |
| `--lua-level` | `high` / `medium` | Which Lua findings `--apply` patches. Default `high`. |
| `--luajit` | `<PATH>` | The LuaJIT or luac program used to compile-check Lua. |
| `--lua-log` | `flagged` / `all` / `off` | Which mods get the log shim. Default `flagged`. |
| `--no-reduce-textures` | *(flag)* | Keep textures larger than 2048x2048 at full size. |
| `--no-reduce-splash` | *(flag)* | Keep splash screens wider than 2048 at full size. They still become 24-bit RLE TGA. |
| `--no-coins` | *(flag)* | Use an empty invisible model for broken or missing models instead of the Dwemer coin. Use the same setting for the plan and `--apply`. The plan names the kind. Existing dummies stay. |
| `--convert-omwscripts` | `normal` / `hardcode` | Convert OpenMW-only mods when the optional converter is found. `normal` is the default and the bare flag. `hardcode` turns hard-coded values into MCM settings. Not found: one NOTE, and the mod is set aside in `Off\<plugin name>\OpenMW\`. |
| `--no-convert-omwscripts` | *(flag)* | Do not convert. OpenMW-only mods move whole to `Off\<plugin name>\OpenMW\`. |
| `--pack-report` | *(flag)* | Pack logs and `generated\` into a zip for a bug report. Scrubs paths, user name, PC name and account id. Read-only on the game. Stands alone: not with `--apply`, `--undo` or `--lua-only`. |
| `--after-mwse-update` | `<EXIT_CODE>` | For a caller that just ran `MWSE-Update.exe` (such as MWManager). On a successful update (exit 0 and `mwse-version.txt` changed from `--mwse-version-before`), re-apply only the MWSE core Known Bugs patches with `mwdialog_luafix.py --core-only`. Needs `Morrowind.exe` closed. A failed update or no update skips and exits 0. |
| `--mwse-version-before` | `<TEXT>` | With `--after-mwse-update`: the old `mwse-version.txt` text. Empty for a fresh install. |

Notes:

- **`--pack-report`**: copies `MWSE.log`, `Data Files\MWSE\logs\` and `conflict-tools\generated\` into `conflict-tools\reports\conflict-tools-report-YYYYMMDD-HHMMSS.zip`, with `scrub-summary.txt`. In the copies, your folders become `<MORROWIND>`, `<STAGING>`, `<DOWNLOADS>` and `<USERPROFILE>`; your user name becomes `<USERNAME>`, the PC name `<COMPUTERNAME>`, and an account id (`S-1-5-21-…`) `<SID>`. Binary files are left out and listed. No 7-Zip: an error and a non-zero exit. Prints one line with the zip path.
- **`--after-mwse-update`**: in Python, call `vortex_tidy.tidy_after_mwse_update(returncode, version_before)`. It does not run staged tidy work. It never kills the game; if `Morrowind.exe` runs, it refuses with a non-zero exit and writes nothing.
- **`--undo`**: this is also the last step of mwdialog_check's full undo. It runs once for each tidy run the journal still holds.

---

### mwdialog_check switches

#### Pipeline and main steps

`--fix` and `--full` apply proven repairs through the usual plan, without asking. A repair that changes authored dialogue, scripts, assets, inventories, ownership or object identity prints one `Fix - <plugin>:` line with the reason. A change answered **keep** in an earlier version (in the game-specific `mwdialog_fix_answers.json`) stays unchanged.

| Switch | Argument | What it does |
| :--- | :--- | :--- |
| `--version` | *(flag)* | Print the version and exit. |
| *(default)* | `[DATA_DIR]` | Check active plugins without changes and write conflict reports. |
| `--full` | *(flag)* | Run the full pipeline from scratch. See the steps below. |
| `--all` | *(flag)* | `--clean`, then `--fix`, then `--multipatch`. |
| `--fix` | *(flag)* | Show a fix plan, then apply it after you confirm. `.esp` files are fixed in place after a backup. Masters (`.esm`) are fixed through `mwdialog_check - ESM fixes.esp`. Also rebuilds Cell Fixes (`mwdialog_check Cell Fixes.esp`), ScriptFix unless `--no-scriptfix`, the MWSE suite data, and `MWSE\config\mwsoundguard_data.json`. |
| `--remove-unused-masters` | *(flag)* | Remove masters that an `.esp` header lists but nothing in the plugin uses, and renumber its cell references. In place, with a backup first. `--full` always does this. |
| `--defer-pathgrids` | *(flag)* | With `--fix` or `--all`: skip rebuilding pathgrids and leave the last `mwdialog_pathgrid_fixes.txt` alone. A later `--full` rebuilds them. |
| `--dry-run` | *(flag)* | Preview the plan and review candidates. No fixes, prompts, reports, cache writes or saved decisions. Refused (exit 2, nothing changed) with `--restore`, `--restore-dates`, `--restore-unused`, `--clean-up-undo`, `--longpaths-undo`, `--merge-plan` and `--update-saves-undo`. `--play` alone is skipped. |
| `--yes` | *(flag)* | Confirm the automatic repair plan and approved content changes. A console still asks about new content candidates. |
| `--discard-fix-answers` | *(flag)* | Clear `mwdialog_fix_answers.json`, so earlier **keep** answers are applied too. |
| `--sync-master-sizes` | *(flag)* | With `--fix`: update eligible third-party ESP master size fields, with backups. `--full` always does this. Otherwise stale sizes are only reported. |
| `--play` | *(flag)* | Start `Morrowind.exe` directly, skipping the launcher. Runs after other steps (for example `--sort --play`), not after a failed step, and not with `--dry-run`. See [Load Order and Starting the Game](#load-order-and-starting-the-game). |
| `--play-anyway` | *(flag)* | With `--play`: start even if a master is missing or loads late, a mod changed since the last sort, or patches are out of date. A bad idea; run `--sort` or `--fix` instead. |
| `--play-force` | *(flag)* | With `--play`: start even if the hash check fails. The warning still prints. |
| `--capture-logs` | *(flag)* | With `--play`: archive the game's logs when Morrowind closes. Ignored, with a warning, without `--play`. `--full --play --capture-logs` passes it to the game start at the end. |
| `--rebaseline-hashes` | *(flag)* | Accept the core files and our patches as they are now as the `--play` baseline, then stop (or start the game with `--play`). `--dry-run` only shows what would change. |
| `--exe` | `<NAME>` | With `--play`: the game executable. Default `Morrowind.exe`. |
| `--steam-appid` | `<ID>` | With `--play`: the Steam app id. Default 22320. |

**`--full` steps.** It aborts (exit 2) if a plugin's master is missing from `Data Files`. It replays saved conflict answers unless `--fresh-answers`. Then it:
1. Undoes the auto-merge, if one exists.
2. Turns back on what earlier runs turned off. It drops their conflict rules, rebuilt-interior choices and asset stand-ins, and removes plugins from the load order that are no longer in `Data Files`.
3. Adds every plugin if `--add-all-esp` is given.
4. Turns off redundant plugins (asks in a console; `--no-redundant` skips this).
5. Runs a cell-conflicts report (asks only about hard incompatibilities).
6. Sorts the load order.
7. Sets the old Multipatch aside.
8. Removes unused masters from plugin headers.
9. Runs clean and fix with the asset check, without Multipatch. Footing and ScriptFix run in `--fix`.
10. Sorts again. Stops and opens `mwdialog_report.txt` if any ERROR remains.
11. Runs AutoMerge, sorts, `--all`, sorts again. Stops again on ERROR.
12. Offers interactive `--cell-conflicts`.

`--yes` confirms the repair plan; new content decisions still come up in the console. `--add-all-esp` adds every plugin first. `--play` starts the game at the end. With `--preserve-saves=strict`, there is no reset, unmerge or redundant step, and each step holds back what `strict` holds back (the auto-merge stays as it is). `--preserve-saves` / `basic` passes to every step. It prints a step summary and exits 2 when a step fails or an ERROR stops it. A bare `--full` (not `--dry-run`, no `--preserve-saves`) that finds `.ess` saves in the game's `Saves` folder asks `[y/N]` first. `--yes` skips the question. With no console and no `--yes`, it refuses and changes nothing. `--full` keeps its console output short: progress lines, remembered-answer echoes and repeated detail blocks are omitted. Full scan details stay in `mwdialog_report.txt`. The complete cell-conflict list and its resolutions by context or saved answers are written fresh to `generated\mwdialog_cell_conflicts.txt` on each `--cell-conflicts` run, with no backup.

#### Plugin selection and config

| Switch | Argument | What it does |
| :--- | :--- | :--- |
| `--plugins` | `<PLUGINS ...>` | Use this load order (file names in Data Files). |
| `--only` | `<PLUGINS ...>` | Report and fix only issues from these plugins. Not an alias of `--plugins`. |
| `--ini` | `<PATH>` | Path to `Morrowind.ini`. Default: the one in the game folder. Its `[Archives]` are read. |
| `--openmw-cfg` | `<PATH>` | Read `content=` and `data=` from `openmw.cfg`. With it or `--plugins`, `Morrowind.ini` is never written. With it, `--fix` also skips ScriptFix, the MWSE suite data and the sound cache. |
| `--vortex-dir`, `--staging` | `<PATH>` | Vortex's staging folder, searched for files that were never deployed. Default: Vortex's setting. |
| `--no-vortex` | *(flag)* | Turn off Vortex staging integration. Automatic when Vortex is not installed. |
| `--vortex-downloads`, `--downloads` | `<PATH>` | Vortex download folder. Used to read a plugin's original header from its archive after `--fix` rewrote it. |
| `--no-archive-lookup` | *(flag)* | Do not open download archives for the master check. |
| `--encoding` | `<NAME>` | Text encoding of plugin strings. Default `cp1252`; also `cp1251` (Russian) and `cp1250` (Polish). |
| `--csv` | `<PATH>` | Also write the report as a CSV file. |
| `--no-interactive` | *(flag)* | With `--cell-conflicts` and `--redundant`: report only, do not ask. Also used when output goes to a file. |

#### Cleaning and repairs

| Switch | Argument | What it does |
| :--- | :--- | :--- |
| `--clean` | *(flag)* | Clean `.esp` plugins like `tes3cmd clean`: duplicate object instances, redundant `AMBI`/`WHGT`, records copied from masters, Evil GMSTs and junk cells. `.esm` files are not rewritten. |
| `--patch-esm` | *(flag)* | Old alias of `--fix`. |
| `--no-placeholders` | *(flag)* | With `--fix`: do not add stand-in gold coins for objects scripts name but no mod defines. |
| `--cross-cell` | `clamp` or `move` | With `--fix`: fix references a later plugin put outside their outdoor cell. `clamp` pulls them back inside, up to 1024 units over, keeping height and rotation. `move` files them in the cell where they stand. Always listed. |
| `--cross-cell-unmove` | *(flag)* | With `--fix`: in Cell Fixes, cancel another plugin's move of a scripted or dialogue-named object into another outdoor cell. Always listed. For "Unable to find referenced object" warnings; the cause is unproven, so check in the game. |
| `--cross-cell-moves` | *(flag)* | With `--fix`: keep such a move where the mod put it. Cell Fixes deletes the moved reference and places an equal one in that cell, with no move record. Unproven: check in the game. Included in `--all` and `--full`. Not with `--cross-cell-unmove`. |
| `--restore-dates` | *(flag)* | Undo the last `--sort`: put the old dates back. |
| `--header` | `<FILE ...>` | Show a plugin's Author and Description, or set them with `--set-author` / `--set-description`. |
| `--set-author` | `<TEXT>` | With `--header`: new Author. `+text` appends. |
| `--set-description` | `<TEXT>` | With `--header`: new Description. `+text` appends; `\n` starts a new line. |

#### Dialogue checks

| Switch | Argument | What it does |
| :--- | :--- | :--- |
| `--no-sounds` | *(flag)* | Do not check that voice and sound files exist. |
| `--min-severity` | `ERROR` / `WARN` / `INFO` | Lowest severity to report. Default `WARN`. Use `INFO` for harmless notes. |

#### Cell conflicts and footing

| Switch | Argument | What it does |
| :--- | :--- | :--- |
| `--cell-conflicts` | *(flag)* | Find exterior and interior cell conflicts and moved land, and ask for choices. Also writes the MWSE suite data: `mwfloatfix_data.json`, `mwcollide_data.json`, `mwstranded_data.json` and `mwperformers_data.json`. |
| `--only-incompatible` | *(flag)* | Only hard incompatibilities, such as moved land. |
| `--only-new` | *(flag)* | Replay saved answers from `mwdialog_conflict_answers.json`, and ask only about pairs with no answer yet. |
| `--fresh-answers` | *(flag)* | With `--full`: do not replay saved answers. Incompatible pairs are still asked about. |
| `--use-answers` | *(flag)* | With `--cell-conflicts`: take every saved answer (a pair with none is asked), then run what it needs: `--sort`, and `--fix --multipatch` if a plugin was turned off or a winner chosen. With `--full`: keep `mwdialog_cell_winners.txt` and replay the answers. |
| `--conflict-min` | `<N>` | A plugin must add at least N new objects to a cell to count. Default 5. |
| `--conflict-top` | `<N>` | Show the N most serious pairs in the summary. Default 40. Questions still cover every pair. |
| `--conflict-all` | *(flag)* | Show every pair in the summary. |
| `--conflict-all-places` | *(flag)* | Also list pairs that only put a few objects near each other. Those are left to `mwcollide` and not asked about. |
| `--collide-radius` | `<UNITS>` | For `mwcollide`: how close the same model under another id must be to count as doubled. Default 8; 0 means only the same object, within 64. Unrelated objects are never hidden. A loose item that clips into one can be moved aside instead. |
| `--no-doubled` | *(flag)* | With `--fix`: do not look for (or turn off) plugins that place the same objects twice. Turned-off plugins are recorded in `mwdialog_disabled.txt`. |

#### Load order

| Switch | Argument | What it does |
| :--- | :--- | :--- |
| `--sort` | *(flag)* | Sort active plugins: masters before their dependents, then rules. Dates are set one day apart. The order is `generated\mwdialog_load_order.txt`. |
| `--no-mlox-rules` | *(flag)* | With `--sort`: use only `mwdialog_check.rules.txt`. |
| `--update-rules` | *(flag)* | Comment out or split the steps of mlox's `mlox_user.txt` and `mlox_base.txt` that `--sort` already skips. It skips a step when a master, your rules, a context rule or an earlier mlox rule says otherwise, or when it would put an `.esp` before an `.esm`. Only the contradicted step of an `[Order]` rule changes; the rest stays. Your own rules file is only reported, never edited. `--dry-run` shows the plan and reasons. Never downloads anything. |
| `--no-content-order` | *(flag)* | With `--sort`: do not add automatic patch-after-mod rules or dialogue cell-filter rules (`mwdialog_cellorder.py`), and add no masters either. |
| `--no-add-masters` | *(flag)* | With `--sort`: do not add a mod as a master to the patch that changes its records. Keep only the `[Context]` order rule. |
| `--add-all-esp` | *(flag)* | Turn on every `.esm`/`.esp` in Data Files in `generated\mwdialog_load_order.txt` (masters first, then by date). Leaves out MGE XE grass plugins (`grass_plugins` in `mgeXE.toml`), plugins replaced by an auto-merge, and plugins turned off by `--fix` or `--redundant`. The old list is backed up. `--dry-run` previews. |

#### Merging and patches

| Switch | Argument | What it does |
| :--- | :--- | :--- |
| `--auto-merge` | *(flag)* | Build `mwdialog_check AutoMerge.esp` (or `--merge-name`) from eligible plugins with no cell, land or pathgrid edits, and turn off the inputs. Plugins in `mwdialog_auto-merge.blacklist.txt` are never merged. If the file is missing it is created with `XE Sky Variations.esp`; an existing file is never changed. Use `--dry-run` first. Kept with `--preserve-saves=strict`. |
| `--merge` | `<OUT.esp> <INPUT ...>` | Merge inputs (files or folders) into the named output. The output is written beside the inputs' originals (their Vortex mod folder for deployed files) unless the name includes a path. Inputs whose masters are not active, or whose dialogue names things no installed mod defines, are left out. Later inputs win. |
| `--merge-name` | `<NAME.esp>` | With `--auto-merge`: the merged plugin's name. |
| `--merge-plan` | *(flag)* | Recommend merges `--auto-merge` does not make (plugins with cells, land or pathgrids). Read-only: writes `mwdialog_merge_plan.txt` and `.json`. Apply a group with `--merge`. |
| `--plan-size` | `<N>` | With `--merge-plan`: at most N plugins per merge. Small patches are not capped. Default 8. |
| `--unmerge` | `[NAME.esp ...]` | Undo an `--auto-merge`: turn the inputs back on and remove the merged plugin. No name: all recorded merges. Refused (exit 2) with `--preserve-saves=strict`. |
| `--merge-all` | *(flag)* | With `--merge`: include every input anyway. |
| `--merge-with` | `<PLUGINS ...>` | With `--merge`: plugins not merged that count as installed when checking inputs. |
| `--no-follow-up`, `--no-follow-fix` | *(flag)* | Do not run the usual follow-ups: `--fix --multipatch` after `--auto-merge`, or after a `--sort` that changes which record version wins. |
| `--multipatch` | *(flag)* | Build `mwdialog_check Multipatch.esp`: merged leveled lists, fog fix, cell names, and merged objects unless `--no-merge-objects`. |
| `--no-merge-objects` | *(flag)* | With `--multipatch`: do not merge objects several mods change. |
| `--no-voice-carry` | *(flag)* | Do not carry a voice add-on's lines in `--multipatch`. By default, when a voice add-on (such as `MCA_voiceovers.ESP`) starts a voice script from a response result (`set <global> to <n>` and `StartScript <script>`), the Multipatch puts those lines back in front of the result of a later plugin's re-save of that response, and of a copied companion's response with the voiced text (same text or one clear best match). Speaker, text, conditions and the rest stay as the winner has them. `companion_copies.txt`: `no-voice = <npc id or plugin>`. |
| `--no-copy-dedupe` | *(flag)* | Do not delete, in Cell Fixes, a companion placed in the same cell as a later mod's copy of it. A copy is an NPC with the same name, race and sex under a new id, made by an unrelated plugin, that took over at least one of the original's responses. Deleted originals are listed in `mwdialog_copies_removed.txt`. `keep = <npc id>` in `companion_copies.txt` leaves one. |
| `--no-beast-skeleton` | *(flag)* | With `--multipatch`: do not give beast-race NPCs the beast skeleton, and do not graft beast bones into a pose model copy that lacks them. |

#### Sound repair and ScriptFix

| Switch | Argument | What it does |
| :--- | :--- | :--- |
| `--scriptfix` | *(flag)* | Rewrite and recompile scripts into `mwdialog_check - MWScriptFix.esp`. Fixes `GetSoundPlaying` polling loops, AddItem/RemoveItem lines naming the script's own object, and conditional chains that open with `elseif`. Only scripts whose unchanged source compiles to their shipped bytecode are changed. The rest are listed in `generated\mwdialog_scriptfix_report.txt`. Fixed, reported and left cases go to `MWSE\config\mwconditionals_data.json`. Already runs in `--fix` unless `--no-scriptfix`. `--dry-run` defers compilation, reports and install. Not built with `--preserve-saves` (exit 1 alone; skipped inside `--fix`). |
| `--scriptfix-report` | *(flag)* | Check and compile in temporary storage, then write the report. No patch. |
| `--scriptfix-undo` | *(flag)* | Remove the ScriptFix patch (backed up first) and its helper data. |
| `--scriptfix-loop-mode` | `flag` / `restart` | `flag` (default): a loop starts once, re-armed on load and by the `mwscriptfix` MWSE helper when its object returns. `restart`: also restart on every cell change (for installs without MWSE). |
| `--no-scriptfix` | *(flag)* | Skip audio script recompilation during `--fix`. |
| `--soundfix`, `--soundfix-report`, `--soundfix-undo`, `--soundfix-loop-mode`, `--no-soundfix` | | Old names of the five switches above. Still accepted. |
| `--repair-sounds` | *(flag)* | Re-save sound files the active plugins play that can hang or crash the game (24/32-bit or odd-codec WAVs, MP3s with damaged or huge tags), under the same names. Needs ffmpeg. Originals go to `<mod folder>\Off\<plugin>\<path>`. No plugin changes. Missing files are left to `--fix` / `--asset-check`. |
| `--mwrecompile` | `<PATH>` | `MWRecompile.exe` for `--scriptfix`. Default: `MWRECOMPILE` env var, then `tools\MWRecompile\`, then PATH. |

#### Assets

| Switch | Argument | What it does |
| :--- | :--- | :--- |
| `--asset-check` | *(flag)* | Also check files that records, scripts and `Morrowind.ini` name: models and textures, icons, sounds, music, videos and fonts. Searches Vortex mod folders and `.Orphaned` for missing ones. With `--fix`, put them back or use stand-ins (adds a few minutes). |
| `--no-reduce-textures` | *(flag)* | Keep textures over 2048 full size during asset repairs. |
| `--no-reduce-splash` | *(flag)* | Keep splash screens over 2048 full size during asset repairs. |
| `--restore-textures` | *(flag)* | Put back the full-size textures that `--asset-check --fix` reduced to 2048 (listed in `mwdialog_reduced_textures.txt`). |
| `--restore-unused` | *(flag)* | Put back unused textures and sounds that `--asset-check --fix` moved to `Off\unused\`. |
| `--remove-generated` | *(flag)* | Delete the stand-in files `--fix` put in Data Files (listed in `mwdialog_generated_files.txt`). A file whose size changed since is left alone. |
| `--longpaths-undo` | *(flag)* | Put back every file that `--fix` or `vortex_tidy` moved to a short path, and the paths in plugins and models. Moves a `vortex_tidy --undo` already put back are no longer listed. |

#### Redundancy, masters, saves and safety

| Switch | Argument | What it does |
| :--- | :--- | :--- |
| `--redundant` | *(flag)* | Find plugins another plugin does the same job as, plugins later ones replace, and plugins that add only records nothing uses. Describe why and ask which to keep. Saved in `mwdialog_redundant.txt`. Report only outside a console or with `--no-interactive`. Plugins that add only unused records are turned off in every mode without asking (undo with `--redundant-undo`; a saved keep choice wins). They are listed in `mwdialog_unneeded.txt`, and the step ends with `N mods disabled as unneeded`. Report only with `--preserve-saves=strict`. |
| `--redundant-auto` | *(flag)* | `--redundant` that turns off high-confidence plugins without asking: plugins that change nothing and that nothing needs, and plugins later ones replace with no effect left. Older builds that still win records, or still change a field the later plugin leaves alone, are asked about or only reported when nobody can answer. Two versions of one mod are still only asked about. |
| `--no-redundant` | *(flag)* | Skip redundancy analysis, including during `--full`. |
| `--redundant-undo` | `[PLUGINS ...]` | Turn back on plugins `--redundant` turned off and forget its answers about them. No name: all of them, plus every keep-both choice. This is not a keep; the next `--redundant` decides again. |
| `--reenable` | `[PLUGINS ...]` | Turn back on plugins that `--fix` turned off as doubled (no name: all of them; see `mwdialog_disabled.txt`), after checking their masters. Refused (exit 2) with `--preserve-saves=strict`. |
| `--disable-mismatched` | *(flag)* | Turn off compatibility patches built for a different master than the one installed. |
| `--mismatch-threshold` | `<FLOAT>` | Confidence from which a master counts as a different mod. Default 0.75. |
| `--no-master-guard` | *(flag)* | Skip the master mismatch check. |
| `--bug-reports` | *(flag)* | Write `<plugin>.bugreport.txt` for plugins with problems of their own. Also done by `--fix` and `--asset-check`. |
| `--no-bug-reports` | *(flag)* | Do not write `<plugin>.bugreport.txt` files. |
| `--update-saves` | `[N\|all]` | Bring the newest saves up to date after the load order changed. See the notes below. |
| `--update-saves-undo` | *(flag)* | Put back saves the last `--update-saves` changed, except those saved over since. Each call undoes one run. Plugins merged into the AutoMerge lose their saved changes. |
| `--preserve-saves` | `[basic\|strict]` | Keep a game in progress working. The bare flag means `basic` (a following `Data Files` path is still the folder). `--preserve-saves=strict` or `--preserve-saves strict` does more. See the notes below. |
| `--restore` | `<PLUGINS ...>` | Put each plugin's newest backup back, keeping the file date, and exit. |
| `--restore-all` | *(flag)* | Revert all plugins to their oldest original backups. Replaced files are backed up first. `--dry-run` only lists them. |
| `--undo-all` | *(flag)* | Undo everything in one go: `--restore-all`, `--redundant-undo`, `--reenable`, `--remove-generated`, `--restore-textures`, then `vortex_tidy --undo` once for each tidy run its journal holds. Passes `--yes`, `--dry-run` and `--ini` to tidy. Every step runs; one with nothing to do is fine. Exit 2 if a step failed. |
| `--clean-up` | *(flag)* | Prune plugin `.bak` backups in Data Files and the backups folder. An installed or parked plugin keeps its oldest and newest. A plugin confirmed gone loses all. If it cannot tell, the backups move to `<backups>\Off\cleanup\<path>` and are journaled in `generated\mwdialog_cleanup_journal.jsonl`. `--dry-run` lists the groups; it asks first unless `--yes`. |
| `--clean-up-undo` | *(flag)* | Put back the backups the last `--clean-up` moved to `Off\cleanup\`, checked by SHA-256. Never over a different file. |
| `--trace` | `<ID ...>` | Follow object IDs through the load order: who defines, places, deletes or scripts them. |
| `--fix-log` | `<PATH>` | Where to append the fix record. Default `mwdialog_fixes.log`. |

**`--redundant` details.** It finds:
- plugins that do the same job as another, where nothing of theirs would be missed (including a modular piece of a combined plugin whose records are all copies in others);
- two versions of one mod;
- plugins later ones replace, where every change is made again to the same fields (so the Multipatch keeps nothing of it), or an older build of a later plugin's work that the later one has 90% of the records of;
- plugins that add only records nothing else uses, usually a patch for a mod that is not installed.

If a plugin's records are used only by another plugin found redundant that stays on, the first stays on too. For `--redundant-auto`, an older build that still wins a few records lists them as lost.

**`--update-saves` details.** It works on any load order, even one these tools never managed. The plugins are the ones the load order file (`mwdialog_load_order.txt`; `Morrowind.ini` only when there is none) turns on, in game load order (masters first, then by date). It:
- renames a renamed patch in the save (MWSoundFix to MWScriptFix);
- updates plugin sizes;
- drops the save's changes to references Cell Fixes now deletes;
- pads saved locals of scripts `--scriptfix` rewrote;
- writes the save's plugin list in the current order (a different list, even only in order, makes the game reload every plugin and can crash);
- removes scripts and objects no loaded plugin defines, and objects the game made whose mesh is gone;
- removes plugins that are not loaded, with their changed references.

It reports other scripts whose locals changed, which it cannot fix yet. N saves, newest first (default 15), or `=all`. Originals go into one zip per run, `backups\saves\update-saves-<date>.zip`, checked before any save is rewritten. A repaired save keeps its date. It refuses while Morrowind runs, when the plugin list is cut off, and when a listed plugin is not in Data Files. `--dry-run` only reports. On an unmanaged install, run with `--dry-run` first: a healthy save reports nothing to repair.

**`--preserve-saves` details.** `basic` skips `--scriptfix` (it adds script variables), topic renames, any Cell Fixes rebuild or removal that would bring back a deleted object, and setting aside an old Performers patch. It still rebuilds Cell Fixes otherwise, so objects adrift in the sky and doubled objects can be deleted and unowned things given owners mid-playthrough. `strict` does all that and keeps the active plugins, the auto-merge and Cell Fixes exactly as they are: `--unmerge` and `--reenable` are refused, `--auto-merge` is kept, and doubled, redundant and conflict turn-offs are reported only. It also skips the reference clean-ups and persistence flips. What it holds back is reported. Details: [MORE_INFO.md](docs/MORE_INFO.md#15-keeping-a-game-in-progress---preserve-saves).

---

### mwdialog_luafix switches

| Switch | Argument | What it does |
| :--- | :--- | :--- |
| `--version` | *(flag)* | Print the version and exit. |
| *(default)* | `[PATHS ...]` | Analyze the given staged mod folders or Lua files. Default: every staged mod with an `MWSE` folder. A path in Data Files is refused. Writes `plans\mwdialog_luafix_plan.txt` and `generated\mwdialog_luafix_known_bugs.txt`. Unreadable, undecodable or unparsable files are listed after the findings, with a count, and in the `--json` output. |
| `--staging` | `<DIR>` | Vortex's staging folder. Default: Vortex's setting. |
| `--apply` | *(flag)* | Do the reviewed AST patches in `plans\mwdialog_luafix_plan.txt`. |
| `--yes` | *(flag)* | With `--apply`: do not ask first. |
| `--undo` | *(flag)* | Put back the files the last `--apply` patched. |
| `--force` | *(flag)* | With `--undo`: also put back files changed since they were patched. |
| `--level` | `high` / `medium` | What gets patched: `high` (default), or also medium-confidence findings. |
| `--include-own` | *(flag)* | Also check the suite's own mods (names in `Data Files\MWSE\mods\mwsuite\ownmods.json`, or a built-in fallback) and any `exemptMods` in the settings. Both are skipped by default. Only A1-A5 (nil guards) and F1 (log shim) are applied to them. `ownMods` is the first-party list; `exemptMods` is a user list. |
| `--luajit` | `<PATH>` | LuaJIT or luac for the syntax check. Default: `tools\luajit\luajit.exe`, then `luajit` / `luac5.1` / `luac` on PATH, then the `lupa` Python package if installed. |
| `--no-syntax-check` | *(flag)* | Patch even without LuaJIT or luac (parser only). Without it, `--apply` with no checker refuses (exit 2). |
| `--log-shim-always` | *(flag)* | Add the log shim even where `mwguard` covers it. |
| `--lua-log` | `flagged` / `all` / `off` | Which mods get the log shim. Default `flagged`. |
| `--no-cache` | *(flag)* | Read every file again. |
| `--all` | *(flag)* | Also list what was left alone on purpose. |
| `--json` | `<PATH>` | Also write findings as JSON to this file. With `--core-only`, the result goes to JSON; `-` prints it to stdout (summary to stderr). |
| `--diff` | *(flag)* | Show each patch as a diff. |
| `--core-only` | `[FOLDER]` | Check and patch only the MWSE core files a KnownBugs rule names (today KB3/KB4 on `core\mcm\components\pages\exclusionspage.lua`). Runs at once with no plan file, for a caller such as MWManager after `MWSE-Update.exe`. `FOLDER` is the Morrowind folder or its `Data Files` folder (default: `Data Files`). Nothing else is scanned. Each file gets one status: `applied`, `already-patched` (our header is there, no fingerprint left), `no-match` (upstream fixed or changed it), `partial` (a rule matches only some parts; nothing written) or `refused` (with a reason: file missing, no syntax checker, patch rejected, changed since checked). Uses the same backup, journal, hash check and `--undo` as `--apply`. |
| `--dry-run` | *(flag)* | With `--core-only`: only check. Write nothing, take no lock. |

Notes:

- **`--core-only` exit codes**: `0` done (applied, already patched or no match), `1` another tool or MWManager holds the lock, `2` a file was refused, `3` partial (and none refused), `4` no such Morrowind folder.
- **Log shim**: the shim is version 8. `F1 high` in the report means the plan adds or upgrades it; a file with the current shim shows `shimmed`. Each handled log starts new in each game session like `MWSE.log`. The previous session's log is kept as `<mod>.old.log` (replacing the older one).

### mwdialog_paths.py and mwdialog_logcapture.py

- `python mwdialog_paths.py --deploy-lua [--data-dir PATH]` copies `lua tools\` into `Data Files` and shows what changed. With the game closed.
- `python mwdialog_paths.py --undo-lua-prune` puts back the Lua files an earlier play deploy removed after a suite update. It is also described in the play section above.
- `mwdialog_logcapture.py` is the watcher that log capture starts. See [Capturing logs](#capturing-logs).

---

### Exit codes and environment variables

| Tool | Code | Meaning |
| :--- | :--- | :--- |
| `mwdialog_check` | `0` | Done, no ERROR left. |
| `mwdialog_check` | `1` | Done, ERRORs reported. Also: another tool or MWManager holds the lock, or a step had nothing to do (for example `--reenable` with no match). |
| `mwdialog_check` | `2` | Failed or refused: Vortex folders not found, a bad rules entry, `--full` stopped, the sound cache not written, and so on. |
| `mwdialog_check` | `3` | `--play` refused: a plugin's master is missing, off, or loads after it. |
| `mwdialog_check` | `4` | `--play` refused: the hash check failed (`--play-force` starts anyway; `--rebaseline-hashes` accepts the files). |
| `mwdialog_check` | `5` | `--play` refused: mods were added, removed or updated since our patches were built (`--fix` rebuilds them). |
| `mwdialog_check` | `6` | `--play` refused: a mod updated or added since the last `--sort` would load among or after our patches (run `--sort` first). |
| `vortex_tidy`, `mwdialog_luafix` | `0` / `1` / `2` | Done / lock held, nothing to undo, an `--undo` that refused or left items in the journal, or some actions left unapplied / no plan, plan mismatch, Vortex folder not found, or (luafix) no syntax checker for `--apply`. |
| `mwdialog_check.bat` | `9009` | Python 3 was not found. |

Environment variables: `MWRECOMPILE` (path to `MWRecompile.exe`), `APPDATA` (where Vortex's settings are read), `MWDIALOG_PAUSE` (set by `mwdialog_check.bat` when started from Explorer: wait for Enter at the end), `MWMANAGER_DELEGATED_LOCKS` (set by MWManager for the tools it starts), and `MW_SRC` (tests only: the folder of scripts to test).

Details: [MORE_INFO.md](docs/MORE_INFO.md#14-files-exit-codes--environment).

---

## Plan-Then-Apply Workflow

`vortex_tidy.py` and `mwdialog_luafix.py` use a plan-then-apply workflow:

1. **Make the plan.** Run `python vortex_tidy.py` (or `python mwdialog_luafix.py`). The tool scans, works out moves, asset repairs and Lua patches, and writes a plain-text plan in `plans\`. The plan lists every action, and for Lua patches the rule and line.
2. **Review it.** Read the plan file.
3. **Apply.** `--apply` works the plan out again and compares it with the file, action by action. If anything differs (a file changed, a mod was added, the plan was edited), `--apply` refuses (exit 2). It keeps the old plan as `<plan>.prev.txt` and writes a fresh plan. No plan file, or a blank one, also refuses. A Lua file whose hash changed since the check is refused on its own.
4. **Blanking.** After an apply, the plan file is blanked (a second `--apply` does nothing until you plan again), or cut to what was not applied. Copies of the plan as reviewed and as enacted go to `backups\tidy\<run>\` (`backups\luafix\<run>\` for luafix).
5. **Undo.** Every move, Lua patch and tidy asset repair is journaled (`generated\vortex_tidy_journal.jsonl`, `generated\mwdialog_luafix_journal.jsonl`). `--undo` puts back the last `--apply`. Lua originals are copied to `backups\luafix\<run>\`; tidy asset originals to `backups\tidy\<run>\assets\<mod>\`, with SHA-256 in the journal. Tidy `--undo` stops before changing anything if an original is missing or altered, or a file changed since (`--force` overwrites when the original hash matches). Luafix `--undo` leaves a changed file alone unless `--force`.

---

## Load Order and Starting the Game

- **Load order:** `generated\mwdialog_load_order.txt`, one plugin per line. It is made from `Morrowind.ini`'s `[Game Files]` the first time. After that it is the list the tools read. An empty or damaged list is replaced by its backup. Plugin dates, set by `--sort`, decide the load order.
- **`Morrowind.ini` is written** when a run that changed the list (`--sort`, `--add-all-esp`, a merge, a plugin turned off) ends normally. MGE XE's distant land generator then sees the same order. `--play` writes it again. Plugins not in Data Files are left out. It is not written with `--dry-run`, `--plugins` or `--openmw-cfg`. Backups: the first ini before the tools changed it is `backups\legacy\Morrowind.ini.mwdialog-original.bak`; the latest previous one is `backups\Morrowind.ini.mwdialog-play.bak`; every version has a dated copy in `backups\legacy\`.
- **Automatic repairs before a run:** if `Morrowind.ini`'s list was cut at the 32,767-character section limit (and there is no `mwdialog_load_order.txt` yet), the run does `--add-all-esp --sort --yes` first. If an `[Exact]` group came apart (a plugin was saved since the last sort), it does `--sort --yes` first. `--dry-run` only reports these.
- **Follow-ups:** `--sort` that changes which version of a record wins, and `--auto-merge`, then run `--fix --multipatch`. A sort that only swaps plugins with nothing in common, or identical copies, keeps the patches. `--unmerge` runs `--add-all-esp --sort`. `--no-follow-up` skips follow-ups.
- **Compatibility guard:** before `--fix`, `--multipatch`, `--auto-merge` or `--merge` writes anything, the run checks for incompatible plugins (moved land and the like; asked in a console). It stops if the check fails.

**`--play` checks.** `--play` (or double-clicking `Play Morrowind.bat`) does these checks in order:

1. Every active plugin's master is present and loads before it. Refusal: exit 3. `--play-anyway` starts regardless.
2. No mod updated or added since the last `--sort` would load among or after our patches. The dates `--sort` set are in `generated\mwdialog_sort_snapshot.json`. Refusal: exit 6, run `--sort` first. A changed mod that still loads before the patches only warns. `--play-anyway` starts regardless.
3. No mod was added, removed or updated since our patches were built. Refusal: exit 5, run `--fix`. In a console it asks `[y/N]`; `--play-anyway` starts regardless. Both are a seriously bad idea.
4. Core files and our patches match their recorded hashes. Refusal: exit 4; `--play-force` starts regardless. See [the hash check](docs/MORE_INFO.md#the-hash-check-before-starting).

Each refusal prints `PLAY_REFUSED <code> <reason>` on stderr (`masters`, `hash_check`, `plugins_changed`, `sort_needed`) before the message.

Then `--play` writes `Morrowind.ini`, deploys `lua tools\` into `Data Files`, sets `SteamAppId` (so Steam does not redirect to the launcher), and starts `Morrowind.exe` directly. On its own, it does only this and starts the game.

**Lua deploy details.** Missing files are copied. A deployed file whose SHA-256 differs from its `lua tools\` copy is replaced, with the old one backed up in `backups\lua deploy\<date>\`. Only current fingerprints are compared, so a file you reverted or restored deploys like any change, whatever its date. Your `MWSE\config\` settings are always left alone. `generated\mwdialog_lua_manifest.json` records only the SHA-256 of each file deployed. Files an earlier `--play` deployed for a mod no longer in `lua tools\` are removed with their `*-metadata.toml` and `MWSE\config\` settings. They are backed up to `backups\lua prune\<date>\` and listed. `python mwdialog_paths.py --undo-lua-prune` puts them back.

Details: [MORE_INFO.md](docs/MORE_INFO.md#starting-the-game---play).

### Capturing logs

`--capture-logs` works only with `--play` (`mwdialog_check.bat --play --capture-logs`, or `Play Morrowind.bat --capture-logs`; `--full --play --capture-logs` passes it to the final game start, not to `--full` steps). Without `--play` it is ignored with a warning.

When `Morrowind.exe` exits, a hidden watcher copies the logs into `conflict-tools\reports\log-captures\<date-time>\`, with a `capture.txt` summary. It copies `MWSE.log`, `Data Files\MWSE\logs\`, `Warnings.txt`, the MGE XE / `mgeHost64` / d3d / MSOC logs, `Morrowind.ini` and the Windows "Application Error" events for the game (`windows-events.txt`). If the game exits cleanly and another `Morrowind.exe` starts within seconds (a hand-off or quick relaunch), the first run's `MWSE.log` is kept in `first-exit\` if the second run rewrote it. "Game started" in `capture.txt` is when `--play` started the game. The folder name ends in `-crash` when the exit code is not 0, `MWSE.log` says "Morrowind has crashed!", or Windows logged an Application Error for the game.

Every file is scrubbed as it is copied. The game's full path becomes `<MORROWIND>`; Vortex staging and downloads become `<STAGING>` and `<DOWNLOADS>`; your user folder becomes `<USERPROFILE>`; your user name becomes `<USERNAME>`; the PC name becomes `<COMPUTERNAME>`; an account id (`S-1-5-21-…`) becomes `<SID>`. This is the same scrub as `--pack-report`. Paths inside the game folder and Windows DLL names are kept. Non-text files (UTF-16 or binary) cannot be scrubbed, so they are left out and listed. The newest 20 captures are kept. The watcher never stops the game from starting; if it cannot start, the game runs without it. Its messages go to `log-captures\watcher.log`, cut to its newest lines past 256 KB. Attach the capture folder (zipped) to a bug report.

The watcher is `mwdialog_logcapture.py --watch <PID> --game-dir <FOLDER> [--process <EXE>] [--out <FOLDER>]`. `--play` starts it; do not run it by hand.

---

## Key Features

### Dialogue and INFO links

Each topic's responses (`INFO`) form a doubly linked list: `INAM` is the response ID, `PNAM` the previous response, `NNAM` the next one. `mwdialog_check.py` checks both links (`scan`, then `plan_fixes` / `run_fix`). It places responses by `PNAM`: the game puts each response after its `PNAM` as it loads, file by file, and treats `NNAM` as a hint.

- A `PNAM` that points to itself, to a response outside the topic, or to a deleted one is an error. It is re-linked: past deleted responses to their old slot, else to the response before it in the same plugin, else to the end of the topic from earlier files, else to the top.
- A broken `NNAM` is reported and left alone. A self-pointing `NNAM` is cleared.
- A loop is an error only when it is made only of one plugin's own `PNAM` links. It is broken by re-linking to a response outside the loop. Links across plugins cannot loop this way, and a plugin re-ordering its master's responses is normal.
- When `--fix` deletes a response, every `PNAM` and `NNAM` in that file pointing at it is re-pointed to the deleted response's own link.
- Responses outside any topic, with no ID, or duplicated (the earlier copy) are deleted.

### Cell conflicts and footing rescue

- **Land moves:** big overhauls (such as Anthology Solstheim or Tomb of the Snow Prince) move whole landmasses. `mwdialog_anthology_override.py` detects script coordinates, pathgrids and landscape height shifts, and asks you to isolate incompatible mod branches.
- **Always-lose and INCOMPATIBLE losers:** choices `[7]` and `[8]` add a plugin to `generated\mwdialog_check.conflict.blacklist.txt`, which `--cell-conflicts` and `--sort` read. A plugin turned off in an INCOMPATIBLE pair is saved in `generated\mwdialog_incompatible_losers.txt` and is not asked about again while the winner is active. Delete a line to undo either.
- **Footing rescue (`mwdialog_footing.py`):** when a mod moves or removes a dock, pier or coastline, an NPC another mod placed there can float or drown. `find_footing` raycasts against NIF collision meshes (`RootCollisionNode`) and exterior `LAND` heights. It searches 128 units around in 8-unit rings, then up to 4096 units, for dry, level footing at most 64 units above or below the old height. This runs in `--fix` inside `fix_cell_winners`. The same step runs `find_float_drops`, which lowers loose exterior items onto what is under them now (the offline z pass into Cell Fixes). Interiors are handled in game by `mwfloatfix`.

### AutoMerge and Multipatch

- **AutoMerge (`mwdialog_check AutoMerge.esp`)**: frees plugin slots by merging active `.esp` files with no cell, land or pathgrid edits that can move together without changing what wins. The inputs are turned off and recorded, so `--unmerge` can restore them.
- **Multipatch (`mwdialog_check Multipatch.esp`)**: like tes3cmd multipatch: merged leveled lists, fog density `0.0` set to `0.01`, and reverted exterior cell names. By default it also merges objects several mods change, field by field, like TES3Merge.
  - For an NPC merge where race, head and hair combine into a look no plugin has, and the head or hair does not fit the race or sex, the race and female flag come from the last plugin that changed them. Head and hair come from the last plugin whose parts fit.
  - A second wearable item for one slot that only the merge produced is dropped.
  - Beast-race NPCs with no model or a humanoid skeleton get the beast skeleton `base_animkna.nif`. Those whose pose model lacks the beast bones get a copy with the bones added (`Meshes\mwdialog_beastpose\`).
  - A catch-all response that hides other plugins' lines is moved below them. A response a plugin re-links after its own new ones is moved there too. Each is deleted and added again under a new id, listed in the fix log.
- **Voice add-ons and copied companions (`companion_copies.txt`):** a companion mod that copies another mod's companions under new ids loses what a voice add-on gave the originals. `--multipatch` puts the voice lines back on responses the copying mod re-saved, and on the copy's own responses with the voiced text. `--fix` (Cell Fixes) deletes the original where it stands in the same cell as its copy. `companion_copies.txt` (beside `mwdialog_load_order.txt`, or in the folder named by `MWDIALOG_COMPANION_COPIES_DIR`) takes `keep = <npc id>` (never deleted) and `no-voice = <npc id or plugin>` (no voice lines carried). `--no-voice-carry` and `--no-copy-dedupe` turn these off.

### Audio script recompilation

Morrowind's `GetSoundPlaying` returns `0` for some object sounds. A script written as `if ( GetSoundPlaying == 0 ) PlayLoopSound3D ...` then runs every frame, chokes the audio channel and causes stutter.

- `--scriptfix` (and `--fix`, unless `--no-scriptfix`) finds these polling loops, plus AddItem/RemoveItem lines that name the script's own object, and conditional chains that open with `elseif`. The Construction Set compiles an opening `elseif` so the first branch never runs. `elseif_open` fixes only an `elseif` that opens the conditional; one after an `endif` that broke it is reported only.
- The rewrite manages loop state with a tracking flag (`mwdialog_scriptfix.rewrite`), makes the self-referencing AddItem/RemoveItem lines implicit (`self_target`), and turns an opening `elseif` into `if` (`elseif_open`).
- `tools\MWRecompile\MWRecompile.exe` compiles the result into `mwdialog_check - MWScriptFix.esp`. A script is patched only when its unchanged source compiles to the bytecode it ships with.

### MWSE Lua analysis and KnownBugs

`mwdialog_luafix.py` uses a pure-Python Lua 5.1/LuaJIT parser (`mwdialog_lua.py`) to build an abstract syntax tree (AST). It does not use regex matching.

- **Nil guards:** adds guards before unchecked property reads (for example `e.reference.object`).
- **Priority compression:** event priorities at or above 10,000 in absolute value (`priorityLimit`) are made ordinary, keeping their order. Default (`priorityMode` `keepOrder`) maps them to 9000-9999 (10000 -> 9000, 1e6 -> 9200, `math.huge` -> 9999; negative ones negated), so they still run before ordinary priorities. `clamp` uses 1000-1999.
- **Log shimming (rule `F1`):** for a mod with log-spam signs (logging every frame, in loops, in frequent events, debug flags on), `print` and `mwse.log` lines past its allowance go to `Data Files\MWSE\logs\<mod>.log`. That log rotates at 2 MB and takes at most 25 lines a second. Errors and lifecycle lines still reach `MWSE.log`. `--lua-log all` gives every logging mod the shim; `off` gives none. The current shim is version 8. In the report, `F1 high` means the plan adds or upgrades the shim; a file with the current shim shows `shimmed`. A mod that opens its own log in append mode under `Data Files\MWSE\logs\` gets the same treatment: the first open in a session starts the file new, later opens append.
- **General rules first, KnownBugs last:** general rules (including `Y1` for syntax LuaJIT always rejects, `F3` for true/false in log text, and `R1` safe handles) run before the KnownBugs table. A KnownBugs part applies only where no rule matched. `KB5`, `KB28` and `KB51` were retired because a rule makes the same repair; a new entry must say why no rule can express it. Icons and textures stay as the mod ships them: no rule or KnownBugs entry rewrites an image path or extension (`I1` and `KB20`, `KB25`, `KB26` were removed 2026-11-26).
- **Targeted KnownBugs (KB1-KB4, KB6-KB17, KB19, KB23, KB29-KB50, KB52-KB54):** fix known crashes, memory leaks, sound-loop stacking, unbounded UI growth (such as MWSE Core's `ExclusionsPage` unbounded item pagination), missing-comma syntax, nil crashes, and handlers that register again on every load. There is no KB18: the WBSR save-block conflict runs in `mwsaveguard.wbsr_bard`, not as a luafix patch. KB52 covers Tamriel Data's Detect Invisibility opacity pass, which failed every frame on a stale reference. KB53 covers Animated Dialogue 2.4.0's particle pass, which cached `niParticleSystemController` pointers and read a freed one every render frame in dialogue. When Animated Dialogue is detected, the runtime patch `mwpluginpatches` `animatedDialogueGuard` also drops a cached particle controller or flicker light that left the scene, so its lighting and particle options can stay on; Animated Dialogue's files are not edited. See [MORE_INFO.md](docs/MORE_INFO.md) for the catalog.
- **MWSE performance checks (report only):** `G6` `tes3.getReference` in a frequent handler or fast timer (except `"player"`). `G7` `tes3.rayTest` every frame, or in a frequent handler, with no `maxDistance`, no `root`, or `accurateSkinned`. `T1` `timer.start{ callback = "name" }` with no matching `timer.register` anywhere in the mod. `P1` `ref.data` written on a non-actor reference without `ref.modified = true`. `V1` (number before a vector in `*`, `+`, `-`) flags only operands with vector evidence: MWSE vector fields and functions, `tes3vector3.new`, a reference's `.position`, or a local set from one. `H2` does not flag a timer started in `loaded` or in a custom event fired only from `loaded`. `D1` also flags costly work in an `infoFilter` handler before it checks `e.passes`. `MWSE\backups\` and switched-off folders are skipped. Files nothing loads are listed as unreferenced, and their report-only findings are set aside.
- **Tuning rules:** `G2` makes a per-frame handler that only polls state run every `minInterval`. `G2S` does the same for a handler `G2` would leave at medium that scans the world every frame (for example with `tes3.rayTest`, `:iterateReferences()` or `tes3.findActorsInProximity`) and shows nothing frame-critical. `G8` shows the same literal `tes3.messageBox` in a per-hit or per-decision combat event at most once per `messageInterval` (default 10 s). `U1` writes the `.text` of a per-frame handler's own label only when the value changed. `M1` returns from an `enterFrame` handler with no UI work in menu mode. `HK1` returns from a keyDown, keyUp, mouse button or mouse wheel handler that does world work and never checks the menu state, so a key pressed while binding it in an MCM does not fire it. `M1` and `G2` share a handler's first guard line instead of adding it twice. Config key `skipRules` (generic rule ids such as `"G2S"`, `"G8"`, `"U1"`) reports a rule but never applies it, like `skipKnown` does for KnownBugs. See [MORE_INFO.md](docs/MORE_INFO.md) for the rule table and config keys.
- **Reference-safety patches (KR1-KR3):** safe handles in AURA's fader and Attend Me's timers. On by default; `"skipKnown": ["KR2"]` leaves one out. The frame-drain patches KP1-KP4 were removed (they fixed no bug). A file they already patched keeps it until `--undo` or a reinstall.

---

## MWSE Suite

For the in-game menus and settings, see the [Lua suite guide](docs/MWSUITE-README.md).

First-party modules live in `lua tools\MWSE\mods\mwsuite\`, with their `*-metadata.toml` files, `ownmods.json` and `MWSE\config\mwguard.json`. `--play` deploys them to `Data Files` (MWManager does too). Luafix reads the first-party list from `Data Files\MWSE\mods\mwsuite\ownmods.json` (schema `{"version": 1, "ownMods": [...]}`). If that file is missing from a deployed mwsuite folder, it uses a built-in copy and warns. Luafix skips those mods and any `exemptMods` unless `--include-own` is given; then only A1-A5 and F1 apply. See [MORE_INFO.md](docs/MORE_INFO.md#13-mwse-suite-notes-cr-18) for the module list.

Recent suite work:

- **Log shim v8** (`mwdialog_luafix.py`): the start-up line count starts again when a save loads, so each load's start-up lines reach `MWSE.log` up to the cap. Version 7 gives fresh logs each session, including a mod's own append-mode log. Version 6 tightened the lifecycle allowlist, so lines like "Dialogue started with..." are not treated as init lines. The shim still intercepts `print` and `mwse.log`.
- **mwsaveguard**: if a requested save never reaches saveguard because another handler returned false, it logs this and lists the registered save handlers (even behind other mods' wrapped `event.register`). It says whether the save-renaming mod was reached, and asks again every second for up to 20 seconds (a Mod Config toggle; one message, no spam) until the save goes through or it gives up. The log shows the final name. `wbsr_bard`, loaded from mwsaveguard, releases only WBSR's save block for bard and performer songs; real dialogue still blocks saving. The toggle is on by default when WBSR is installed and loaded, and off (registering nothing) when it is not.
- **mwhangwatch**: has no Mod Config tab of its own. Its settings are on the **MW Suite: Guard & Hang Watch** page that mwguard registers, on page *Memory & Hang Log*. Closing the menu saves them to `mwhangwatch.json`, next to `mwguard.json`. The low-memory warning (address space at `memLimit`, 80% by default, 70-99 in the MCM) is a non-modal toast and is opt-in (`memWarn` defaults to false). Hang watch (`enabled`) stays off until you turn it on.
- **mwfloatfix / `mwdialog_check --fix`**: `write_float_data` stamps `mwfloatfix_data.json` with the size and an FNV-1a content hash of Cell Fixes, not the plugin's file date. `--fix` also runs an exterior z pass (`find_float_drops`) into Cell Fixes; interiors are checked in game.
- **mwsoundguard**: when a repeating sound comes from an object whose id is only a number, the log also records the mesh, name, source mod and Lua caller when there is one.
- **mwguard**: its Mod Config menu is **MW Suite: Guard & Hang Watch**, with pages *Memory & Hang Log* and *Lua Profiler*. `EnableLogTimestamps` (off by default; changing it needs a restart) prefixes every `MWSE.log` line written through `print` / `mwse.log` with a time. `logTimestampMode` is `wallclock` (default, `[HH:MM:SS]`) or `elapsed` (whole seconds since launch, `[000042]`). These are on *Memory & Hang Log* as **Timestamp MWSE.log Lines** and **MWSE.log Timestamp Style**, not on the Lua Profiler page.

Other suite modules: `mwcollide`, `mwstranded`, `mwperformers`, `mwinfoloop`, `mwcriminal`, `mwcompanions`, `mwexitguard`, `mwpluginpatches`, and the other folders under `mwsuite`.

---

## OpenMW Converter (experimental)

An OpenMW-to-MWSE converter is being developed separately. It is not released, not included and not needed. If it is found on PATH or beside these tools, tidy can use it. Until then, OpenMW-only mods are set aside in `Off\<plugin name>\OpenMW\`. See `--convert-omwscripts` above.

---

## Directory Layout

Install into a subfolder of the Morrowind folder, for example `<Morrowind>\conflict-tools\`.

Run from that folder or the game root. With no `Data Files` argument, the tools use the first folder holding `Morrowind.ini` among: the working folder, its parent, the parent of the scripts' folder, and the scripts' folder. Vortex's staging and download folders come from Vortex settings (`state.v2` or settings backups under `%APPDATA%\Vortex`). If not found, they come from Vortex's marker file in the folder saved in `generated\vortex_paths.json`, or in Vortex's default location. `--staging` and `--downloads` override them.

The `.bat` files are the usual way in:

- `mwdialog_check.bat` with no arguments scans and opens `generated\mwdialog_report.txt` in Notepad. With arguments it passes them through; its header lists common commands.
- `vortex_tidy.bat` passes its arguments to `vortex_tidy.py`.
- `Play Morrowind.bat` runs `mwdialog_check.bat --play`. It checks masters, writes the load order into `Morrowind.ini`, updates the Lua tools, then starts `Morrowind.exe` without the launcher. It keeps its window open only if that ends with an error code. It works from `conflict-tools\` or copied into the Morrowind folder. Add steps before `--play` in it (for example `--sort --yes --play`) to run them every time.

**GUI (source checkout only).** `gui\Conflict Tools GUI.bat` opens a window of preset buttons in the Quick Start's order: Check my game, Plan and Apply the tidy (Vortex), Preview the fixes and Fix everything (`--full`), Play Morrowind, the two Undo buttons and Make a bug report. A **Saved games** choice adds `--preserve-saves` or `--preserve-saves=strict` to the fixes; it starts on Mid-playthrough when the `Saves` folder holds a saved game. Previews run inside the window and show a short summary (Show details has the full output). A button that changes the game asks first, then runs in its own console window, where the tools ask their questions as usual (Play asks nothing and keeps its console open only on a failure). **Advanced options** shows a tab per tool (`mwdialog_check`, `vortex_tidy`, `mwdialog_luafix`) with every switch, read from the tool itself; ticking `--all` or `--full` ticks and locks the switches they run. Its tests are in `gui\tests\` (`python -m pytest gui/tests`).

```text
Morrowind\
 +-- Morrowind.exe
 +-- Morrowind.ini
 +-- mgeXE.toml                 [MGE XE (G7): its grass_plugins list is read]
 +-- mlox\                      [mlox_user.txt / mlox_base.txt, read by --sort]
 +-- Data Files\
 +-- conflict-tools\             [Repository root]
     +-- mwdialog_check.py        [Main plugin analysis and patcher]
     +-- mwdialog_check.bat       [Windows batch runner]
     +-- Play Morrowind.bat       [One click: mwdialog_check --play]
     +-- vortex_tidy.py           [Vortex staging organizer and sanitizer]
     +-- vortex_tidy.bat          [Windows batch runner]
     +-- gui\                     [Conflict Tools GUI.bat; source checkout only]
     +-- mwdialog_luafix.py       [MWSE Lua AST hardening tool]
     +-- mwdialog_*.py            [Helper modules; see docs/MORE_INFO.md for the module map]
     +-- README.md                [This documentation]
     +-- LICENSE
     +-- docs\                    [MORE_INFO.md, QUICK_START.md, MWSUITE-README.md;
                                   docs\dev\: LUA-DEBUGGING.md, OFF-LAYOUT.md, LUA_MOD_BUGS.md]
     +-- plans\                   [Plan-then-apply files (.txt)]
     +-- generated\               [Load order, rules, records, caches, journals, reports]
     +-- backups\                 [Backups: legacy\, luafix\, tidy\, lua deploy\, saves\]
     +-- tools\                   [Bundled utilities (see below)]
     +-- lua tools\               [MWSE suite modules deployed to Data Files]
     +-- tests\                   [pytest suite (repository only)]
     +-- diag\                    [local, not in the package: one-off diagnostics]
```

When the tools are not inside the game folder, their records go in the game folder and backups go to `<game>\mwdialog_backup\`.

---

## Requirements and Bundled Binaries

- **Python 3.9 or newer**, standard library only. Tested on 3.9 and the latest 3.x.
- `lupa` is optional. Luafix uses it as a last-resort syntax checker when no LuaJIT or luac is found. The luafix tests that use `lupa` run on 3.14 and are skipped when it is not installed.
- Run tests with `python -m pytest tests` (or `pytest tests`). Always name the `tests` folder: a plain `pytest` also collects old copies under `_backup\...\tests` and fails on duplicate test names.
- **Windows** is required (Win32 process management, MAX_PATH handling, Vortex integration).
- **Bundled binaries** are in `tools\`. See [tools/README.md](tools/README.md) for licenses and layouts:
  - `tools\texconv.exe`: DirectX texture processing, DDS mipmap generation and compression (MIT).
  - `tools\ffmpeg.exe` and `tools\ffprobe.exe`: audio checks, format conversion, silent stand-in synthesis, and sound durations for `mwsoundguard_data.json` (LGPL static build).
  - `tools\7z\7z.exe`: archive checks for download master verification (LGPL / unRAR). Optional: `--no-archive-lookup` skips it.
  - `tools\luajit\luajit.exe`: syntax check for patched Lua mods (MIT).
  - `tools\MWRecompile\MWRecompile.exe`: recompiles rewritten sound scripts for `--scriptfix`.
- The release zip is about 24 MB, mostly ffmpeg, 7-Zip and texconv. Source archives for ffmpeg, LAME and 7-Zip are included to meet their LGPL licences.

---

## Developer Tools

These scripts are in the repository and are never deployed into an install.

### deploy.py

Copies the runtime files and docs chosen by `deploy_manifest.txt` (git-tracked) from the repository to an install, usually `<Morrowind>\conflict-tools\`.

```text
python deploy.py [TARGET] [--backups DIR] [--dry-run]
python deploy.py -h | --help
```

| Switch | Argument | What it does |
| :--- | :--- | :--- |
| `TARGET` | `<PATH>` | Target folder. Saved in `deploy.ini` beside `deploy.py` (never committed). With no `TARGET`, the saved one is used. |
| `--backups` | `<DIR>` | Where backups of overwritten files go, also as `--backups=DIR`. Saved in `deploy.ini` too. Default: `_deploy_backups` beside the repository. Never inside `TARGET` or a game install. Each deploy gets `conflict-tools-deploy-<stamp>\` with `SHA256SUMS.txt`, `NEW_FILES.txt` and a relative `ROLLBACK.ps1`. |
| `--dry-run` | *(flag)* | Report what would be copied, retired and backed up. Write nothing, not even `deploy.ini`. |
| `-h`, `--help` | *(flag)* | Print the full help and exit. |

A tracked file is deployed when it is missing from `TARGET`, or its working-tree content differs from `TARGET`'s copy (line endings alone are not a change). There is no no-downgrade check, so a reverted or restored file goes out like any other change. A real run into a Morrowind install (`TARGET` holds `Morrowind.exe` or `Data Files`, or is inside one) refuses while Morrowind is running; it never stops it. MWManager running does not matter. Other targets are not checked for running programs. Exit codes: `0` done, `1` refused or a copy failed its hash check, `2` unknown switch or no target.

### doc_scan.py

Checks that the docs and the code agree on command-line switches. Never edits anything.

```text
python doc_scan.py [DIR]
python doc_scan.py -h | --help
```

It reads `README.md` and `docs\*.md` (not `docs\dev\`, and not a local `docs\CHANGES.md`) and the switches the tools define (argparse and hand-written parsers). It prints one line per documented switch the code does not have (file, line, tool checked) and one per switch the code has that no doc mentions, then a summary. A switch hidden with `help=argparse.SUPPRESS` (retired or internal) is not listed as undocumented. Flags of other programs (`luajit`, `git` and so on) after that program's name are left out. `DIR` checks another copy of the project. Exit codes: `0` clean, `1` something to fix, `2` unknown switch.

### sync.py

A local developer script on this machine, not part of the package. It is in `.gitignore`, not committed, and never deployed (`deploy.py` refuses it). A fresh clone does not have it. Where it exists, it copies the tools from the checkout into MWManager, one way. It never writes to a Morrowind install (`deploy.py` is the only tool that does). The MWManager path is saved in `sync.ini` beside it (also ignored).

### release.py

`python release.py [VERSION]` builds `dist\conflict-tools-<VERSION>.zip` for a GitHub release. The zip holds a `conflict-tools\` folder with what `deploy.py` ships, taken from the last commit (`git archive`, so `.bat` files are CRLF and other files LF). Paths in `RELEASE_EXCLUDE` are left out (the GUI in `gui/` stays out until tested). `dist\Release Notes vX.Y[.Z] Beta.md` goes at the zip root; the build fails if it is missing. `VERSION` defaults to `git describe --tags --always`. It warns when shipped files have uncommitted changes. It is never deployed.

```text
python release.py [VERSION]
python release.py --scripts [VERSION]
python release.py --exe [--exe-dir DIR] [VERSION]
python release.py --both [--exe-dir DIR] [VERSION]
python release.py --check ZIP
```

- `--scripts`: builds `dist\conflict-tools-<VERSION>-scripts.zip` (Python scripts optional zip, including `gui/` without `gui/tests/`).
- `--exe`: packages a compiled PyInstaller bundle from `--exe-dir DIR` (default `dist\conflict-tools`).
- `--both`: builds both the compiled EXE zip and the Python scripts optional zip.
- `--check ZIP`: checks that a zip has one `conflict-tools\` tree and one Release Notes file at the root.
### tes3diff.py

A record-level diff of two plugins. Use it to read what `vortex_tidy` or `mwdialog_check` wrote. It is also the helper for the golden tests in `tests\test_tes3conv_golden.py`. It reads both plugins and writes nothing. It uses **tes3conv** by Greatness7 (https://github.com/Greatness7/tes3conv, MIT License), which turns a plugin into JSON and back. tes3conv is bundled at `tools\tes3conv\` and deployed with the tools. `tes3diff.py` is not deployed. Tests that use tes3conv skip when it is not found.

```text
python tes3diff.py OLD NEW [--tes3conv PATH] [--limit N]
python tes3diff.py --check [--tes3conv PATH]
python tes3diff.py -h | --help
```

| Switch | Argument | What it does |
| :--- | :--- | :--- |
| `OLD` `NEW` | `<PLUGIN>` | The two plugins (`.esp` / `.esm`) to compare. |
| `--check` | *(flag)* | Find tes3conv, verify it against the pinned release and report. Compares nothing. |
| `--tes3conv` | `<PATH>` | The tes3conv program, or a folder holding it. |
| `--limit` | `<N>` | At most `N` changed fields per record. Default 20; `0` for all. |
| `-h`, `--help` | *(flag)* | Print the full help and exit. |

It prints one line per record added (`+`), removed (`-`) or changed (`~`), each changed field as `path: old -> new`, and a summary. Records are matched by type and id (a cell by name and grid), so a record that only moved is not a difference. Exit codes: `0` no differences, `1` differences, `2` unknown switch, `3` tes3conv not found or failed.

**Finding tes3conv:** `--tes3conv`, then the copy that ships with the tools (`tools\tes3conv\tes3conv.exe`), then the `TES3CONV` environment variable (`TES3CONV=off` turns off the rest of the lookup, so tests skip), then `PATH`, then an untracked dev folder: `.devtools\tes3conv\` in the repository, or `_devtools\tes3conv\` beside it. Nothing is put in a game install or the user profile. The vendored copy needs no setup. To try another location, download the official **v0.4.1** Windows asset `windows-latest.zip` from https://github.com/Greatness7/tes3conv/releases/tag/v0.4.1. Check its SHA-256 (`2783e835efdd4e28e9d31d63674c9c036f1332ef948707d581af33e7618a87a9`, GitHub's digest for that asset) and unpack `tes3conv.exe` into one of those folders.

**The vendored copy.** `tools\tes3conv\` holds the unmodified official v0.4.1 Windows `tes3conv.exe`, with its license files (`LICENSE`, `LICENSE-tes3`, `LICENSE-mimalloc_rust`) and a `NOTICE.md` naming the source, tag and checksums. `deploy_manifest.txt` carries it into an install, and into MWManager where the local `sync.py` exists, always with its licenses. `tests\test_tes3conv_vendored.py` fails if the program is there without them, or if its hash is not the pin.

**The pin.** tes3conv cannot print its version, so the check is the SHA-256 of `tes3conv.exe` (`3c259868c9deca42a658ff6c69cbc8578f8eeee99ebab5342bdb73beef650b40`, from that asset). Another program, or a platform with no pinned hash, gets a warning and the run goes on. **The binary may lag the tes3 library it is built on: newer record types or fields may not round-trip.** A diff shows what the converter understands, not byte-for-byte equality.

---

## License

Created by dej (dejunai). Licensed under the **MIT License**; see [LICENSE](LICENSE).

Bundled tools in `tools/` keep their own open-source licenses (see [tools/README.md](tools/README.md)). The optional developer helper `tes3diff.py` and its golden tests use [tes3conv](https://github.com/Greatness7/tes3conv) by Greatness7 (MIT License, pinned to v0.4.1). The unmodified v0.4.1 Windows `tes3conv.exe` is vendored in `tools/tes3conv/` with its license files and a [NOTICE.md](tools/tes3conv/NOTICE.md): tes3conv (MIT, Copyright (c) 2025 Greatness7), the tes3 library it is built on (MIT, Copyright (c) 2022 Greatness7), and mimalloc_rust (MIT). The licenses travel with the program.
