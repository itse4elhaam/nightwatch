"""Exercise lid events without a display, power changes or real inhibitors."""
import tempfile
import unittest
from unittest.mock import Mock, patch

from nightwatch import GLib, Nightwatch, UPOWER


class LidPolicy(unittest.TestCase):
    def setUp(self):
        config = tempfile.TemporaryDirectory()
        self.addCleanup(config.cleanup)
        directory = patch.object(GLib, 'get_user_config_dir', return_value=config.name)
        directory.start()
        self.addCleanup(directory.stop)
        app = self.app = Nightwatch()
        app.power = Mock(enabled=True)
        app.power.disable.side_effect = lambda: setattr(app.power, 'enabled', False)
        app.toggle = Mock()
        app.toggle.get_active.return_value = False
        app.toggle.set_active.side_effect = lambda _: app.on_toggle(app.toggle)
        app.update_toggle = Mock()
        app.poll = Mock()
        app.notify = Mock()
        app.quit = Mock()
        app.thermal = Mock()
        app.deadline = 100
        self.bus = app.power.system
        self.read(False)
        app.watch_lid()

    def read(self, closed):
        self.bus.call_sync.return_value = GLib.Variant('(v)', (GLib.Variant('b', closed),))

    def signal(self, closed):
        params = GLib.Variant('(sa{sv}as)', (UPOWER, {'LidIsClosed': GLib.Variant('b', closed)}, []))
        self.app.lid_changed(None, None, None, None, None, params)

    def preference(self, active):
        item = Mock()
        item.get_active.return_value = active
        self.app.on_lid_preference(item)

    def test_default_and_restart(self):
        self.assertFalse(self.app.off_on_close)
        self.signal(True)
        self.app.power.disable.assert_not_called()
        self.preference(True)
        self.assertTrue(Nightwatch().off_on_close)
        self.preference(False)
        self.assertFalse(Nightwatch().off_on_close)
        self.signal(False)
        self.signal(True)
        self.app.power.disable.assert_not_called()

    def test_ac_and_battery(self):
        self.preference(True)
        for battery in (False, True):
            with self.subTest(battery=battery):
                self.app.power.enabled = True
                self.app.power.battery.return_value = (battery, 80)
                self.signal(True)
                self.app.power.disable.assert_called_once_with()
                self.app.update_toggle.assert_called_once_with()
                self.assertFalse(self.app.power.enabled)
                self.signal(False)
                self.assertFalse(self.app.power.enabled)
                self.app.power.disable.reset_mock()
                self.app.update_toggle.reset_mock()
        self.app.quit.assert_not_called()

    def test_duplicate_unknown_and_already_off(self):
        self.preference(True)
        self.app.power.enabled = False
        self.signal(True)
        self.app.power.enabled = True
        for value in (None, 'unknown', 1):
            self.app.observe_lid(value)
        self.signal(True)
        self.app.power.disable.assert_not_called()
        self.signal(False)
        self.signal(True)
        self.app.power.disable.assert_called_once_with()

    def test_sleep_alone_and_delayed_close(self):
        self.preference(True)
        self.assertEqual(self.bus.signal_subscribe.call_count, 2)
        for sleeping in (True, False):
            self.app.sleep_changed(None, None, None, None, None, GLib.Variant('(b)', (sleeping,)))
        self.app.power.disable.assert_not_called()
        self.bus.call_sync.side_effect = GLib.Error('unavailable')
        with self.assertLogs(level='WARNING'):
            self.app.refresh_lid()
        self.app.power.disable.assert_not_called()
        self.bus.call_sync.side_effect = None
        self.read(True)
        self.app.sleep_changed(None, None, None, None, None, GLib.Variant('(b)', (False,)))
        self.signal(True)
        self.app.power.disable.assert_called_once_with()

    def test_close_before_suspend_and_invalidated_property(self):
        self.preference(True)
        self.read(True)
        params = GLib.Variant('(sa{sv}as)', (UPOWER, {}, ['LidIsClosed']))
        self.app.lid_changed(None, None, None, None, None, params)
        self.app.power.disable.assert_called_once_with()
        self.app.sleep_changed(None, None, None, None, None, GLib.Variant('(b)', (True,)))
        self.app.power.disable.assert_called_once_with()

    def test_preference_write_failure_reverts_checkbox(self):
        item = Mock()
        item.get_active.return_value = True
        with patch('pathlib.Path.touch', side_effect=PermissionError()):
            self.app.on_lid_preference(item)
        item.set_active.assert_called_once_with(False)
        self.assertFalse(self.app.off_on_close)
        self.app.notify.assert_called_once()
