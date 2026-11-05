"""Live desktop integration: catch a toggle that fails to block or release sleep."""
import os
import unittest

from gi.repository import Gio, GLib
from nightwatch import Power, LOGIN, LOGIN_PATH, SESSION, SESSION_PATH


@unittest.skipUnless(os.environ.get('DBUS_SESSION_BUS_ADDRESS'), 'needs a live GNOME session')
class InhibitorIntegration(unittest.TestCase):
    def test_awake_mode_blocks_sleep_and_lid_then_releases_both(self):
        power = Power()
        self.addCleanup(power.disable)

        def locks():
            result = power.system.call_sync(
                LOGIN, LOGIN_PATH, LOGIN + '.Manager', 'ListInhibitors', None,
                None, Gio.DBusCallFlags.NONE, 5000, None)
            return [row for row in result.unpack()[0] if row[1] == 'Nightwatch']

        def session_locks():
            return set(power.session.call_sync(
                SESSION, SESSION_PATH, SESSION, 'GetInhibitors', None,
                None, Gio.DBusCallFlags.NONE, 5000, None).unpack()[0])

        before = len(locks())
        session_before = session_locks()
        power.enable()
        power.enable()  # Repeated enable must not leak an extra inhibitor.
        active = locks()
        self.assertEqual(len(active), before + 1)
        self.assertTrue(any(set(row[0].split(':')) >= {'sleep', 'idle', 'handle-lid-switch'}
                            and row[3] == 'block' for row in active))
        result = power.session.call_sync(
            SESSION, SESSION_PATH, SESSION, 'IsInhibited',
            GLib.Variant('(u)', (4,)), None, Gio.DBusCallFlags.NONE, 5000, None)
        self.assertTrue(result.unpack()[0], 'GNOME must see suspend as inhibited')
        added = session_locks() - session_before
        self.assertEqual(len(added), 1)
        power.disable()
        power.disable()
        self.assertEqual(len(locks()), before)
        self.assertFalse(added & session_locks())
        self.assertFalse(power.enabled)
