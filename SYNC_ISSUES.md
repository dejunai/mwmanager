# Sync issues — incoming Conflict Tools changes

This doc lists what MWManager must adapt for when it syncs the upstream tools.
Incoming range: Conflict Tools `db4c9de` to `f345507`.
MWManager is still at `db4c9de`. Nothing is synced yet.
I read the upstream diff and the MWManager layers. I did not run the sync or the tests.
Reviewed against the integrated 0.100.2-beta layers. A separate 0.100.3-beta vendor sync appeared during the review; these findings concern MWManager-owned code. Original suggested changes are retained for reference.

## 1. New upstream modules must be copied and loaded
- **Status:** addressed previously
- **Review outcome:** All three modules and matching manifests were synced in 0.100.2-beta. The shared-copy hash checks cover the active files.
- **What changes upstream:** New files `mwdialog_cellfix.py`, `mwdialog_assetjournal.py`, and `mwdialog_dummies.py`. Changed files include `mwdialog_check.py`, `vortex_tidy.py`, `mwdialog_masters.py`, `mwdialog_records.py`, `mwdialog_patchfile.py`, `mwdialog_multipatch.py`, `mwdialog_redundant.py`, `mwdialog_scriptfix.py`, and `mwdialog_luafix.py`.
- **What MWManager must adapt:** `sync.py` copies the files into the project root and `tools/steam-upstream/`. `mwmanager_upstream.upstream_modules()` and `propagate()` already include any module whose name starts with `mwdialog_`. `tests/test_game_writes.py` checks the copies are byte-identical. `COPY_MANIFEST.json` and `UPSTREAM.json` must be refreshed by the sync.
- **Suggested change:** Run `python sync.py "G:/projects/mwmanager" --dry-run` first. Then sync. Check that the three new modules are in the root and in `tools/steam-upstream/`.

## 2. `--remove-unused-masters` is missing from MWManager's CLI
- **Status:** addressed previously
- **Review outcome:** The CLI dispatches --remove-unused-masters before cleaning and supports preview.
- **Where:** `mwmanager_overrides.py` `_main` parser and dispatch. Upstream `mwdialog_check.py` lines 10359 and 10816.
- **What changes upstream:** A new switch `--remove-unused-masters`. It runs before `--clean`. After it changes plugins, upstream calls `resolve(args, Report())` again. It asks before changing unless `--yes` or `IN_FULL` is set. `--dry-run` only reports.
- **What MWManager must adapt:** MWManager's `_main` has its own parser and dispatch. It does not know this switch. Add the argument to the `tc` group. Add the dispatch before `if args.clean:` with the same `resolve` call. Update the `--full` help text.
- **Suggested change:** Copy the upstream argument and dispatch block into `mwmanager_overrides.py`. Test `--remove-unused-masters`, `--remove-unused-masters --dry-run`, and `--remove-unused-masters --yes`.

## 3. `run_full` is missing the "remove unused masters" step
- **Status:** addressed previously
- **Review outcome:** The first phase runs removal after setting aside the old Multipatch.
- **Where:** `mwmanager_overrides.py` `run_full` step list. Upstream `mwdialog_check.py` `full_steps` line 9775.
- **What changes upstream:** `--full` now has a step `("remove unused masters", ["--remove-unused-masters"])` after `multipatch_aside` and before `--clean --fix --asset-check`.
- **What MWManager must adapt:** MWManager's `run_full` has its own step list. It will not run the new step until the step is added. `mwmanager_workflow.py` already handles any `# --full step` title, so the GUI needs no change for the title.
- **Suggested change:** Add the step in the same position in `run_full`. Or make `run_full` use upstream `full_steps` so the lists cannot drift.

## 4. `run_full` second phase differs from upstream
- **Status:** addressed
- **Review outcome:** Added the cross-cell switches and mutual exclusion. --all enables cross-cell moves; the merged full phase now sorts, cleans, sorts without follow-ups, then fixes and builds Multipatch. A live game save/load check is still needed.
- **Where:** `mwmanager_overrides.py` `run_full` second phase, `_main` `if args.all:` block, and parser.
- **What changes upstream:** Upstream `full_steps` second phase is now `--auto-merge`, `--sort --no-follow-up`, `--clean`, `--sort --no-follow-up`, then `--fix --multipatch --cross-cell-moves`. Upstream `INCLUDES["--all"]` includes `--cross-cell-moves`.
- **What MWManager must adapt:** MWManager's second phase is `--all` then `--sort`. MWManager's `--all` block sets only `clean`, `fix`, and `multipatch`. MWManager's `_main` has no `--cross-cell-moves` argument at all. So MWManager's `--full` and `--all` do not pass `--cross-cell-moves`. Also, `--sort` without `--no-follow-up` can run the follow-up fix twice.
- **Suggested change:** Add `--cross-cell-moves` (and check `--cross-cell-unmove`) to the `_main` parser. Set `args.cross_cell_moves = True` in the `--all` block. Change the second phase to the upstream steps. Check `FULL_FINAL_PASS`: MWManager sets it for the first `--fix` on purpose so the ESM repairs exist before the check. Keep that behavior if the new steps still need it.

