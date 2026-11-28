// junjisho pointer: D-Bus method that returns the mouse position (GNOME logical coordinates) + the stage size.
// junjisho runs on XWayland, which knows the pointer only over X11 windows; the shell knows it everywhere.
// Call: gdbus call --session --dest org.gnome.Shell --object-path /org/joonjlabs/JunjishoPointer \
//         --method org.joonjlabs.JunjishoPointer.GetPointer      -> (x, y, stage_width, stage_height)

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
}
