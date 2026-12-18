#!/bin/bash
# Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
# SPDX-License-Identifier: LGPL-3.0-only
# Grant the active local user access to the Deck keys and uinput.
set -eu
if [[ "$(uname -s)" != Linux ]] || [[ "$(cat /sys/class/dmi/id/sys_vendor)" != Valve ]]; then
    echo 'This setup is only for a physical Steam Deck.' >&2
    exit 1
fi
case "$(cat /sys/class/dmi/id/product_name)" in
    Jupiter|Galileo) ;;
    *) echo 'Unrecognized Steam Deck model.' >&2; exit 1 ;;
esac
if [[ "$EUID" != 0 ]]; then
    echo 'Run this script with sudo to install the udev access rules.' >&2
    exit 1
fi
modprobe uinput
install -d -m 755 /etc/udev/rules.d /etc/modules-load.d
printf 'uinput\n' > /etc/modules-load.d/pycab-uinput.conf
cat > /etc/udev/rules.d/70-pycab-native-volume.rules <<'RULES'
# Deck native keys: grant access to the active local session before seat-late rules.
SUBSYSTEM=="input", KERNEL=="event*", ATTRS{name}=="AT Translated Set 2 keyboard", TAG+="uaccess"
SUBSYSTEM=="misc", KERNEL=="uinput", OPTIONS+="static_node=uinput", TAG+="uaccess"
RULES
udevadm control --reload-rules
udevadm trigger --action=change --subsystem-match=input
udevadm trigger --action=change --subsystem-match=misc
udevadm settle
echo 'Native volume-key access configured. Restart PyCab as your normal user.'