## 5. New state files write into the game folder
- **Status:** addressed
- **Review outcome:** Cell conflicts and copies-removed reports route to MWManager outputs, including after composition.
- **Where:** `mwmanager_state.py` `state_names`. Upstream `mwdialog_cellfix.py` lines 771 and 2400.
- **What changes upstream:** `mwdialog_cellfix.py` writes `CELL_CONFLICTS_FILE` (`mwdialog_cell_conflicts.txt`) and `COPIES_REMOVED_FILE` (`mwdialog_copies_removed.txt`) through `MP.state_path(game_dir, ...)`. In MWManager, `game_dir` is the game folder, so these files land in the game folder. `CELL_CONFLICTS_FILE` is new. `COPIES_REMOVED_FILE` existed before but was never redirected.
- **What MWManager must adapt:** Add both names to `state_names` with paths under `outputs`, for example `mwmanager_cell_conflicts.txt` and `mwmanager_copies_removed.txt`. `NEW_CONFLICTS_FILE` is already redirected. Check that `propagate()` updates the copies in `mwdialog_cellfix`.
- **Suggested change:** Add the two names to `state_names`. Test that a `--cell-conflicts` run and a `--fix` run write nothing new into the game folder.

## 6. Cell conflicts and Cell Fixes moved to `mwdialog_cellfix.py`
- **Status:** verified
- **Review outcome:** The composed cellfix backup function is the scanner override. Cellfix host calls continue through the composed scanner.
- **Where:** `mwmanager_overrides.py` overrides for `conflict_rule_backup_path`, `conflict_choice`, `move_conflict_plugins`, `rollback_conflict_moves`, `write_missing_door_data`, `write_collide_data`, `write_quest_data`, `write_stranded_data`, `cell_conflicts_interactive`, and related names.
- **What changes upstream:** `mwdialog_check.py` imports these names from `mwdialog_cellfix.py` and calls `_CF.bind(sys.modules[__name__])`. `mwdialog_cellfix.py` calls some names through `_host()` and some directly.
- **What MWManager must adapt:** `propagate()` should replace the same function objects in `mwdialog_cellfix` because `mwdialog_check` imports them. Verify this. Check that direct calls in `mwdialog_cellfix` (`conflict_rule_backup_path`, `rollback_conflict_moves`) use MWManager's versions. Check that `_host()` calls (`conflict_choice`, `move_conflict_plugins`, `write_*`, `run_cell_conflicts`) use the composed `mwdialog_check`.
- **Suggested change:** Run `tests/test_layer_report.py`. Add a small test that `mwdialog_cellfix.conflict_rule_backup_path` is MWManager's function after `compose()`.

## 7. Writes from `mwdialog_masters` and `mwdialog_patchfile` must go through MWManager's journal
- **Status:** verified
- **Review outcome:** The masters and patchfile plugin writers are identical to the composed journaling writer; backup root routing is already in the state layer. Full live rollback covered the preceding install.
- **Where:** `mwmanager_overrides.py` `write_plugin_bytes`. Upstream `mwdialog_masters.py` `write_inplace` and `mwdialog_patchfile.py` `apply_item_fixes`.
- **What changes upstream:** `mwdialog_masters.write_inplace` and `mwdialog_patchfile.apply_item_fixes` call `write_plugin_bytes`. `mwdialog_masters` imports it from `mwdialog_patchfile`, which imports it from `mwdialog_tes3`.
- **What MWManager must adapt:** MWManager's `write_plugin_bytes` wrapper journals every plugin write. `propagate()` should replace the imported function in `mwdialog_tes3`, `mwdialog_patchfile`, and `mwdialog_masters` because they hold the same function object. Verify this. Also check that `.bak` files from `write_inplace` go to MWManager's backup folder through `mwdialog_backup.ROOT`.
- **Suggested change:** Add a test that removes an unused master and checks the journal and backup path. Check that the `.esp` date is kept.

