# Installed release wheel acceptance

The ordinary test suite intentionally adds the checkout's `src` directory to
Python's import path. It therefore cannot establish that a built wheel is
complete. `scripts/check_installed_wheel.py` supplies a separate artifact gate.

For each exact wheel, it creates separate base and `[voice]` installations in
fresh virtual environments outside the checkout. The probe runs from a copied
script in an empty working directory with Python isolated mode, no inherited
Python path, and isolated home/configuration/cache directories. It rejects
checkout imports and imports outside the new environment.

The gate compares every tracked package file (except the generated version
module), plus native build outputs, with the installed bytes. It compiles every
packaged QML component, decodes all packaged QML images, parses control profiles,
loads the dependency's app icons and speed font, loads every console entry point,
and executes the four application version commands. Both installations must
pass `pip check`, match the source dependency declarations for that platform/extra,
and match the embedded version to wheel metadata. The voice installation must import the actual shared voice
modules and satisfy the wheel's active dependency requirements.

Mac native wheels additionally require bundled assets for the running
architecture, with no fallback to a user's cache. The gate verifies asset hashes
and the app signature, checks executable permissions, runs the speech server's
help command, checks the pinned Metal runtime against the installed voice
package, and runs the installed CLI through the real native app host. It does not download speech models, capture audio, or issue layout
commands.

The `Installed release wheels` workflow builds both `pycab-qt` and
`pycab-qt-nogpio` on Linux and Apple Silicon/Intel Macs. Routine package checks
call it. The release workflow also checks its exact portable and native wheel
files before uploading them for publication; successful source tests alone
cannot admit those artifacts. Results retain wheel hashes, installed origins,
resource counts, and base/voice outcomes.

To reproduce after building wheels:

```sh
python scripts/check_installed_wheel.py dist/*.whl dist-nogpio/*.whl --output /tmp/installed-wheel-results
```

For Mac release wheels, first build the assets with
`scripts/build_mac_voice_assets.sh`, build both wheel variants with `--wheel`,
and add `--native-voice` to the check. The source checkout must match the build;
its tracked files supply an independent completeness inventory.
