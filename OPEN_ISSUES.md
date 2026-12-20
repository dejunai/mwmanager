# Open issues — mock FOMOD option selector

Findings from a read of `mock_fomod.py` and the MWManager docs.
These are not confirmed by tests or by running the app.
Reviewed after the 0.100.2-beta integration. The findings below retain their original descriptions for reference; each review outcome describes the current state. The selector changes have isolated regression coverage; live GUI interaction still needs a playtest.

## 1. Two "00" folders that are alternatives are all installed
- **Status:** addressed
- **Review outcome:** Explicit alternative 00 folders now share a required single-choice group. Ordinary core 00 folders retain their automatic handling.
- **Where:** `mock_fomod.py` line 1690 (`_discover`), line 3450 (`_show_selector`)
- **What happens:** A package with two `00` folders and a readme that says "choose one" is marked optional by `_discover`. The window still takes the `is_bain and number == 0` branch. That branch selects every item and shows "✓ … (required)". Both folders install.
- **Suggested fix:** Skip items with `always_optional` in that branch. Give those records `selection_type = "SelectExactlyOne"` and `group_key = "bain:00"`. Then the window shows a radio group.

## 2. A FOMOD that fails to parse skips the whole mod
- **Status:** addressed with limitation
- **Review outcome:** Malformed, oversized or DTD-bearing configurations now stop with the package name and parse error through the existing option-cancellation path. Automatic folder fallback was deferred because it could install mutually exclusive or unsupported assets; the DTD restriction remains.
- **Where:** `mock_fomod.py` line 451 (`parse_fomod_config`), line 4623 (`process_staging`)
- **What happens:** A DOCTYPE, a file over 5 MB, or bad XML makes `_discover_fomod` return no options. `process_staging` prints one log line and skips the package. The mod is not installed. The user sees nothing in the GUI.
- **Suggested fix:** Fall back to folder-based discovery (`_discover`) when FOMOD parsing fails. Show a clear message in the GUI. Refuse only `<!ENTITY`, not every `<!DOCTYPE`, because ElementTree does not load external entities.

## 3. FOMOD packages lose their readme text
- **Status:** addressed
- **Review outcome:** Read package-root documents and FOMOD-directory documents without recursively scanning option assets.
- **Where:** `mock_fomod.py` line 603 (`_discover_fomod`)
- **What happens:** `shared_docs` reads only `Docs` and `docs`. It does not read the package root, unlike `_discover`. Also, `_read_docs([config.parent])` always returns empty because `fomod` is in `support_dirs`. Most FOMOD packages put `Readme.txt` at the root or inside `fomod`. The option window then shows "No relevant option-specific documentation found."
- **Suggested fix:** Read `mod_dir` root too, with `fomod`, `extras`, and `off` skipped. Allow docs inside `fomod` when they are not `ModuleConfig.xml`.

## 4. "Missing masters" text contradicts what happens
- **Status:** addressed
- **Review outcome:** Details explain that missing-master options wait. Apply lists affected option labels and master names, and asks whether to continue. Friendly Nexus names for every missing plugin remain unavailable.
- **Where:** `mock_fomod.py` line 3327 (`show`), line 3600 (`accept`)
- **What happens:** The detail pane says "This option may be deployed, but Morrowind may refuse to load it". In fact, `held_options` holds the option, so it is not deployed. The Apply warning lists raw names like `epic plants.esp` or `X (mod)`. It has only an OK button, so the user cannot go back and untick the option.
- **Suggested fix:** Change the detail text to "This option waits until that mod is installed." Show the option label and a friendly mod name in the warning. Ask "Continue and hold these options?" with Yes/No. On No, keep the window open.

## 5. A folder "choose one" group can be left empty with no warning
- **Status:** addressed
- **Review outcome:** The saved-answer validator, selector and Apply use the same inferred group rule. Empty required groups are reviewed again.
- **Where:** `mock_fomod.py` line 3616 (`accept`)
- **What happens:** Folder-based records do not set `selection_type`. The window treats a same-numbered group as `SelectExactlyOne`, but `accept` reads `items[0].get("selection_type", "")`, which is empty. If the group has no default, the radio value is `-1`. The user clicks Apply and nothing from that group installs, with no warning.
- **Suggested fix:** Use the same default as the window: `"SelectExactlyOne" if len(items) > 1 else "SelectAny"`. Or set `selection_type` on the records in `_discover`.

## 6. A FOMOD "choose one" group starts with nothing selected
- **Status:** addressed
- **Review outcome:** A required single-choice group defaults to recommended/compatible choices, or the first available option.
- **Where:** `mock_fomod.py` line 3480 (`variable = tk.IntVar(value=defaults[0] if defaults else -1)`)
- **What happens:** A `SelectExactlyOne` group with no Recommended option and no compatible target has no default. The user must pick one, or Apply shows a warning. A lay modder may not know why Apply is blocked.
- **Suggested fix:** For `SelectExactlyOne`, preselect the recommended option, else the first option. Keep `-1` only for `SelectAtMostOne`.