## 8. Empty-cell cleaning and ESM patch CELL DELE records
- **Status:** verified in code
- **Review outcome:** MWManager calls the shared clean/fix implementation and generated patch writers. Dedicated upstream empty-cell tests cover record behavior; runtime behavior awaits the next install.
- **Where:** `mwmanager_overrides.py` `_main` (`run_clean`, `apply_item_fixes`), `mwmanager_state.py` `write_generated`, `mwmanager_overrides.py` `full_check` and `activate_generated_patches`.
- **What changes upstream:** `--clean` now deletes empty CELL records in `.esp` files. `--fix` deletes empty cells in third-party masters through `mwdialog_check - ESM fixes.esp` using a CELL record with `NAME`, `DATA`, and `DELE`. Official masters are skipped.
- **What MWManager must adapt:** MWManager calls upstream `run_clean` and `apply_item_fixes`, so it gets the new behavior. Check that the ESM patch writer and the full check accept the new CELL DELE record. Check that `full_reset` and `--restore-all` still behave as expected with the new `.bak` files.
- **Suggested change:** Run the new upstream tests `tests/test_clean_empty_cells.py` and `tests/test_esm_empty_cells.py` in the combined suite. Check that the ESM patch loads after the core masters.

## 9. `World.load_plugin` now tracks empty master cells
- **Status:** verified in code
- **Review outcome:** World inherits load_plugin without an override; its existing subclass uses the new master-empty-cell tracking.
- **Where:** `mwmanager_overrides.py` `class World`. Upstream `mwdialog_check.py` lines 638, 672, 716, 2441, and 3011.
- **What changes upstream:** `World.load_plugin` fills `master_empty_cells`. `_check_empty_master_cells` reports them. `mwdialog_records` adds `cell_owner_keys` and `empty_cell`.
- **What MWManager must adapt:** MWManager's `World` subclass does not override `load_plugin`, so it inherits the new code. Upstream did not change `_check_info`, `_check_script_assets`, or `_stand_in`, so the MWManager overrides should still match.
- **Suggested change:** Run `tests/test_esm_empty_cells.py` and `tests/test_unused_masters.py`. Check that MWManager's `World` subclass still composes without errors.

## 10. Multipatch summons persistence
- **Status:** verified in code
- **Review outcome:** The shared Multipatch builder is used; the summon persistence tests exercise its record behavior. Save/load in game remains untested.
- **Where:** `mwmanager_overrides.py` `activate_generated_patches`, `major_master_patch_records`, `full_check`.
- **What changes upstream:** `mwdialog_multipatch.py` adds `SUMMONED_CREATURES`, `HDR_PERSISTENT`, and `summon_persist_fixes` so summoned creatures persist in saves.
- **What MWManager must adapt:** MWManager does not override the Multipatch builder. Check that the new Multipatch records pass through `write_patch`, `write_plugin_bytes`, and the full check.
- **Suggested change:** Run `tests/test_multipatch_summons.py` in the combined suite.

## 11. Tidy asset journal and dummy builders moved to new modules
- **Status:** addressed
- **Review outcome:** Use upstream AssetJournal for audited repairs, avoid duplicate legacy operations, and route asset undo records through preflight and the upstream restore logic. Existing legacy records remain readable. Targeted per-package undo regression added.
- **Where:** `mwmanager_tidy_ext.py` overrides `undo`, `apply`, `assets_apply`, `assets_check`, `plan_mod`, `review`, `run_plan`, `texture_index`, `lua_apply`, `lua_check`, and `apply_main`. Upstream `vortex_tidy.py` lines 2806 and 3017.
- **What changes upstream:** Asset journal and undo code moved to `mwdialog_assetjournal.py`. Dummy builders and core lookups moved to `mwdialog_dummies.py`. Both modules bind to `vortex_tidy` with `bind()` and call `_host()` for settings. New upstream `vortex_tidy.py` no longer defines `OUTPUT_DIR`, `STAGING`, `DATA_FILES_PLAN`, or `TIDY_BACKUP_CACHE`.
- **What MWManager must adapt:** `compose_tidy()` sets `tidy_state_names()` into `vortex_tidy` before the layer runs, so those four names still exist and the layer report should still match. Verify. Check that `mwdialog_assetjournal` and `mwdialog_dummies` get MWManager's `JOURNAL`, `HERE`, `AUDIT_ROOT`, and `PLAN`. Check `mwmanager_tidy_ext.undo`: it handles `restore`, `generated`, `link`, and other ops, but it does not call `mwdialog_assetjournal._asset_undo` for `asset`, `asset_after`, `asset_created`, `asset_mkdir`, `asset_unbacked`, or `asset_lp_record` ops. Those ops may fall through to `op["dst"]` and fail. Adapt `undo` to call `_asset_undo` or `_asset_undo_plan` for asset ops.
- **Suggested change:** Run the combined suite. Add a test that `undo` handles an `asset` journal op. Check `assets_apply` journal ops against the new `AssetJournal` format.

