# Optional Mac voice startup

Both supported entry points use the same startup path:

```bash
cli/pycab-qt.py -voice
pycab-qt -voice
```

Install the optional dependency extra in the same Python environment:
`python -m pip install "pycab-qt-nogpio[voice]"` (or `pycab-qt[voice]`).
Ordinary startup without `-voice` does not load MCP, open a microphone, or load a speech model.
The first Setup screen in `make_pycab` has an Enable local voice (Mac) checkbox;
its saved launcher includes the same flag. `make_pycab -cli -voice` also saves it.

Mac release wheels contain architecture-specific speech and microphone-host resources,
not model weights. The first voice launch verifies those resources and downloads the
pinned small.en model only when absent or changed. Later starts reuse the shared
`~/.cache/pytrain-voice` model. Configurations live in `~/.config/pycab-qt/voice`.
A `.env` in the working directory is referenced for optional cloud text interpretation;
credentials are not copied into the package or printed. Local speech does not upload audio.

Source checkouts build missing native resources automatically before GUI startup.
This first source build needs Apple's Command Line Tools, git and CMake (`python -m pip install cmake`).
It downloads the pinned whisper.cpp source; it does not download model weights into
the repository. Maintainers can prebuild with `bash scripts/build_mac_voice_assets.sh`.
Normal Mac package installations use their platform wheel and need no compiler.
Mac voice wheels support macOS14+ on Apple Silicon and Intel. Other platforms retain
the existing explicit `-voice-config` flow.

The app re-executes the current Python environment inside a native Mac application
identity before starting Qt/PyTrain, so microphone permission belongs to PyCab rather
than a temporary Terminal interpreter. Hold F8 or the on-screen button and wait for
Listening before speaking; no recording starts automatically after permission prompts.
`-voice-config PATH` remains available for advanced configurations and pilots.
