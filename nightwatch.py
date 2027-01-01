#!/usr/bin/python3
"""Nightwatch: a manual awake switch for unattended agent work."""
import os
os.environ['NO_AT_BRIDGE'] = '1'

import logging
from pathlib import Path
import signal
import time

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('AyatanaAppIndicator3', '0.1')
gi.require_version('Notify', '0.7')
from gi.repository import AyatanaAppIndicator3, Gio, GLib, Gtk, Notify

APP_ID = 'io.github.itse4elhaam.Nightwatch'
LOGIN = 'org.freedesktop.login1'
LOGIN_PATH = '/org/freedesktop/login1'
UPOWER = 'org.freedesktop.UPower'
UPOWER_PATH = '/org/freedesktop/UPower'
SESSION = 'org.gnome.SessionManager'
SESSION_PATH = '/org/gnome/SessionManager'


class Power:
    """Own both inhibitors for exactly as long as awake mode is enabled."""
    def __init__(self):
        self.system = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        self.session = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.fd = None
        self.cookie = None

    @property
    def enabled(self):
        return self.fd is not None and self.cookie is not None

    def enable(self):
        if self.enabled:
            return
        try:
            result, descriptors = self.system.call_with_unix_fd_list_sync(
                LOGIN, LOGIN_PATH, LOGIN + '.Manager', 'Inhibit',
                GLib.Variant('(ssss)', ('sleep:idle:handle-lid-switch',
                    'Nightwatch', 'Agents are working', 'block')),
                GLib.VariantType.new('(h)'), Gio.DBusCallFlags.NONE,
                5000, None, None)
            self.fd = descriptors.get(result.unpack()[0])
            # Suspend only: leave GNOME screen blanking and locking available.
            result = self.session.call_sync(
                SESSION, SESSION_PATH, SESSION, 'Inhibit',
                GLib.Variant('(susu)', ('Nightwatch', 0, 'Agents are working', 4)),
                GLib.VariantType.new('(u)'), Gio.DBusCallFlags.NONE, 5000, None)
            self.cookie = result.unpack()[0]
        except Exception:
            self.disable()
            raise

    def disable(self):
        if self.cookie is not None:
            # Retain cookie if release fails so the caller can retry.
            self.session.call_sync(
                SESSION, SESSION_PATH, SESSION, 'Uninhibit',
                GLib.Variant('(u)', (self.cookie,)), None,
                Gio.DBusCallFlags.NONE, 5000, None)
            self.cookie = None
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def battery(self):
        def properties(path, interface):
            return self.system.call_sync(
                'org.freedesktop.UPower', path, 'org.freedesktop.DBus.Properties',
                'GetAll', GLib.Variant('(s)', (interface,)),
                GLib.VariantType.new('(a{sv})'), Gio.DBusCallFlags.NONE,
                5000, None).unpack()[0]
        root = properties('/org/freedesktop/UPower', 'org.freedesktop.UPower')
        device = properties('/org/freedesktop/UPower/devices/DisplayDevice',
                            'org.freedesktop.UPower.Device')
        return bool(root['OnBattery']), float(device['Percentage'])


