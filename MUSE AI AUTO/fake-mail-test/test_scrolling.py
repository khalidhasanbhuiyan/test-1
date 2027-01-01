import unittest

from scrolling import wheel_steps


class ScrollingTests(unittest.TestCase):
    def test_small_touchpad_deltas_move_in_both_directions(self):
        self.assertEqual(wheel_steps(delta=1), -1)
        self.assertEqual(wheel_steps(delta=-1), 1)
        self.assertEqual(wheel_steps(delta=30), -1)
        self.assertEqual(wheel_steps(delta=-30), 1)

    def test_mouse_wheel_and_linux_buttons(self):
        self.assertEqual(wheel_steps(delta=120), -1)
        self.assertEqual(wheel_steps(delta=-240), 2)
        self.assertEqual(wheel_steps(button=4), -1)
        self.assertEqual(wheel_steps(button=5), 1)
        self.assertEqual(wheel_steps(), 0)
        self.assertEqual(wheel_steps(delta="??"), 0)
