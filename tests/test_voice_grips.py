"""Reserved voice grips bypass chatter, duplicate edges and command chords."""

from dataclasses import replace

from pytrain_ui.controls.steam_deck_input import ControlProfile, SteamDeckInputProvider


# Directly feed physical edges so no real controller or SDL device is opened.
# noinspection PyProtectedMember
def test_voice_grips_are_exclusive_and_deduplicate_physical_edges():
    profile = ControlProfile.load()
    provider = SteamDeckInputProvider(profile)
    assert provider._button_actions(18, True)[0].name == "tower_chatter"
    provider._button_actions(18, False)
    provider.set_voice_buttons((16, 17))
    assert provider._button_actions(18, True)[0].name == "tower_chatter"
    provider._button_actions(18, False)
    assert provider._button_actions(19, True)[0].name == "engineer_chatter"
    provider._button_actions(19, False)
    for button in (16, 17):
        press = provider._button_actions(button, True)
        assert len(press) == 1 and press[0].name == "voice_push_to_talk"
        assert press[0].phase == "pressed" and press[0].button == button
        assert provider._button_actions(button, True) == []
        release = provider._button_actions(button, False)
        assert len(release) == 1 and release[0].phase == "released"
        assert provider._button_actions(button, False) == []


# Physical-edge injection is required to test a chord without sending controller input.
# noinspection PyProtectedMember
def test_voice_grip_cannot_complete_a_layout_command_chord():
    profile = ControlProfile.load()
    chord = replace(profile.chords[0], buttons=frozenset((16, 1)))
    provider = SteamDeckInputProvider(replace(profile, chords=(chord,)))
    provider.set_voice_buttons((16, 17))
    actions = provider._button_actions(16, True) + provider._button_actions(1, True)
    assert [action.name for action in actions] == ["voice_push_to_talk", "bell"]