## 7. "Requires X" text can hold an option for a tool or a wrong name
- **Status:** partially addressed
- **Review outcome:** Common installation tools are excluded from inferred requirements. Showing every source sentence and allowing an explicit per-option override of a false inferred dependency remain open.
- **Where:** `mock_fomod.py` line 1210 (`_NOT_MODS`), line 1367 (`_text_needed_mods`)
- **What happens:** Any capitalised phrase after "requires", "needs", or "if you use" becomes a needed mod. Tools such as "Morrowind Code Patch", "MGE", "Wrye Mash", or "Vortex" are not in `_NOT_MODS`. A false match puts the option on hold and starts a download search for a mod that does not exist. The user sees the option not install and a "waits on …" line.
- **Suggested fix:** Add common tool names to `_NOT_MODS`. Show the source sentence in the detail pane so the user can see why the option is held. Let the user untick the hold or mark the need as wrong.

## 8. "Open Folder" opens the wrong folder for FOMOD options
- **Status:** partially addressed
- **Review outcome:** FOMOD Open Folder leads to the package root. Companion downloads have no extracted option directory until chosen; inspecting the companion after extraction remains open.
- **Where:** `mock_fomod.py` line 2798 (`_inspect_folder`)
- **What happens:** For FOMOD records, `path` is the `fomod` folder. "Open Folder" opens `fomod`, not the files the option installs. For companion records, `path` is `None`, so the button shows an error.
- **Suggested fix:** For FOMOD records, open `mod_dir` or the folder that holds the option's payload files. For companion records, open the extracted companion folder.

## 9. The window opens and closes the Nexus browser by itself
- **Status:** addressed
- **Review outcome:** Description searches are explicit and closing the selector leaves the Nexus browser open.
- **Where:** `mock_fomod.py` line 3363 (`show`), line 3674 (`_close_nexus_browser_after_dialog`)
- **What happens:** On first view of an option with no description, the window starts a hidden Nexus page read. On close, it closes the Nexus browser, even if the user opened it to read the page.
- **Suggested fix:** Start the page read only when the user clicks the button. Close only a browser that MWManager opened itself, or leave it open.

## 10. Renamed FOMOD files go to the wrong path
- **Status:** addressed
- **Review outcome:** Treat a file destination with a filename extension as the destination file, preserving its new name. An explicit trailing separator still denotes a directory.
- **Where:** `mock_fomod.py` line 411 (`_fomod_payload`)
- **What happens:** The code strips the last destination part only when it equals the source file name. For `<file source="a.nif" destination="Meshes\b.nif">`, it builds `Meshes/b.nif/a.nif`. The file installs in a folder with the file name.
- **Suggested fix:** If the destination's last part has a file extension, treat the whole destination as the file path. Otherwise treat it as a folder.

## 11. Missing FOMOD source files are silent
- **Status:** addressed with limitation
- **Review outcome:** Missing required files stop the installer; optional choices show and log missing sources and require confirmation, and saved choices with missing sources reopen. Conditional missing sources are logged during application; showing them before Apply remains open.
- **Where:** `mock_fomod.py` `_fomod_payload`
- **What happens:** A source file or folder named by the FOMOD that does not exist is skipped with no note. The option installs less than the user expects.
- **Suggested fix:** Count missing sources. Add a badge or note: "N files named by this FOMOD were not found."

## 12. Preview images can freeze the window
- **Status:** open
- **Review outcome:** The existing thumbnail conversion cache avoids repeated conversions, but a cold ffmpeg conversion can still block Tk. Moving decode/conversion work to the background needs a dedicated preview-lifetime change.
- **Where:** `mock_fomod.py` `_load_fomod_preview`
- **What happens:** JPEG images run ffmpeg on the UI thread, with a timeout of up to 30 s. The window stops responding while it runs.
- **Suggested fix:** Convert images in the background or cache the result.

## 13. Jargon in the detail pane
- **Status:** addressed
- **Review outcome:** Simplified detail labels and removed the internal FOMOD choice-type line.
- **Where:** `mock_fomod.py` `show`
- **What happens:** The detail pane shows "FOMOD choice type", "Compatibility plugins", "Plugin grouping", and "Suggested option description". These words are not clear to a lay modder.
- **Suggested fix:** Use plain words or hide these lines.

## 14. "Select all" includes optional utility items
- **Status:** addressed
- **Review outcome:** SelectAll required groups exclude informational utilities; interactive select-all already filtered them.
- **Where:** `mock_fomod.py` `_show_selector` (`select_all` branch)
- **What happens:** The `select_all` branch adds every item in the group to `selected`, including items with `informational_utility`.
- **Suggested fix:** Skip items with `informational_utility` in that branch.

## 15. A one-option "choose one" group shows a checkbox
- **Status:** addressed
- **Review outcome:** Exclusive groups with one option now use the same radio control and required-choice default as multi-option groups.
- **Where:** `mock_fomod.py` `_show_selector` (`exclusive and len(items) > 1` branch)
- **What happens:** A `SelectExactlyOne` group with one option falls to the checkbox branch. The user can clear the checkbox, then Apply shows a warning.
- **Suggested fix:** Show a locked row or a radio, not a checkbox the user can clear.