class Nightwatch(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)
        self.power = None
        self.last_reminder = 0
        self.was_on_battery = False
        self.low_warned = False
        self.updating = False

        self.lid_setting = Path(GLib.get_user_config_dir()) / 'nightwatch' / 'off-on-close'
        self.off_on_close = self.lid_setting.is_file()
        self.lid_closed = None

    def do_activate(self):
        if self.power is not None:
            return
        self.hold()
        self.power = Power()
        Notify.init('Nightwatch')
        self.indicator = AyatanaAppIndicator3.Indicator.new(
            APP_ID, 'weather-clear-night',
            AyatanaAppIndicator3.IndicatorCategory.SYSTEM_SERVICES)
        self.indicator.set_title('Nightwatch')
        self.indicator.set_status(AyatanaAppIndicator3.IndicatorStatus.ACTIVE)
        menu = Gtk.Menu()
        self.toggle = Gtk.CheckMenuItem(label='Keep laptop awake')
        self.toggle.connect('toggled', self.on_toggle)
        menu.append(self.toggle)
        lid_item = Gtk.CheckMenuItem(label='Turn off Nightwatch when lid closes')
        lid_item.set_active(self.off_on_close)
        lid_item.connect('toggled', self.on_lid_preference)
        menu.append(lid_item)
        self.watch_lid()
        self.status = Gtk.MenuItem(label='Normal sleep behavior')
        self.status.set_sensitive(False)
        menu.append(self.status)
        self.battery_status = Gtk.MenuItem(label='Checking power…')
        self.battery_status.set_sensitive(False)
        menu.append(self.battery_status)
        menu.append(Gtk.SeparatorMenuItem())
        quit_item = Gtk.MenuItem(label='Quit Nightwatch')
        quit_item.connect('activate', lambda *_: self.quit())
        menu.append(quit_item)
        menu.show_all()
        self.indicator.set_menu(menu)
        action = Gio.SimpleAction.new('set-enabled', GLib.VariantType.new('b'))
        action.connect('activate', lambda _, value: self.toggle.set_active(value.get_boolean()))
        self.add_action(action)
        GLib.timeout_add_seconds(15, self.poll)
        self.poll()

    def notify(self, title, body, urgent=False):
        logging.info('%s: %s', title, body)
        notification = Notify.Notification.new(title, body, 'weather-clear-night')
        if urgent:
            notification.set_urgency(Notify.Urgency.CRITICAL)
        try:
            notification.show()
        except GLib.Error:
            logging.exception('Could not show notification')

    def on_lid_preference(self, item):
        enabled = item.get_active()
        if enabled == self.off_on_close:
            return
        try:
            if enabled:
                self.lid_setting.parent.mkdir(parents=True, exist_ok=True)
                self.lid_setting.touch()
            else:
                self.lid_setting.unlink(missing_ok=True)
        except OSError as error:
            item.set_active(self.off_on_close)
            self.notify('Could not save lid preference', str(error))
            return
        self.off_on_close = enabled

    def watch_lid(self):
        bus = self.power.system
        bus.signal_subscribe(
            UPOWER, 'org.freedesktop.DBus.Properties', 'PropertiesChanged',
            UPOWER_PATH, UPOWER, Gio.DBusSignalFlags.NONE, self.lid_changed)
        bus.signal_subscribe(
            LOGIN, LOGIN + '.Manager', 'PrepareForSleep', LOGIN_PATH, None,
            Gio.DBusSignalFlags.NONE, self.sleep_changed)
        self.refresh_lid()

    def lid_changed(self, bus, sender, path, interface, signal, params):
        _, changed, invalidated = params.unpack()
        if 'LidIsClosed' in changed:
            self.observe_lid(changed['LidIsClosed'])
        elif 'LidIsClosed' in invalidated:
            self.refresh_lid()

    def sleep_changed(self, bus, sender, path, interface, signal, params):
        # A close can race suspend. Check both before sleep and on resume.
        self.refresh_lid()

    def refresh_lid(self):
        try:
            result = self.power.system.call_sync(
                UPOWER, UPOWER_PATH, 'org.freedesktop.DBus.Properties', 'Get',
                GLib.Variant('(ss)', (UPOWER, 'LidIsClosed')),
                GLib.VariantType.new('(v)'), Gio.DBusCallFlags.NONE, 1000, None)
        except GLib.Error:
            logging.warning('Lid state unavailable')
            return
        self.observe_lid(result.unpack()[0])

    def observe_lid(self, closed):
        if type(closed) is not bool or closed == self.lid_closed:
            return
        self.lid_closed = closed
        if closed and self.off_on_close and self.power.enabled:
            # Use the manual off path so all awake-mode cleanup stays together.
            self.toggle.set_active(False)

    def on_toggle(self, item):
        if self.updating:
            return
        try:
            if item.get_active():
                on_battery, percentage = self.power.battery()
                if on_battery and percentage <= 5:
                    raise RuntimeError('Battery is at 5% or below. Plug in the charger first.')
                self.power.enable()
                self.last_reminder = 0
                self.low_warned = False
            else:
                self.power.disable()
        except Exception as error:
            logging.exception('Could not change awake mode')
            self.notify('Nightwatch could not change mode', str(error), True)
        self.update_toggle()
        self.poll()

    def update_toggle(self):
        self.updating = True
        self.toggle.set_active(self.power.enabled)
        self.updating = False
        self.status.set_label('Awake · lid sleep blocked' if self.power.enabled
                              else 'Normal sleep behavior')
        self.indicator.set_icon_full(
            'weather-clear' if self.power.enabled else 'weather-clear-night',
            'Nightwatch awake' if self.power.enabled else 'Nightwatch off')

    def poll(self):
        try:
            on_battery, percentage = self.power.battery()
            self.battery_status.set_label(
                f'{"On battery" if on_battery else "Plugged in"} · {percentage:.0f}%')
            if self.power.enabled and on_battery:
                if percentage <= 5:
                    self.power.disable()
                    self.update_toggle()
                    self.notify('Nightwatch switched off',
                        'Battery is critically low. Normal sleep behavior restored. Plug in the charger.', True)
                elif self.last_reminder == 0 or not self.was_on_battery or time.monotonic() - self.last_reminder >= 600:
                    self.notify('Plug in the charger',
                        f'Nightwatch is keeping your laptop awake. Battery: {percentage:.0f}%.')
                    self.last_reminder = time.monotonic()
                if percentage <= 20 and not self.low_warned and self.power.enabled:
                    self.notify('Nightwatch: low battery',
                        'Plug in the charger. Awake mode switches off at 5%.', True)
                    self.low_warned = True
            if not on_battery:
                self.low_warned = False
            self.was_on_battery = on_battery
        except Exception:
            logging.exception('Power status check failed')
            self.battery_status.set_label('Power status unavailable · check logs')
        return GLib.SOURCE_CONTINUE

    def do_shutdown(self):
        if self.power is not None:
            try:
                self.power.disable()
            except Exception:
                logging.exception('Release failed; connection exit will release blockers')
        Gtk.Application.do_shutdown(self)


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    app = Nightwatch()
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: (app.quit(), False)[1])
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, lambda: (app.quit(), False)[1])
    raise SystemExit(app.run())
