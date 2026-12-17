#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Marquee reset keeps its cycle outcome after creator-context retirement."""

import pytest

from tests.ui.native_deck_support import run_native_program


# Public QML/PySide names keep their framework spelling in the native control.
# noinspection SpellCheckingInspection
MARQUEE_CHILD = r'''
import sys,traceback
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import get_ident
from time import monotonic
from weakref import ref
from PySide6.QtCore import QObject,QTimer,QUrl,Qt,qInstallMessageHandler
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine,QQmlEngine
from PySide6.QtQuick import QQuickWindow
from shiboken6 import isValid,delete
import pytrain_ui.qt.app as qt_app
from tests.ui.native_deck_support import when_native_ready

mode=sys.argv[1]
source=(Path(qt_app.__file__).parent/'qml'/'MarqueeLabel.qml').read_text()
reset='PropertyAction { target: names; property: "x"; value: 0 }'
assert source.count(reset)==1
if mode=='old-script':
    source=source.replace(reset,'ScriptAction { objectName: "actualMarqueeReset"; script: names.x = 0 }')
elif mode=='missing-reset':
    source=source.replace(reset,'')
else:
    source=source.replace(reset,'PropertyAction { objectName: "actualMarqueeReset"; target: names; property: "x"; value: 0 }')
source=source.replace('    id: root','    id: root\n    property int diagnosticResetPhase: 0',1)
# A native, zero-duration receipt immediately follows the actual reset step.
# It observes the outcome and cannot reset x or wait for the next loop's from.
source=source.replace('        onStopped: names.x = 0',
    '        PropertyAction { target: root; property: "diagnosticResetPhase"; value: 1 }\n'
    '        onStopped: names.x = 0',1)
qml_directory=TemporaryDirectory(prefix='pycab-marquee-retirement-')
(Path(qml_directory.name)/'MarqueeLabel.qml').write_text(source)
app=QGuiApplication([])
engine=QQmlApplicationEngine(app)
engine.loadData(b"""
import QtQuick
Window {
    width: 200; height: 100; visible: true
    Loader {
        objectName: "marqueeLoader"
        sourceComponent: Component {
            MarqueeLabel { objectName: "retiredMarquee"; width: 1; height: 20; text: "WW"; font.pixelSize: 8 }
        }
    }
}
""",QUrl.fromLocalFile(qml_directory.name+'/Probe.qml'))
window=engine.rootObjects()[0]
assert isinstance(window,QQuickWindow)
failures=[]
def unexpected_callback(error_type,error,trace):
    # Never format retired Qt objects from exception arguments or trace locals.
    locations=''.join(traceback.format_list(traceback.extract_tb(trace)))
    arguments=tuple(value for value in error.args if type(value) in (str,int,float,bool,type(None)))
    detail=locations+error_type.__name__+repr(arguments)
    failures.append(detail)
    print('UNEXPECTED_QT_CALLBACK',detail,file=sys.stderr,flush=True)
sys.excepthook=unexpected_callback
warnings=[]
phase=['initial']
def message(kind,context,text):
    print('QT_MESSAGE',phase[0],text,file=sys.stderr,flush=True)
    if 'invalid context' in text:warnings.append(text)
qInstallMessageHandler(message)
main_thread=get_ident()
retired=[]
receipts=[]
positions=[]
completed=[]
def context_valid(item):
    context=QQmlEngine.contextForObject(item)
    return context is not None and isValid(context) and context.isValid()
def checks():
    try:
        loader=window.findChild(QObject,'marqueeLoader')
        label=loader.property('item')
        row=next(item for item in label.childItems() if item.metaObject().className().startswith('QQuickRow'))
        action=label.findChild(QObject,'actualMarqueeReset')
        assert context_valid(label) and context_valid(row)
        if action is not None:
            assert context_valid(action)
            if mode!='old-script':
                assert action.property('target') is row and action.property('property')=='x'
                assert action.property('value')==0
        distance=label.property('cycleDistance')
        assert distance>0 and label.property('overflowing')
        label.destroyed.connect(lambda:retired.append(('label',get_ident())))
        if action is not None:
            action.destroyed.connect(lambda:retired.append(('action',get_ident())))
        weak_label,weak_row=ref(label),ref(row)
        def position_changed():
            assert get_ident()==main_thread
            target=weak_row()
            assert target is not None and isValid(target)
            positions.append(target.x())
        def reset_phase():
            assert get_ident()==main_thread
            target=weak_row()
            current=weak_label()
            assert target is not None and current is not None and isValid(target) and isValid(current)
            receipts.append((current.property('diagnosticResetPhase'),target.x(),get_ident()))
        row.xChanged.connect(position_changed,Qt.ConnectionType.DirectConnection)
        label.diagnosticResetPhaseChanged.connect(reset_phase,Qt.ConnectionType.DirectConnection)
        phase[0]=mode
        if mode!='live':
            loader.setProperty('active',False)
            assert isValid(label) and isValid(row) and not context_valid(label) and not context_valid(row)
            if action is not None:assert isValid(action) and not context_valid(action)
        if mode=='ordinary-return':
            def after_return():
                try:
                    if isValid(label) or isValid(action):
                        QTimer.singleShot(10,after_return)
                        return
                    assert not receipts and not warnings
                    assert sorted(retired)==[('action',main_thread),('label',main_thread)]
                    completed.append(mode)
                except Exception:
                    failures.append(traceback.format_exc())
                finally:
                    if completed or failures:app.quit()
            QTimer.singleShot(0,after_return)
            return
        deadline=monotonic()+5
        while not receipts and monotonic()<deadline:
            app.processEvents()
        assert len(receipts)==1, ('The actual next-sequence receipt must occur',mode,receipts,warnings)
        assert isValid(label) and isValid(row) and not retired
        assert positions and abs(min(positions)+distance)<.01, (positions,distance)
        receipt=receipts[0]
        assert receipt[0]==1 and receipt[2]==main_thread
        if mode in ('old-script','missing-reset'):
            assert abs(receipt[1]+distance)<.01, 'A missing reset must not pass via the next loop from=0'
            assert bool(warnings)==(mode=='old-script'), warnings
        else:
            assert receipt[1]==0 and not warnings, (mode,receipt,warnings)
        print('MARQUEE_RESET_RECEIPT',mode,receipt,'destination',-distance,flush=True)
        completed.append(mode)
    except Exception:
        failures.append(traceback.format_exc())
    finally:
        if mode!='ordinary-return' or failures:app.quit()
when_native_ready(app,checks,window_query=lambda:window,on_failure=failures.append)
result=app.exec()
phase[0]='cleanup'
window.close()
delete(engine)
assert not isValid(window)
delete(app)
qml_directory.cleanup()
assert result==0 and not failures and completed==[mode],failures
expected=['label']+([] if mode=='missing-reset' else ['action'])
assert sorted(name for name,_ in retired)==sorted(expected),retired
assert all(thread==main_thread for _,thread in retired)
print('MARQUEE_RETIREMENT_OK',mode,flush=True)
'''


@pytest.mark.qt_gui
@pytest.mark.parametrize("mode", ["live", "retired", "old-script", "missing-reset", "ordinary-return"])
def test_marquee_reset_observes_exact_cycle_and_context_retirement(mode):
    result = run_native_program(MARQUEE_CHILD, arguments=(mode,), timeout=12)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"MARQUEE_RETIREMENT_OK {mode}" in result.stdout
    assert "Unexpected nullptr" not in result.stderr, result.stderr
