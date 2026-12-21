# Optional Mac voice startup

For everyday operation and command examples, see [Voice commands](../VOICE_COMMANDS.md).

Both supported entry points use the same startup path:

```bash
cli/pycab-qt.py -voice
pycab-qt -voice
```

For a source checkout, add the optional voice requirements after your existing
base requirements:

```bash
python -m pip install -r requirements-voice.txt
cli/pycab-qt.py -voice
```

For a fresh Mac checkout, install the base and voice requirements together:

```bash
python -m pip install -r requirements-nogpio.txt -r requirements-voice.txt
cli/pycab-qt.py -voice
```

Choose one base requirements variant; the voice add-on does not install a second
PyTrain distribution. It includes CMake for the first native source build on Mac.
These commands do not create an editable package installation.

For a published package, install the optional extra in the same Python environment:
`python -m pip install "pycab-qt-nogpio[voice]"` (or `pycab-qt[voice]`).
Ordinary startup without `-voice` does not load MCP, open a microphone, or load a speech model.
The first Setup screen in `make_pycab` has an Enable local voice (Mac) checkbox;
its saved launcher includes the same flag. `make_pycab -cli -voice` also saves it.

Mac release wheels contain architecture-specific speech and microphone-host resources,
not model weights. The first voice launch verifies those resources and downloads the
pinned small.en model only when absent or changed. Later starts reuse the shared
`~/.cache/pytrain-voice` model. Configurations live in `~/.config/pycab-qt/voice`.
A `.env` in the working directory is referenced for optional cloud text interpretation;
credentials are not copied into the package or printed. A key is optional for Mac
local commands. Local speech does not upload audio. Create the `.env` before first
voice setup; existing custom configurations can set `cloud_env_file` explicitly.

Source checkouts build missing native resources automatically before GUI startup.
This first source build needs Apple's Command Line Tools, git and CMake (`python -m pip install cmake`).
It downloads the pinned whisper.cpp source; it does not download model weights into
the repository. Maintainers can prebuild with `bash scripts/build_mac_voice_assets.sh`.
Normal Mac package installations use their platform wheel and need no compiler.
Mac voice wheels support macOS14+ on Apple Silicon and Intel. Other platforms retain
the existing explicit `-voice-config` flow.

The app re-executes the current Python environment inside a native Mac application
identity before starting Qt/PyTrain, so microphone permission belongs to PyCab rather
than a temporary Terminal interpreter. Hold the on-screen talk button or F8 (fn + F8 on media-key keyboards) and wait for
Listening before speaking; no recording starts automatically after permission prompts.
`-voice-config PATH` remains available for advanced configurations and pilots.


To customize the base railway hint, save a separate UTF-8 text file under
`~/.config/pycab-qt/voice/` and set `vocabulary_file` in that folder's `voice.json`
to its absolute path. Restart PyCab after editing it. Startup preserves custom
vocabulary paths across application updates. Keep the verified bundled/cache
assets intact. The default base hint uses "engine"; railroad names come from the
live roster. Phrases about smoke settings and switch positions are recognition
examples and do not execute layout commands. Additional roster words are generated
in memory and are not written to this base hint file.
