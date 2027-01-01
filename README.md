# Nightwatch

Your laptop shouldn't go to sleep halfway through an agent run.

I built Nightwatch because I wanted to leave agents working, close the lid, and
come back to their results. With a switch in the tray, and a reminder to plug in
the charger before the battery becomes the next problem.

Click the moon in the top panel. Turn on **Keep laptop awake**. The icon becomes
a sun, and Nightwatch blocks automatic suspend and lid-close sleep. You can still
lock the screen and let it turn off. Turn the switch off when you're done.

To end awake mode on lid close, check **Turn off Nightwatch when lid closes**.
This preference starts unchecked and persists across restarts. It works on AC
and battery. Nightwatch stays in the tray and leaves sleep to your normal power
settings. Opening the lid leaves awake mode off.

Built for Pop!_OS / GNOME with an AppIndicator tray. Other desktops aren't tested.

## The battery still matters

Turn it on while unplugged and you'll get a charger reminder. Unplug it while
it's on and you'll get another. Nightwatch checks power every 15 seconds and
repeats the reminder every ten minutes while you're on battery.

At 20%, it sends an urgent warning. At 5%, it switches awake mode off and lets
your normal power settings take over. It doesn't force the laptop to suspend.
Your desktop notification settings can silence the reminders.

Awake mode starts off after login or a restart. Quitting the app releases its
sleep blockers. It never rewrites your power settings.

## Install

Requires Python 3, PyGObject, GTK 3, Ayatana AppIndicator, libnotify, systemd,
UPower, and GNOME SessionManager. On Ubuntu / Pop!_OS:

```sh
sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-ayatanaappindicator3-0.1 gir1.2-notify-0.7
git clone https://github.com/itse4elhaam/nightwatch.git
cd nightwatch
./install.sh
```

The app lives in `~/.local/share/nightwatch`. The installer adds a user service,
an app launcher, and login autostart. Run it again after pulling updates.
The app and installer don't need sudo.

## What's keeping it awake?

Systemd inhibitors block sleep, idle handling, and the lid switch. A GNOME
session inhibitor also blocks suspend. Both are held while the switch is on
and released when it's off.

This keeps the machine running. Your agents still need to stay running in their
own sessions. Forced suspend, shutdown, and an empty battery can interrupt them.

To check the service and its blockers:

```sh
systemctl --user status nightwatch
journalctl --user -u nightwatch -n 50
systemd-inhibit --list
```

For scripts, enable or disable the same tray switch through GApplication:

```sh
gapplication action io.github.itse4elhaam.Nightwatch set-enabled true
gapplication action io.github.itse4elhaam.Nightwatch set-enabled false
```

## Uninstall

```sh
systemctl --user stop nightwatch.service
rm -f ~/.config/autostart/nightwatch.desktop
rm -f ~/.local/share/applications/nightwatch.desktop
rm -f ~/.config/systemd/user/nightwatch.service
rm -rf ~/.local/share/nightwatch
systemctl --user daemon-reload
```

## Verification

Run `/usr/bin/python3 -m unittest discover -s tests -v` from a live GNOME session.
It checks that both sleep blockers are acquired and released, and that enabling
twice doesn't leave an extra blocker behind. It doesn't suspend your machine.

To check the whole thing, enable awake mode, lock the screen, and leave it idle
past your suspend timeout. Then check it with the lid closed. Those checks need
real hardware; passing the integration test alone doesn't prove them.

## License

MIT. See [LICENSE](LICENSE).
