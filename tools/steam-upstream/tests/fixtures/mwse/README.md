# MWSE fixtures

- `ExclusionsPage.lua`: MWSE's own `Data Files\MWSE\core\mcm\components\pages\ExclusionsPage.lua`, unchanged, as
  shipped since 2024-07-19 (github.com/MWSE/MWSE, MIT licence). Known Bugs KB3 and KB4 are written against it.
- `ExclusionsPage.paged.lua`: the same file after KB3 and KB4 (without the `localpatch` line luafix puts first).
- `tes3_event.lua`, `tes3_uiEvent.lua`: MWSE's own `Data Files\MWSE\core\lib\tes3\event.lua` and `uiEvent.lua`,
  unchanged (the tes3.event and tes3.uiEvent tables; MWSE build 1dce8de6). Tests check that Known Bugs patches name
  only these events, and the KB53 harness runs against them.
- `abot_smart_intervention_main.lua`: Abot's Smart Intervention `main.lua` (CRLF) as deployed in the Steam install on 2026-12-06,
  without the one-line localpatch log shim that luafix put in front of it (its `A2` and `F1` edits, listed in that
  header, are still in the body). The HK1 tests run against it: its `keyDown` handler (Shift+Z) calls
  `tes3.findClosestExteriorReferenceOfObject` with no menu check. SHA-256 C797A8F78707609C68F53104902C4DBBDEC07560D727AFBBA971A274C1F5C7BD.

None is deployed: luafix and vortex_tidy patch the player's own copy in place.
