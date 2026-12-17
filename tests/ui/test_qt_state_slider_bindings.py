#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""State-slider controls keep draft, submission, cancellation, and pane ownership."""

import json

import pytest

from pytrain_ui.controls.steam_deck_input import DEFAULT_PROFILE
from tests.ui.native_deck_support import DECK_RUN, DECK_SETUP, run_native_program
from tests.ui.native_input_timing import INPUT_SETUP


# Embedded Qt/QML and SDL identifiers retain their exact framework spelling.
# noinspection SpellCheckingInspection
STATE_SLIDER_CHILD = (
    DECK_SETUP
    + INPUT_SETUP
    + r"""
from PySide6.QtQml import QQmlEngine

def factory(argv):
    app=QGuiApplication(argv)
    def checks():
        try:
            window=native_window(app, 'deck')
            deck=QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            axis=sys.argv[2]
            save_button=int(sys.argv[3])
            views=[]
            def press(button, popup):
                with observed_signal(popup.closed) as closed_phase:
                    deck._router.handle(DeckAction("ui_control","focused",1,"pressed",button))
                    deck._router.handle(DeckAction("ui_control","focused",0,"released",button))
                    if not popup.property("visible"):
                        closed_phase.wait()
            def move(side,amount,action=axis):
                deck._router.handle(DeckAction(action,side,amount,"changed"))
            for side,pane,opposite in (("left",deck.left,deck.right),("right",deck.right,deck.left)):
                deck.focusPane(side)
                pane.evaluate('window.changeScope("ENGINE",false);window.engineCatalogVisible=false')
                view=pane.evaluate("operatingCabView")
                views.append(view)
                editor=view.findChild(QObject,"stateValueDialog")
                limiter=view.findChild(QObject,"speedLimitDialog")
                for kind in ("Brake","Effort","RPM","Mom","Speed Lim"):
                    is_limit=kind=="Speed Lim"
                    panel=limiter if is_limit else editor
                    def open_selected():
                        if is_limit:
                            panel.openFor(10,31,"ENGINE 1",31)
                        else:
                            panel.openFor(kind,True,3,"ENGINE 1",3)
                    popup_transition(window, panel, open_selected, opening=True)
                    wait_until(lambda: pane.input_state.get("stateSlider"))
                    slider=view.findChild(QObject,"speedLimitSlider" if is_limit else "stateValueSlider")
                    hits=[]
                    signal=panel.limitSubmitted if is_limit else panel.valueSubmitted
                    observer=lambda *args: hits.append(args)
                    signal.connect(observer)
                    original=slider.property("value")
                    other_before=opposite.cab.controllerThrottleSpeed
                    with observed_signal(value_timer(slider).triggered) as repeated:
                        move(side,1)
                        assert slider.property("value")==original+1
                        repeated.wait()
                    assert slider.property("value")>original+1, "Holding the stick must continue stepping"
                    move(side,0)
                    chosen=slider.property("value")
                    retire_value_slider(slider)
                    assert slider.property("value")==chosen, "Neutral must retain the chosen absolute value"
                    assert opposite.cab.controllerThrottleSpeed==other_before, "The other pane must retain ownership"
                    assert not hits, "Joystick movement only changes the draft"
                    press(2, panel)
                    assert not panel.property("visible") and not hits, "X cancels without applying the draft"
                    retire_value_slider(slider)
                    assert slider.property("controllerDirection")==0, "Closing must stop the repeat timer"
                    def open_selected():
                        if is_limit:
                            panel.openFor(10,31,"ENGINE 1",31)
                        else:
                            panel.openFor(kind,True,3,"ENGINE 1",3)
                    popup_transition(window, panel, open_selected, opening=True)
                    wait_until(lambda: pane.input_state.get("stateSlider"))
                    move(side,-1)
                    move(side,0)
                    chosen=slider.property("value")
                    if save_button!=0:
                        press(0, panel)
                        assert panel.property("visible") and not hits
                    press(save_button, panel)
                    if kind=="Mom":
                        assert panel.property("visible") and not hits, "A has no Set button on Momentum"
                        press(2, panel)
                    else:
                        assert not panel.property("visible") and len(hits)==1, (
                            kind,side,panel.property("visible"),hits,pane.input_state)
                        assert hits[0][-1]==chosen
                    signal.disconnect(observer)
            # A second popup must capture input before the underlying state slider.
            deck.focusPane("left")
            pane=deck.left
            pane.evaluate('operatingCabView.editState("Brake")')
            editor=views[0].findChild(QObject,"stateValueDialog")
            slider=editor.findChild(QObject,"stateValueSlider")
            wait_until(lambda: pane.input_state.get("stateSlider"))
            original=slider.property("value")
            move("left",1)
            menu = pane.workspace.findChild(QObject,"cabNavigationMenu")
            popup_transition(window, menu, lambda: pane.evaluate('cabMenu.open()'), opening=True)
            original=slider.property("value")
            assert slider.property("controllerDirection")==0
            move("left",1)
            retire_value_slider(slider)
            move("left",0)
            assert slider.property("value")==original, "A covered slider must not respond"
            popup_transition(window, menu, lambda: pane.evaluate('cabMenu.close()'), opening=False)
            press(2, editor)
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            app.quit()
    when_native_ready(app, checks,
                      window_query=lambda: native_window(app, 'deck'),
                      on_failure=failures.append)
    return app
"""
    + DECK_RUN.replace("full_screen=False", "full_screen=False, controller_profile=sys.argv[1]")
)


@pytest.mark.qt_gui
@pytest.mark.parametrize("custom", [False, True])
def test_state_slider_axis_save_and_cancel_follow_the_profile_in_each_pane(tmp_path, custom):
    profile = json.loads(DEFAULT_PROFILE.read_text())
    axis, button = ("throttle", 3) if custom else ("direction", 0)
    profile["ui"]["state_slider"]["adjust"] = ["action:" + axis]
    profile["ui"]["popup"]["save"] = ["button:" + str(button)]
    path = tmp_path / "state-slider-controls.json"
    path.write_text(json.dumps(profile))
    result = run_native_program(STATE_SLIDER_CHILD, arguments=(str(path), axis, str(button)), timeout=40)
    assert result.returncode == 0, result.stdout + result.stderr
    for diagnostic in ("TypeError:", "ReferenceError:", "Binding loop detected", "Workspace input action"):
        assert diagnostic not in result.stderr, result.stderr
