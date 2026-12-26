import unittest

from orientation import estimate


class OrientationTests(unittest.TestCase):
    def test_gravity_and_field_keep_sensor_frame(self):
        value = estimate(
            {'x_mg': 0, 'y_mg': 600, 'z_mg': 800, 'pitch_deg': 12.5, 'roll_deg': -3.0},
            {'x_uT': 10, 'y_uT': 20, 'z_uT': 40},
        )
        self.assertEqual(value['frame'], 'sensor')
        self.assertFalse(value['calibrated'])
        self.assertEqual(value['pitch_deg'], 12.5)
        self.assertEqual(value['roll_deg'], -3.0)
        self.assertIsNone(value['heading_deg'])
        self.assertEqual(value['gravity_mg'], 1000.0)
        self.assertEqual(value['magnetic_strength_uT'], 45.826)

    def test_missing_samples_are_not_invented(self):
        self.assertIsNone(estimate(None, None))
        value = estimate({'x_mg': 0, 'y_mg': 0, 'z_mg': 1000}, None)
        self.assertEqual(value['gravity_mg'], 1000.0)
        self.assertNotIn('magnetic_strength_uT', value)

    def test_boolean_and_nan_are_invalid(self):
        self.assertIsNone(estimate({'x_mg': True, 'y_mg': 0, 'z_mg': 1}, None))
        self.assertIsNone(estimate({'x_mg': float('nan'), 'y_mg': 0, 'z_mg': 1}, None))


if __name__ == '__main__':
    unittest.main()