## 12. `mwdialog_dummies.DUMMY_SOURCES` path
- **Status:** retained
- **Review outcome:** The dummy source manifest remains under MWManager's root as existing manager-owned state; it does not write into the game.
- **Where:** `mwmanager_state.py` `tidy_state_names`. Upstream `mwdialog_dummies.py` line 444.
- **What changes upstream:** `DUMMY_SOURCES` (`vortex_tidy_dummy_sources.json`) is written through `MP.state_path(_host().HERE, DUMMY_SOURCES)`. `HERE` is MWManager's folder, so the file lands in the MWManager folder root. Old `vortex_tidy.py` did the same, so this is not new.
- **What MWManager must adapt:** If MWManager wants all run state under `outputs`, add `DUMMY_SOURCES` to `tidy_state_names` with an `outputs` path. Otherwise leave it.
- **Suggested change:** Decide whether to redirect it. If yes, add the name and test that the file is written under `outputs`.

## 13. New `--full` console filter and `full_steps`
- **Status:** retained
- **Review outcome:** MWManager keeps unfiltered phase output for its GUI workflow and diagnostics. It now follows the upstream post-merge sequence; console filtering remains optional.
- **Where:** `mwmanager_overrides.py` `run_full`. Upstream `mwdialog_check.py` lines 9402, 9568, and 9752.
- **What changes upstream:** `--full` now filters console output with `_FullConsoleFilterStream` and builds its step list with `full_steps`.
- **What MWManager must adapt:** MWManager's `run_full` does not use the filter, so its console output stays long. If MWManager adopts the filter, check that `mwmanager_workflow.py` still sees `# --full step` lines and the summary. `mwmanager_workflow.py` line 448 handles any `# --full step` title. `mwmanager_gui.py` runs `--sort --full --yes` and needs no change for the new step.
- **Suggested change:** Optionally wrap each step in `run_full` with `_FullConsoleFilterStream`, as upstream does. Test the GUI workflow parser with the filtered output.

## 14. Help text and `--all` includes are stale
- **Status:** addressed
- **Review outcome:** Updated --all and --full descriptions, empty-cell help and the cross-cell switches.
- **Where:** `mwmanager_overrides.py` `_main` parser, `--clean` help, `--full` help line 1373, and `if args.all:` block line 1804.
- **What changes upstream:** `--clean` help now mentions empty cells. `--full` help lists the new steps. `INCLUDES["--all"]` includes `--cross-cell-moves`.
- **What MWManager must adapt:** Update the `--clean` and `--full` help text. Add `--cross-cell-moves` to `--all`. Check whether `--cross-cell-unmove` is also missing from MWManager's parser.
- **Suggested change:** Copy the upstream help text and `INCLUDES` values into `mwmanager_overrides.py`.

## 15. New and changed upstream tests
- **Status:** partially verified
- **Review outcome:** Focused tests cover the new layer routes, FOMOD repairs, existing manager workflows and the new undo fixture. The full repository suite and a live install remain to be verified against the final committed revision.
- **Where:** `tools/steam-upstream/tests/` and `tests/`.
- **What changes upstream:** New tests `test_clean_empty_cells.py`, `test_esm_empty_cells.py`, `test_unused_masters.py`, `test_multipatch_summons.py`, `test_infoloop_choice_text.py`, `test_redundant_ask.py`, `test_redundant_orphan.py`, and `test_scriptfix_miscompiled.py`. Changed tests include `test_dialogue.py`, `test_full_pathgrids.py`, `test_sort_follow_up.py`, `test_redundant.py`, `test_mwcompanions.py`, `test_contraband_icon.py`, and `test_transfer_unequip_guard.py`.
- **What MWManager must adapt:** The vendored tests run against MWManager's composed modules. Some may fail because MWManager's `run_full` step list differs or because state paths differ. `tests/test_layer_report.py` compares overrides with `tests/layer_overrides.json`. Update the baseline only for deliberate new overrides.
- **Suggested change:** After the sync, run `python -X utf8 -m pytest -q -p no:cacheprovider tests tools/steam-upstream/tests`. Fix failures in MWManager layers, not in vendored copies.
