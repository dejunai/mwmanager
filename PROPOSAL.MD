# Proposal for Morrowind Conflict Tools

The GOG deployment processed 1,459 archives and ten configured major masters with MWManager's Conflict Tools 0.98.4-beta baseline. The run exposed three priorities for the upstream tools. Preserve reusable asset results across staging and deployment, make the pre-merge failure report actionable, and route wrapped loading screens through the same normalization as loose ones. Land changes in Conflict Tools first, then refresh the MWManager vendor copies and manifests. [MWManager vendor baseline](UPSTREAM.json)

## Reuse Tidy asset results across deployment

**Review status:** Implemented stage retention/reuse and sound-cache counters. The shared asset checker distinguishes Tidy records, cache hits and byte reads. Cross-install cache provenance and identical-stamp/different-byte cases remain worth validating in a new stress run.

MWManager's first GOG `--full` checked 933,064 sounds. The active cache held zero staged Tidy entries, although Steam's Tidy database contained 983,934 staged sound entries. The recovery imported 849,634 clean entries whose normalized relative paths and size and modification-time stamps matched already observed GOG sounds. All 193 comparable files in a separate SHA-256 sample matched between Steam and GOG. These measurements show a cache handoff gap on this deployment. With both cache sources populated, the repeat run reached 930,000 sounds in about four seconds. The first pass took almost 22 minutes to reach the same point. The repeat run reused both the imported Tidy entries and results from the first live scan.

- Retain staged-file cache entries when completed staging is retained. Provide a supported import path for verified stages built by a different Tidy invocation or installation.
- For same-volume deployment, associate a clean check with the actual staged file linked into the game. For copied files or imported caches, validate provenance and the stamp. When file identity or provenance is uncertain, check the bytes as usual.
- Track the check version and settings with the cached verdict. Keep checking generated placeholders, changed files, and entries whose Tidy check found an issue. Show counters for Tidy hits, live cache hits, and content reads.

Acceptance checks should exercise a newly staged package, reused staging after rollback, an imported cache, a changed file with a new stamp, and two archives that put different content at the same relative path. Include a test where two files share a path, size, and timestamp but contain different bytes. Confirm a cache hit skips the content read and leaves diagnostics unchanged.

## Plan safe compatibility repairs before automerge

**Review status:** Implemented the pre-merge pending-repair distinction and final validation gate in MWManager. Individual obsolete-master, missing-reference and dialogue-chain repair behavior belongs to the upstream tools. The new merged full sequence is now aligned with upstream; repeat the live stress test to verify the combined behavior.

A normal `--sort --all` built a multipatch and left 1,093 active plugins. An automerge preview identified 158 eligible inputs. The subsequent `--full` stopped before automerge with 111 errors across nine plugins. Its error gate should stay in place. The report should state plainly that automerge remains pending and distinguish a fix that was applied from one the tool declined because it could break gameplay.

- Group errors by plugin, installed master version, and repair action. For a genuinely obsolete plugin variant, identify any active dependents before offering to deactivate it.
- For stale master references, remap only when the same object is uniquely identified in the same cell. For an invalid weapon override, inherit a valid field from the active master when available. If no surviving record owns the ID, report any active references before offering to remove an unused override.
- Treat a deleted dialogue response and the links that point to it as one repair. Review the effective `PNAM` and `NNAM` chain across plugins. Queue edits to master-owned links in a generated patch. Refuse ambiguous repairs and keep the unresolved IDs in the report.

The GOG preview reproduced a useful test fixture. Copying verified Steam response outcomes cleared the original dialogue errors but exposed nine incoming links to deleted responses. The native fixer proposed a replacement for every link, including cases owned by Morrowind.esm and Tribunal.esm. Add a fixture that verifies those replacements and a fixture where two plausible predecessors force the tool to leave the chain intact. Test a renamed enchantment separately from an obsolete override with an active consumer. The repaired GOG run cleared both validation gates, merged 147 inputs, and finished with 911 active plugins.

## Normalize wrapped splash screens before deployment

**Review status:** Implemented wrapped splash discovery and normalization paths, including stock backup and distinct custom names. Existing upstream and manager splash tests exercise the conversion paths; a fresh archive deployment is still required for end-to-end verification.

An archive placed 73 JPEGs under an archive wrapper's `splash` folder. Tidy filed them under `Screenshots`, which left the archive with an empty live payload. Three 16-bit TGAs with alpha also survived through reused staging.

- Recognize a supported image in an explicit loading-screen directory before the general screenshot rule. Preserve actual screenshots and declared FOMOD images in their existing locations.
- Route selected splash images through one normalization step. Write 24-bit TGAs without alpha, clamp the longer edge to 2,048 pixels while preserving aspect ratio, and use RLE only when it saves more than 10 percent.
- Put a replaced stock original under `Off`. Preserve distinct custom screens by appending a two-digit suffix. Retry with the same source by reusing the existing identical target.

Test wrapped JPEGs, tall and wide images, 16-bit and 32-bit alpha, RLE savings at and around the threshold, stock backup recovery, and a custom collision followed by a retry.

## Preserve textures required by replacement meshes

**Review status:** Superseded by the user's later policy and implemented in MWManager mesh_texture_protection.py: deploy useful mixed packs in full, warn by replacement-mesh provider only for textures no longer referenced, and block only entirely useless payloads. Existing tests cover loose and BSA assets. The original proposal below is historical.

Record which installed loose NIFs reference a texture shipped by the same package. Keep the mesh path, active mesh fingerprint, and exact package identity. A later texture-only install should hold conflicting files under `Off` while those meshes are active. A variant that declares compatibility with every affected mesh owner can install normally. Use Morrowind's DDS, TGA, and BMP aliases within the same relative directory when checking a conflict.

Test a vanilla retexture, a compatible file variant on the same Nexus mod page, two active mesh owners, and transfer of ownership when a new bundle installs the same NIF bytes. Confirm that rollback restores the registry along with the files. Treat archive-contained assets as separate work until the checker can prove which BSA member the game will use.

## Deployment work to measure separately

**Review status:** Identical-file provider tracking and pathgrid triangle facts/cache are implemented. Benchmark another full install to quantify the resulting time gains; further optimization requires profiling.

The journal recorded 104,391 byte-identical replacements across the first three archives in one voice batch. A sampled target already belonged to the major-master deployment. Avoid moving or relinking identical content only when the ownership ledger can retain both providers. Verify that removing either provider preserves the active file while the other still supplies it, and that full rollback restores the original state.

One pathgrid cell contained 855 nodes and nearly 3,900 nearby obstacles. Caching invariant triangle measurements matched the original collision results in 1,507 benchmark cases. Keep the result format and invalidation rules stable for equivalent calculations. Benchmark dense cells and report cache reuse independently of overall scan time.
