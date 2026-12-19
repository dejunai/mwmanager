# Third-Party Lua Mod Bug Fixes

This file records real bugs in third-party MWSE Lua mods and how we repair them.
It does not record fixes to our own suite mods (see [CHANGELOG.md](CHANGELOG.md)) or plugin and asset repairs.

## Policy

- Repair a third-party file only for a confirmed bug in that mod.
- Prefer a suite hook in `mwpluginpatches` or `mwsuite` for compatibility issues and recurring patterns.
- For a real bug that no general luafix rule can express, add a Known Bugs entry (`KB<n>`) to
  `mwdialog_luafix.py` or `mwdialog_luafix_kb.py`, plus a focused regression test.
- MWSE core is never scanned in general. Only an exact named Known Bugs fingerprint can patch it.
- Patches written into third-party files carry no tool name. They use the `localpatch` marker.

## Known Bugs (KB) and reference-safety (KR) rules

Luafix applies each rule only when its exact source text is present.
`KB23` and `KB29`-`KB50` live in `mwdialog_luafix_kb.py`.
The other entries live in `mwdialog_luafix.py`.
Paths are relative to `Data Files\MWSE\` (under `mods\`, `lib\` or `core\`).

| ID | Mod | File(s) | Bug and repair |
| :--- | :--- | :--- | :--- |
| KB1 | Attend Me MWSE | `mods\attendmemwse\followers.lua` | `refresh()` reads `.mobile` on a reference deleted since the last pass. The read is wrapped in `pcall`. |
| KB2 | UI Expansion | `mods\ui expansion\menudialog.lua` | The topic updater asks for property object `""`, so cached info is never reused. It now uses `MenuDialog_UIEXP_info`. |
| KB3 | MWSE Core | `core\mcm\components\pages\exclusionspage.lua` | Destroys `outerContainer` and then reads its `.parent`. The parent is cached first. |
| KB4 | MWSE Core | `core\mcm\components\pages\exclusionspage.lua` | Builds one UI element per item, with no limit. It now pages 100 items per column with Previous/Next controls. All parts apply, or none. |
| KB6 | OpenUI - MWSE | `mods\spammer\openui - mwse\mod.lua` | The weapon HUD reads `weapon.itemData.condition` before checking for item data. It now guards this and uses `maxCondition`. |
| KB7 | Friends & Frens | `mods\danae\frens\main.lua` | The "Abilities" response prints `%Sign`, which is not a dialogue variable. An `infoGetText` handler fills in the companion's script local `birthsign`. The master is not edited. |
| KB8 | Tamriel Data | `mods\tamrieldata\magic.lua` | Detect Invisibility reads spell lists during a load, when they can still hold saved ids. It now waits for `loaded`. |
| KB9 | Directional Sunrays | `mods\directionalsunrays\main.lua` | The interior sun pass calls the engine's `updateSun` through FFI when there is no current weather yet. It now returns early. |
| KB10 | Robe'n'Hood | `mods\robenhood\main.lua` | Weather lookups read `.index` / `.name` on nil right after a new game starts inside a running game. They are now guarded. |
| KB11 | Nocturnal Moths | `mods\nocturnal moths\util\init.lua`, `effectmanager.lua`, `main.lua` | Weather is indexed without a nil check, and effect caches are kept across saves. Both are fixed. |
| KB12 | Tamriel Data | `mods\tamrieldata\weather.lua` | An `and`/`or` mix leaves `weather.index` unguarded when weather is nil. `silenceCreatures` also reads a nil weather. Both are guarded. |
| KB13 | UI Expansion | `mods\ui expansion\common.lua` | `searchBlock` gets no destroy cleanup, so `clearFilter()` runs on a destroyed element after a new game or load. Cleanup is added. |
| KB14 | Nocturnal Moths | `mods\nocturnal moths\util\init.lua`, `effectmanager.lua` | The looped `R0_moths_fluttering` sound starts again on every call and is not stopped on a load reset. The mod now keeps its own record of the loops it started. |
| KB15 | AURA | `mods\tew\aura\common.lua` | `getTrackPlaying` trusts `tes3.getSoundPlaying`, which often says "not playing" for a 3D loop on a door or window. The mod now tracks its loops itself. |
| KB16 | Flies | `mods\spammer\flies\main.lua` | Re-entering a cell starts another looped `Flies` sound on each corpse, and nothing stops it on deactivate or load. The loop is tracked and stopped. |
| KB17 | Tel Raloran | `mods\telraloran\levpad.lua` | A looped 2D `forcefield` sound is never stopped after a load or in-game new game. A `loaded` handler now stops it and clears the flag. |
| KB19 | Keg Drip | `mods\kegdrip\main.lua` | `refreshCell` recreates the drip activator, so its one-shot `dripKeg` sound starts again. The activator match is fixed. |
| KB23 | OAAB Grazelands | `mods\oaab\grazelands\achievements.lua` | `tes3.getGlobal()` returns nil for missing `ABtv_Ach_*` globals, and the code compares it with a number. Missing globals now fall back to player data. |
| KB29 | Dynamic Object Replacer | `mods\lib\dor\gpobjectreplacer.lua` | Reference swaps copy item data and cell state without nil checks. The copies are guarded and the swap is in `pcall`. |
| KB30 | Secrets of the Crystal City | `mods\aa22\music\main.lua` | `musicSelectTrack` reads `tes3.player.cell` before a game is loaded. It is now guarded. |
| KB31 | Buying Game | `mods\buyinggame\common.lua`, `main.lua` | Export/import checks, restocking and barter/dialogue handlers index the player cell, region, actor and reference data with no nil check. All are guarded. |
| KB32 | Companion Leveler | `mods\companionleveler\functions\common.lua` | `validCompanionCheck` reads `mobileActor.object.name` before checking that the actor exists. |
| KB33 | Imperial Stables | `mods\danae\stables\main.lua` | Resident and stable lookups index `.data`, `.object`, `.cell` and `.baseObject` without checks, and write Lua data on references that cannot hold it. |
| KB34 | Elemental Effects | `mods\elemental effects\main.lua` | Body-part and restore-health handlers index `bodyPartManager`, data and `sceneNode` without nil checks. |
| KB35 | Essential Indicators | `mods\essential indicators\main.lua` | `essentialSwitch` iterates `tes3.getPlayerCell()` without checking for a cell. |
| KB36 | Improved Global Map Markers | `mods\improved global map markers\main.lua` | Handlers read player data and cleared-cell lists unchecked, use an undefined global `typeCell`, and reset lists in `load` on the previous game's player. |
| KB37 | Lucid Disturbing Dreams | `mods\kdd\lucid-disturbing-dreams\main.lua` | Each load registers journal and `spellTick` handlers again, so they stack. `getJournalIndex` can also be nil. |
| KB38 | Morrowind Achievement Collection | `mods\mac\playerdata.lua` | The book handler concatenates a boolean into a log line. Counter handlers index player data and tables without checks. |
| KB39 | Bardic Inspiration | `mods\mer\bardicinspiration\controllers\lutecontroller.lua` | Item data copy assigns to `itemData.data`, which MWSE exposes read-only. The copy now runs only when both item data tables exist. |
| KB40 | Hidden Robe Armor | `mods\mer\hiddenrobearmor\main.lua` | The `loaded` handler compares `e.reference`, which `loaded` events do not have, so the equipment refresh never ran. |
| KB41 | Just Drop It | `mods\mer\justdropit\main.lua` | Death and activate handlers read reference data without checking `supportsLuaData`. |
| KB42 | MUSE 2.02 | `mods\music\main.lua`, `muse.lua`, `depthsnair.lua` | Jump/cell checks and music selection read `tes3.player.mobile` and the cell unchecked. Switching to an empty music folder also keeps the old playlist. |
| KB43 | Memento Mori | `mods\ossuaries of the ghostfence\calm ghosties.lua`, `lights out.lua` | Each load starts another endless calm timer and registers `simulate` again. Lights Out reads the player cell and a trigger reference unchecked. |
| KB44 | The Achievement Framework | `mods\sb_achievements\main.lua` | Progress text and the hidden-achievement group index the achievement table at slot 256 without nil checks. |
| KB45 | Onion - Layered Accessories | `mods\sb_onion\main.lua` | Equip and unequip handlers index the reference's race and Lua data without nil checks. |
| KB46 | Small QoL Improvements | `mods\spammer\qol improvements\main.lua` | Scroll equip handlers also run for NPC equips and call `equipMagic` with the NPC's item. |
| KB47 | MWSE Set Bonus | `mods\static\setbonus\conditions.lua`, `main.lua`, `static\setbonusflags\main.lua` | Condition watchers keep deleted references. `enchantedBaseId` reads `itemData.data` before item data is ready during equip. |
| KB48 | MWSE Lanterns | `mods\syanide\magiclanternlights\main.lua` | The lantern equip check indexes `npcRef.object` without checking that it is an NPC. |
| KB49 | Animated Dialogue | `mods\tauer\animated-dialogue\services\actors\actorposeblender.lua` | The pose blender blends root bones (`Bip01`, `NonAccum`, `Footsteps`), which flips the actor 180 degrees against the engine's facing when dialogue ends. |
| KB50 | Watch the Skies | `mods\tew\watch the skies\` (15 files) | Service files cache `weatherController` at load and index weather, regions and timers unchecked. Service timers start again without cancelling the last one. The sky texture timer passes its event table as `immediate`. |
| KB52 | Tamriel Data | `mods\tamrieldata\magic.lua` | The Detect Invisibility opacity pass walks file-local reference tables that are not cleared on load. Stale entries error every frame. Entries with no readable mobile are dropped. |
| KB53 | Animated Dialogue | `mods\tauer\animated-dialogue\services\particles\particlecontroller.lua` | The particle pass caches `niParticleSystemController` pointers and updates freed pointers every render frame during dialogue. It now stops on dialogue end, MenuDialog close, load, cell change and empty list. It re-resolves controllers from the live scene node and drops dead references. |
| KB54 | Keep This (2.13) | `mods\keepthis\main.lua` | The mark key walks a tile cache and reads item data the engine has freed. The cache is emptied and open menu tiles are rebuilt. |
| KR1 | AURA | `mods\tew\aura\fader.lua` | Fade timers keep a sound's reference. A reference deleted mid-fade is now treated as "not playing". |
| KR2 | Attend Me MWSE | `mods\attendmemwse\actions.lua` | `forceFollow` and `travelThen` timers read `ref.mobile` on a companion deleted meanwhile. The job now ends. |
| KR3 | Attend Me MWSE | `mods\attendmemwse\recruit.lua` | The `dismissCompanion` timer reads `ref.mobile` on a deleted companion. It now checks a safe handle first. |

### Retired and removed entries

- `KB5`, `KB28` and `KB51` are retired. The general rule `Y1` now fixes the same syntax errors:
  a newline before a call's opening parenthesis, and a missing comma between two table items.
  They remain as tests in `tests\fixtures\luafix_retired_kb.py`.
- `KB20`-`KB27` and rule `I1` were removed. Luafix does not rewrite image paths or extensions.
- `KP1`-`KP4` were removed. They did less work but fixed no bug.
- There is no `KB18`. The WBSR save-block conflict is handled at runtime by `mwsaveguard.wbsr_bard`.

## Third-party fixes outside luafix

These bugs are handled by suite hooks or by hand. No general KB rule covers them.

| Mod | Fix |
| :--- | :--- |
| Accidental Theft Protection | Suite hooks handle owned book reading, the Take button and owned doors. `mwcriminal` and `mwpluginpatches\patches\readBooksTake.lua` do the work. The mod's files are not edited. |
| Plain Paper Fix (abot) | The old mod deleted references and could crash at 50% of a save. The suite's `plainpaper.lua` and `mwcriminal` handle blank-paper pickup without deleting references. |
| Animated Dialogue | The `mwpluginpatches\patches\animatedDialogueGuard.lua` hook drops cached particle controllers and lights that have left the scene while dialogue is open. It covers builds that KB53 does not match. |
| Graphic Herbalism + Harvest Lights | Hand-repaired staging files and an override package. Fixes: missing `containerClosed` signal on harvest, picked flora reverting on load (Day 0), missing switch NIFs, and harvested flora reacting again. |
| Essential Indicators | Hand fixes: filter the prophecy warning to lethal hits from the player or a summon, with a cooldown; guard the sneak icon; move priority from `-10000` to `-9000`. KB35 covers the `getPlayerCell()` nil case. |
| Keg Drip | Early hand fixes: vector order `up * -1`, no polling in menu mode, and a configurable check interval. KB19 covers the drip activator restart. |
| Companion Leveler | Hand fix: `postCreate` callback on attribute sliders so track elements keep a usable width. |
| Character Sound Overhaul | Hand fix: sound registration lines go to `Data Files\MWSE\logs\CSO_soundData.log` instead of `MWSE.log`. |
| Syanide's Magic Lantern Lights | Hand fix: mesh path fallback for OAAB glowbug and buglamp variants. KB48 covers a different nil case. |
| Let There Be Darkness | Hand fix: return early at startup while `tes3.player` is nil. |
| Sophisticated Save System | Hand fix: clear `needToSave` before calling `tes3.saveGame`, so a blocked save cannot cause a save every frame. |
| The Achievement Framework | Hand fix: throttle the per-frame achievement check to once every 2 seconds. KB44 covers separate nil checks. |
| AURA | Hand fix: throttle the flora raycast, skip it when the player is still, and remove extra vector copies. |
| Regional Splashscreens (altvadder) | Hand fix: skip the custom splash and slideshow when virtual memory is above 3400 MB, and remove the re-entrant `updateLayout` call inside `uiActivated`. |
| The Doors of Oblivion | Not a Lua bug. The mod shipped a near-black `Tx_metal_strip_02.tga` that overrode better `.dds` textures. The file was moved to the Off folder. |
