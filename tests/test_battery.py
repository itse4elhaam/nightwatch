"""Battery policy without draining or unplugging the real laptop."""
from types import SimpleNamespace
import unittest

from nightwatch import Nightwatch


class BatteryPolicy(unittest.TestCase):
    def state(self, percentage, previously_on_battery=True):
        messages = []
        power = SimpleNamespace(enabled=True, battery=lambda: (True, percentage))
        power.disable = lambda: setattr(power, 'enabled', False)
        state = SimpleNamespace(
            power=power, last_reminder=0, was_on_battery=previously_on_battery,
            low_warned=False, battery_status=SimpleNamespace(set_label=lambda _: None),
            update_toggle=lambda: None,
            notify=lambda title, body, *args: messages.append(title))
        return state, messages

    def test_enabling_on_battery_reminds_immediately_without_repeating_each_poll(self):
        state, messages = self.state(80)
        Nightwatch.poll(state)
        Nightwatch.poll(state)
        self.assertEqual(messages, ['Plug in the charger'])
        self.assertTrue(state.power.enabled)

    def test_disconnect_reminds_even_after_a_recent_reminder(self):
        state, messages = self.state(80, previously_on_battery=False)
        import time
        state.last_reminder = time.monotonic()
        Nightwatch.poll(state)
        self.assertIn('Plug in the charger', messages)

    def test_low_battery_warns_but_critical_battery_releases_sleep(self):
        state, messages = self.state(20)
        Nightwatch.poll(state)
        self.assertIn('Nightwatch: low battery', messages)
        self.assertTrue(state.power.enabled)
        state.power.battery = lambda: (True, 5)
        Nightwatch.poll(state)
        self.assertFalse(state.power.enabled)
        self.assertIn('Nightwatch switched off', messages)
