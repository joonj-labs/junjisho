// junjisho pointer: D-Bus method that returns the mouse position (GNOME logical coordinates) + the stage size.
// junjisho runs on XWayland, which knows the pointer only over X11 windows; the shell knows it everywhere.
// Call: gdbus call --session --dest org.gnome.Shell --object-path /org/joonjlabs/JunjishoPointer \
//         --method org.joonjlabs.JunjishoPointer.GetPointer      -> (x, y, stage_width, stage_height)
// GetPointerButtons -> (x, y, stage_width, stage_height, pressed): pressed = a mouse button is down now
// (junjisho polls it while its popup is open, to close the popup on a click in any window).

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const OBJECT_PATH = '/org/joonjlabs/JunjishoPointer';
const IFACE = `
<node>
  <interface name="org.joonjlabs.JunjishoPointer">
    <method name="GetPointer">
      <arg type="i" direction="out" name="x"/>
      <arg type="i" direction="out" name="y"/>
      <arg type="i" direction="out" name="stage_width"/>
      <arg type="i" direction="out" name="stage_height"/>
    </method>
    <method name="GetPointerButtons">
      <arg type="i" direction="out" name="x"/>
      <arg type="i" direction="out" name="y"/>
      <arg type="i" direction="out" name="stage_width"/>
      <arg type="i" direction="out" name="stage_height"/>
      <arg type="b" direction="out" name="pressed"/>
    </method>
  </interface>
</node>`;

export default class JunjishoPointerExtension extends Extension {
    enable() {
        this._dbus = Gio.DBusExportedObject.wrapJSObject(IFACE, this);
        this._dbus.export(Gio.DBus.session, OBJECT_PATH);
    }

    disable() {
        this._dbus?.unexport();
        this._dbus = null;
    }

    GetPointer() {
        const [x, y] = global.get_pointer();
        return [x, y, global.stage.width, global.stage.height];
    }

    GetPointerButtons() {
        const [x, y, mods] = global.get_pointer();
        const buttons = Clutter.ModifierType.BUTTON1_MASK | Clutter.ModifierType.BUTTON2_MASK |
            Clutter.ModifierType.BUTTON3_MASK;
        return [x, y, global.stage.width, global.stage.height, (mods & buttons) !== 0];
    }
}
