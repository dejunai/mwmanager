# MWSE fixtures

- `ExclusionsPage.lua`: MWSE's own `Data Files\MWSE\core\mcm\components\pages\ExclusionsPage.lua`, unchanged, as
  shipped since 2024-07-19 (github.com/MWSE/MWSE, MIT licence). Known Bugs KB3 and KB4 are written against it.
- `ExclusionsPage.paged.lua`: the same file after KB3 and KB4 (without the `localpatch` line luafix puts first).
- `tes3_event.lua`, `tes3_uiEvent.lua`: MWSE's own `Data Files\MWSE\core\lib\tes3\event.lua` and `uiEvent.lua`,
  unchanged (the tes3.event and tes3.uiEvent tables; MWSE build 1dce8de6). Tests check that Known Bugs patches name
  only these events, and the KB53 harness runs against them.

None is deployed: luafix and vortex_tidy patch the player's own copy in place.
