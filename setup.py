"""Keep wheels with optional native voice assets architecture-specific."""

from pathlib import Path
import platform
import json
import sys
import re

from setuptools import setup
from setuptools.command.bdist_wheel import bdist_wheel


class VoiceWheel(bdist_wheel):
    def finalize_options(self):
        super().finalize_options()
        assets = Path(__file__).parent / "src/pytrain_ui/voice_assets"
        manifests = list(assets.glob("*/assets.json"))
        self.voice_assets = bool(manifests)
        if self.voice_assets:
            if (
                sys.platform != "darwin"
                or len(manifests) != 1
                or manifests[0].parent.name != platform.machine()
                or json.loads(manifests[0].read_text()).get("architecture") != platform.machine()
            ):
                raise ValueError("Native voice wheels require exactly one matching Mac architecture")
            target = json.loads(manifests[0].read_text()).get("deployment_target", platform.mac_ver()[0])
            if re.fullmatch(r"[0-9]+\.[0-9]+(?:\.[0-9]+)?", target) is None:
                raise ValueError("Native voice assets require a valid Mac deployment target")
            target = "_".join(target.split(".")[:2])
            self.plat_name = "macosx_" + target + "_" + platform.machine()
            self.plat_name_supplied = True
            self.root_is_pure = False

    def get_tag(self):
        if self.voice_assets:
            return "py3", "none", self.plat_name
        return super().get_tag()


setup(cmdclass={"bdist_wheel": VoiceWheel})
