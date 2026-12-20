<!--
PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.

Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>

SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
SPDX-License-Identifier: LGPL-3.0-only
-->

# Raspberry Pi voice input: research and proposed first test

Research as of December 20, 2026. This is a proposal, not an implemented Pi feature.

A Raspberry Pi can support this. Start with a wired, Linux-compatible USB microphone or USB headset. HDMI on the Pi is audio/video output, so a microphone cannot simply be plugged into its HDMI socket. A monitor with a microphone normally needs a separate USB upstream connection for that microphone. The Pi 4's 3.5 mm socket is also output, not a microphone input. [Raspberry Pi audio whitepaper](https://pip-assets.raspberrypi.com/categories/1259-audio-camera-and-display/documents/RP-008124-WP-1-Choosing%20an%20Audio%20option.pdf)

| Connection | What is needed | Assessment |
|---|---|---|
| USB microphone/headset | USB Audio Class device advertised as Linux compatible | Recommended first test; avoids GPIO wiring and leaves HDMI available for the display |
| Existing analog microphone | USB audio adapter that explicitly has microphone input, plus the correct headset connector/adapter | Useful if a suitable microphone is already available; an output-only DAC will not work |
| I2S microphone/audio HAT | Input-capable board, correct Pi-model support, GPIO pins and driver/device-tree configuration | Feasible, but check conflicts with existing PyTrain hardware and case; many audio HATs are playback-only |

Raspberry Pi OS includes USB audio drivers and detects microphone-capable USB devices. An I2S HAT is therefore unnecessary for an initial trial. [Raspberry Pi audio whitepaper](https://pip-assets.raspberrypi.com/categories/1259-audio-camera-and-display/documents/RP-008124-WP-1-Choosing%20an%20Audio%20option.pdf), [Audio HAT documentation](https://www.raspberrypi.com/documentation/accessories/audio.html)

For a noisy layout, my first choice would be a wired headset microphone close to the mouth, with adjustable input gain. This is an engineering recommendation, not a measured accuracy guarantee. Start conservatively with input gain and check recorded peaks; a louder signal is not automatically better. Keep the microphone away from locomotive speakers and cooling fans. Check USB power if other peripherals are attached: Pi 5's peripheral budget depends on the supply. [Official power documentation](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html)

Use the desktop input selector and a short local recording to verify the correct microphone, capture level, and absence of clipping. Raspberry Pi OS Bookworm introduced PipeWire desktop audio; Lite/headless installations may have a different stack. Test under the same user/session that runs PyCab, with normal sound-device access; elevated privileges should not be the default workaround. [Raspberry Pi OS audio architecture](https://www.raspberrypi.com/news/bookworm-the-new-version-of-raspberry-pi-os/)

The shared command resolver, session, target checks and PyTrain controls can be reused. PyCab should own push-to-talk capture and pass bounded audio to the shared transcription interface. A keyboard/button is enough for the first test; a USB foot switch could later provide a convenient trigger. No always-listening feature or GPIO button is required. The approved Pi cab layout should remain unchanged during benchmarking.

Local recognition is feasible in principle: whisper.cpp lists Raspberry Pi support, CPU inference and integer quantization. Start by benchmarking a warm ARM64 CPU build on Pi 5, with the existing railway recordings and small.en accuracy baseline; compare quantized small.en and a smaller model if latency is excessive. Pi 4 needs its own measurements. Quantization may reduce memory and improve speed, but can alter accuracy. Do not assume the Deck's Vulkan gains or Mac's Metal timings transfer to VideoCore. [whisper.cpp](https://github.com/ggml-org/whisper.cpp)

This is not currently a plug-in-only PyCab feature. The current application configuration accepts Metal/Vulkan backends, and its voice worker constructs the local recognizer. Pi work would include a CPU backend/configuration and ARM64 native packaging, microphone selection/recovery, optional dependency checks on the target Python/OS, and a Pi push-to-talk integration. Keep model weights separately cached. The existing OpenAI transcription implementation offers an alternative, but wiring it into PyCab requires provider selection, API credentials, network access, and explicit consent to upload captured audio. The command interpreter after transcription remains shared either way.

Recommended sequence: borrow an existing compatible USB microphone; verify capture on the intended Pi; replay the same saved corpus through a warm CPU recognizer; then test fresh quiet and layout-noise recordings. Measure correct actions/targets, rejected commands, false activations, and median/p95 latency before choosing local versus cloud transcription. Sustained-load testing should include cooling and the running PyCab/PyTrain workload. No timing target is claimed without measurements.

Status: no Pi hardware measurements or Pi voice implementation are included in this proposal.
