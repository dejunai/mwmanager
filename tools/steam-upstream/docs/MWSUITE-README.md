# MW Conflict Tools Lua suite

The Lua suite is the part of Morrowind Conflict Tools that runs inside Morrowind through MWSE. It has save and exit guards, troubleshooting tools, fixes for specific mod combinations, and a few gameplay conveniences.

**Requirements:** [MWSE](https://github.com/MWSE/MWSE) must be installed. MGE XE installs it. Without MWSE, nothing in this guide runs. To check, start the game once. If **Options** has a **Mod Config** button and `MWSE.log` appears in the Morrowind folder, MWSE is working.

## Getting to the settings

- Start the game through the project's [normal setup and launch workflow](../README.md). The launch step brings the Lua suite into Data Files.
- Open **Options → Mod Config → MW Conflict Tools**. The main tabs select a module. A module with more than one page shows its own tabs below.
- Without the combined **MW Conflict Tools** menu, each module has its own entry named **MW Suite: <Name>**. Examples: MW Suite: Save Guard, MW Suite: Console, MW Suite: Companions, MW Suite: Guard & Hang Watch, MW Suite: Plugin Patches and MW Suite: Suite Fixes.
- Hover over a setting or button to read what it does. Settings save when you leave the module or close the menu. A setting that needs a restart says so. Exit Morrowind and start it again.
- Turn on the module's main switch first, then choose the changes you want. If another mod already does the same job, read the in-game description before letting both run.

Morrowind Conflict Tools started as a dialogue repair utility and has grown a lot since then, so the menu has many tabs. The sections below group them by what they are for.

## Saves, transitions and troubleshooting

- **Save Guard:** Lets quicksaves and autosaves wait for loading to settle. Set the delay in seconds. Separate switches handle stray player copies, save checks before loading, and notices about saves blocked by another mod. If Well Behaved Sound Replacers is detected, its tavern-performance save block can be relaxed separately.
- **Teleport:** Holds a move triggered by dialogue until you leave the conversation. Choose whether companions follow, whether the conversation offers only **Goodbye** while a move is pending, and whether the screen fades (slider in seconds). Doors whose interior the tools found missing are removed with their frame. If removing one would leave a hole, it is locked in place instead, and activating it says the doorway is blocked. One switch turns this off, and the doors return as their plugins made them. The **Doors** page lists the remaining doors (100 per page): the plugin that placed each one, the door, then which plugin removed its destination and why the door was left in.
- **Mouse:** Keeps the pointer within Morrowind, so the wheel does not scroll a second screen. Gameplay and menus have separate switches. The pointer is released when you leave the window.
- **Warnings:** Filters selected groups of repetitive warning messages. The general switch controls the filter. The other switches choose the groups. Turn the filter off when you need to collect those messages.
- **Guard & Watch:** Has two pages.
  - **Memory & Hang Log:** Shows or warns about memory use and can record what the game was doing. **Show memory usage on screen** displays the current amount. The low-memory warning is opt-in: turn on the warning and set its percentage. The hang watch is off until you turn it on. **Timestamp MWSE.log Lines** (off by default, needs a restart) prefixes every MWSE.log line with a time. The style is wall-clock (`[HH:MM:SS]`) or elapsed seconds (`[000042]`). This setting is for MWSE.log, not the profiler.
  - **Lua Profiler:** Times the Lua code mods run and writes reports to `Data Files/MWSE/logs/mwguard.log`. Set the report interval in seconds, the slow-handler threshold in milliseconds, and the sample rate (1 times every frame; larger numbers sample less). The profiler skips the suite's own modules, including Dialogue Trace.
- **Exit Guard:** Closes Morrowind promptly after you confirm Exit. **Save before quitting** is off by default. When on, it saves as "Exit Save (date time)" (`exitsave_<date-time>.ess`, a new file each time) before exiting. It does not save before character creation ends, when the game allows no saves. If the save fails, it asks before exiting. **Exit saves to keep** (1 to 100, default 35) deletes the oldest exit saves past that count. Other saves are never touched. **Skip confirmation** makes Exit immediate, and the Alt+F4 switch applies the fast exit to that shortcut. **Skip Renderer Shutdown on Exit** (on, recommended) keeps MGE XE's shutdown from crashing the game on the way out. **New Game** blocks a second game start in the same process. Loading another save still works.

### What to turn on when the game misbehaves

- **Memory rising:** In **Guard & Watch → Memory & Hang Log**, turn on **Show memory usage on screen**. Turn on the warning and set its percentage if you want an alert. Morrowind can use at most 4 GB of memory (2 GB without the 4GB / Large Address Aware patch). A big mod list can run out, and the warning tells you before it does.
- **Freeze or crash:** Turn on the hang watch before you reproduce the problem. The log is `Data Files/MWSE/logs/mwhangwatch.log`. It starts fresh each game launch, so copy it before retesting.
- **Audio problem:** Turn on **Include audio in the log** only when needed. Set **Sound lines per second** to 0 for audio summaries only, or raise it to capture single starts and stops.
- **Frame-time spikes:** Turn on the Lua profiler and restart. Reports go to `Data Files/MWSE/logs/mwguard.log`.

## World, dialogue and sound repairs

- **Floating Items:** Lowers loose things onto nearby surfaces. The sliders set the tolerated gap, the maximum drop, and the distance that counts as wall-mounted, in game units. Carryable lights have a separate switch (off by default). Use **Moved / Never move** to exempt items. The hide hotkey hides an object by hand. On the **Hidden Objects** page, click an entry to bring it back, or click again to hide it again. After a restart, that list starts empty.
- **Doubled Objects:** Uses the tools' overlap results to hide overlapping copies. After rebuilding the results, reload them to refresh the current area. Turning the fix off restores hidden copies as you revisit areas. **Move clipping items aside** shifts a loose item that clips into another mod's object. It never hides the item. The **Clipping Items List** tab lists those items. The **Doubled Objects List** does not repeat them.
- **Stranded Objects:** Uses the tools' results for objects and actors left outside a rebuilt interior. Moving useful objects and hiding stranded scenery have separate switches. Reload the results to apply changes to the current room. The **Listed Objects** tab lists objects by plugin and interior, 100 per page, read when the page opens. Each entry says whether it will be brought in, hidden, or left where it is.
- **Performers:** Lets one bard or musician perform per building. You can pause the animation during conversation, set the wait before playing resumes, and choose a performer again in the current building. The **Listed Performers** tab shows places with more than one performer, grouped by place, with the plugin that placed them. It is read when the page opens. Places with one performer are not shown. In a place with several, the game picks one at random for that playthrough, and the same one performs on every visit.
- **Dialogue Loops:** Can check dialogue at startup when the load order changes, and can stop loops during conversations. Separate controls let a line through to break a loop, skip a **Choice** response that comes up three times in a row, and trace every chosen reply. Clearing the last check asks for a new scan on the next launch.
- **Dialogue Trace:** A read-only trace of which reply the game picks for each topic or choice button, and why the other replies were passed over. Off by default. Turning it on needs no restart. Separate switches add every lookup (voice, service, script), routine topic population (thousands of lines), and lookups other Lua mods make. Output: `Data Files/MWSE/logs/mwdialogtrace.log`, new each launch.
- **Sound Guard:** Stops repeated object sounds from stacking up. Loop gap is in seconds. The runaway count sets when a loop is reported. The rate setting caps rapid repeats of short sounds. Actor-loop monitoring logs repeats on actors for diagnosis. After a load inside an inn, the tavern ambience loop that plays on you is not started a second time.
- **Script Repairs:** Lists the script repairs built by `--scriptfix`, in three tabs: **Sound Fix** (sounds restarted every frame), **Recursion Loop: Add/Remove Item** (scripts that named their own object in AddItem/RemoveItem), and **Conditionals** (the report `--scriptfix` writes: **Fixed**, **Reported** for an `elseif` after an `endif`, and **Left as is**). The page reads when opened. Use **Previous** and **Next** to browse, 100 entries per page. If a tab is empty, there is no repair list to show. If the Conditionals list is missing, run `mwdialog_check --fix`.

## Console and gameplay

- **Console:** Adds console commands and completion, a selection-details panel, and a magic-effect inspector. **Settings** controls what is available, when suggestions appear, and which key opens the selection details. **Commands** lists every command under the mod that adds it, sorted by mod and then by command, 100 per page. **Developer** controls saved Lua commands, their safety limits, and their instruction limit. **Remove my active magic effects** acts at once in a loaded game. User snippets stay grayed out until user script commands are turned on. A snippet can have a key (set it when you save it, or later under **Snippet keys**). It runs in a loaded game, never while you type or in a menu. While the console is open and completion is on, a game action bound to Tab does not run, so Tab completes without toggling the HUD or menus.
- **Quick Keys:** Pressing the quick key for an item you already equipped can take it off. A second switch can restore the item you equipped before it, such as the shield you held before a two-handed weapon.
- **Custom Classes:** Saves classes you make through **Create Class**. When you start another character, your saved classes appear at the bottom of the class list. The race, sex, face, hair, name and birthsign of your last character are picked again for a new one.
- **Crime & Locks:** Controls sneak-to-steal behavior (hold the **Steal standing** key, K by default, to take something owned without sneaking), faction goods that plugins left without a rank, reading owned books and plain paper, sneak detection, and locked-door rules. **Never locked inside** still leaves an exit locked when its lock needs a key or the door has its own script. With Essential Indicators and **Tint the crosshair on locked things**, a locked door or container that is a crime to open uses the same red as stealing. A lock that is not a crime stays white, including one you have the key for, even if it is owned. The inspector shows who can see you. The companion detection list and the object **Blacklist** have different jobs. Look at a door or container and press the **Blacklist** key (Shift+K by default) to exempt it. On the **Blacklist** page, click an entry to restore normal handling; click again to put it back. Each entry ends with its key in brackets, such as `Door (Balmora) [ref:balmora|door_a|1,2]`, so two doors with the same name stay two entries. The list on the right only shows entries taken off this session. Only doors and containers can go on the Blacklist. Anything else is removed at start. The **Detection Plugins** page lists plugins whose creatures do not spot you sneaking while they are not fighting you and their Fight is at most the cap on Settings (default 70, from 30 to 100). That list needs **Ignore detections from followers and listed actors**.
- **Companions:** Controls when followers catch up, share movement abilities, join fights, and recover after a killing blow. A knocked-out companion stays down until the fight ends. **Warp Now** (Following page) brings every companion following you who is too far away or in another cell, including a knocked-out one. Companions are kept on a roster in the save. An NPC near you with `companion` set to 1 joins it, and leaves when it dies, is disabled, or its `companion` is set to 0. Warp Now and catch-up warps use the roster and only bring a companion that has followed you, so one left in an unloaded cell is still found. A companion told to wait is not brought until it follows again. It counts as waiting after 10 seconds of not following, or at once if you leave its cell while it is not following. **Excluded Plugins** excludes creatures from selected plugins. **Blacklist** excludes specific actors. **Whitelist** takes precedence for listed actors who are actually following you. **Show what companions wear in their inventory** (Following page, off by default) gives worn items in Companion Share the equipped frame your own inventory uses, and an armor tooltip there uses the companion's Armor skill rating. **Companions back off from fights that go nowhere** (Companion Aggression page, on by default) stops a follower starting a fight with something far above them, or one they started three times in 10 seconds without a hit either way, for 30 seconds. It also mutes their repeated combat lines during that time. A hit ends the pause at once, and Attend Me orders always go through. Check the options you already use in Smart Companions or Attend Me before turning on similar features.

## Compatibility patches

Open **Patches** and turn on its main switch. Each patch heading names the mod it works with and says whether that mod was detected. A patch runs only when its mod is detected; without the mod it does nothing. Existing choices are saved. On the **Quests**, **Startup**, **Interface**, **Gameplay** and **Performance** pages, a row of tabs along the top shows one mod at a time, in alphabetical order. Fixes not tied to one mod are under **Suite Fixes**. A mod that is not installed keeps its tab. Typo Fixes has its own **Typos** page after Quests. Restart Morrowind after you change a patch setting.

- **Quests:** Changes to dialogue, quest timing, rewards and starting gear. Includes:
  - Friends & Frens: Jiub Delayer, Dialogue, Every Cliff Racer Counts, and Jiub Joined Journal.
  - The Lost Heir: Delayer.
  - Guild of Vampire Hunters: Kill Merta.
  - Shipyards of Vvardenfell: Thelas Tomb Door.
  - Trainer Log: Auto-Unlock Topics.
  - Seyda Neen Coast Guard: Contraband.
  - Clean Tales of Seyda Neen: Dazagh. When Clean Tales of Seyda Neen is detected, den_dazagh is disabled out of your sight once the russula quest is finished.
  - Personal Effects: Census and Excise.
  - Ahead of the Classes: Starting Gear.
  - Ruins'n'Relics: Old Journal.
  - Quests for Clans and Vampire Legends: Semperio's Hello.
  - **Typo Fixes (all plugins):** Corrects misspellings in dialogue and journal text as the game shows them, including the journal book and Smart Journal's hover text. The suite's list is `Data Files/MWSE/mods/mwsuite/mwpluginpatches/typos.txt` (replaced on update). Add your own to `Data Files/MWSE/config/mwpluginpatches_typos.txt`, one per line: `plugin | topic | wrong text | right text`. A fix only changes a line that still comes from that plugin and still holds the wrong text. The **Known Typos** page lists every fix (the suite's and yours) by mod and topic, 100 per page: the wrong text, then the replacement, with *(yours)* or *[Not detected]* marks. It reads when opened.
- **Startup:** Answers startup questions for supported mods and handles selected startup messages:
  - Morrowind Comes Alive: AutoStartup.
  - Ebonheart Underworks: AutoStartup.
  - Mabrigash Distribution: Popup Suppression.
  - Watch the Skies: Missing Metadata.
  - Party Alchemy: Module Message.
- **Interface:** Dialogue display, indicators, menus and console output related to supported mods. Includes:
  - Privileges & Services: Guard & Topic Fixes.
  - UI Expansion: Dialogue Topic Colours, Ingredient Search, and Damaged Stats in Tooltips.
  - Visible Alchemy: Refresh Chance.
  - Book Worm: Read Books Go Straight to the Inventory (off unless Book Worm is installed).
  - Essential Indicators: Prophecy Warning.
  - Companion Leveler: Innate Abilities and Powers.
  - Skyrim Style Quest Notifications: Missing Icons.
  - Seph's Enemy Bars: Knocked-Out Companions Show 1 Health.
  - Etheral Ghosts: Ghosts Turn Solid at Low Health. When Etheral Ghosts is detected, a ghost stays ethereal in combat and turns solid below 15% of its health (a setting) and when it dies, so its body does not sink through a wall.
  - Keep This: Marked Sales.
  - Mechanics Remastered: Map Fast Travel.
  - Improved Global Map Markers: Fast Travel from Icons.
  - Voices of Vvardenfell: Console.
- **Gameplay:** Interaction fixes for supported mods. Includes:
  - YARR: Ysmir Combat Shield Fix.
  - Diseases Restored: Creature Bonus Once.
  - Morrowind Comes Alive: Bar Sitters.
  - Graphic Herbalism: Respawn Delay and Plant Lights Dim as You Pick.
  - ST Alchemy: Moss and Webs Always Become Ingredients.
  - Glow in the Dahrk: Window Lights.
  - Let There Be Darkness: Rebuilt Interiors.
  - Store Entrance Chimes: Exit Ring.
  - AFFresh: Warehouse Shipping Log.
  - Immersive Travel: Saving While Travelling, Service Refusal, Safe Trips, and No Corpses as Passengers.
  - Animated Dialogue: Blocked Close-Up.
  - Quests for Clans and Vampire Legends: Fake Gold Coin fix.
  - Enchanting Realism: No Paralysis From Enchanters.
  - Robe-n-Hood: Keep Given Helmets and Leaves Companions Alone.
  - NPC Birthsigns: Script Instance Guard.
  - Hidden Robe Armor: All Pauldron Parts.
  - More QuickLoot: Empty Scripted Corpses.
  - Abot's Water Life: Fishing Rod. It runs only when Abot's Water Life is detected: a fishing pole you get becomes Abot's fishing rod, the only item its fish react to. You carry one rod at most.
  - Intruder: Keyholders Are Welcome.
  - Animated Containers: MWCA Interop.
  - HUD Companion Health Bar: Same Blacklist as mwcompanions.
  - Bardic Inspiration: Musical Instruments.
  - Buying Game: Contraband Marked While Bartering. When Buying Game is detected, each item in your inventory that this merchant would report as contraband gets a small red mark while you barter.
- **Performance:** Cuts repeated checks or lookups in supported mods:
  - Keg Drip: Refresh Cadence.
  - Magican't: Menu Pause.
  - Attend Me: Fewer Eye Rays and Recruit Label rate.
  - MWSE Containers Extended: Linked Containers.
- **Musical Instruments:** Choose which items Bardic Inspiration can play when its instrument patch is on. Click an item to move it between the lists.

For automatic startup answers, set your choices before the target mod initializes in that save. Changing answers later may leave the save's existing setup in place.

## Suite fixes

These fixes apply to any load order. They are not tied to one mod. Open **Suite Fixes** (or **MW Suite: Suite Fixes**). They follow the same main switch as **Patches**. Restart Morrowind after changing a setting.

- **Gameplay:**
  - **Stuck Creatures:** A creature that drifts into the ceiling or off the floor is moved to the nearest clear path grid point of its cell. A second flag disables it instead of deleting it. Checked when a creature appears, on cell change, and once a second only while a creature is in combat. Fliers, swimmers, levitating creatures, companions, essential creatures and creatures placed in the ceiling by their plugin are left alone. Each action writes one line to mwsuite.log.
  - **Seated NPCs: Onto a Free Seat:** Moves an NPC sitting on thin air onto the nearest free seat.
  - **Scripted Items: Stack in Inventory:** Carried items whose script keeps no variables can stack. Items with a soul, wear, charge or other data, or a script with variables, are left alone.
  - **Potion Drinking Sound:** Drinking a potion plays a gulp instead of the glass clink used when you pick up the bottle.
  - **Empty Merchant Barter:** Hides Barter when the speaker has no barter gold and nothing the engine would currently sell. A merchant with gold but no stock, or stock but no gold, still offers Barter.
  - **Item Transfers: Guard General Unequip Listeners:** When an item an actor wears is taken, removed or added by a transfer, the unequip event no longer carries item data that has already been moved or freed, so a mod that reads it (Static Set Bonus, for one) cannot crash the game.
- **Quests:**
  - **Quest Tidy (all quest plugins):** A topic that only one quest teaches stops being offered once that quest is finished. A started quest that only named people can finish is left off the journal's quest lists while all of them are dead, deleted or disabled by another plugin. It is listed again if one comes back. The lists come from the file `--fix` writes.
- **Interface:**
  - **Shrines: Cancel and Blessing Tooltips:** Every shrine's blessing box gets a Cancel button when it has none. Hovering a blessing shows the spell it grants, read from the shrine script's Cast or AddSpell, or from the button's name.

## If something goes wrong

- Turn off the module or patch you suspect with its switch, and restart Morrowind.
- The logs are `MWSE.log` in the Morrowind folder and `Data Files/MWSE/logs/mwsuite.log`. Starting the game again overwrites `MWSE.log`, so copy it first.
- To report it, type `vortex_tidy.bat --pack-report` in the `conflict-tools` folder. It packs the logs into one zip in `conflict-tools\reports\`, with your folder names and Windows user name removed. It changes nothing in your game. Open an issue on the GitHub page and attach the zip.
