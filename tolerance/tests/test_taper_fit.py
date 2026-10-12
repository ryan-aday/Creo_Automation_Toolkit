import unittest
import math
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import taper_fit as tf


class TestTaperFit(unittest.TestCase):
    def make(self):
        cfg = tf.sample_config()
        return cfg

    def test_identical_tapers_constant_clearance(self):
        p = {k: v['nominal'] for k, v in self.make()['parameters'].items()}
        p.update(shaft_half_angle_deg=2.0, hole_half_angle_deg=2.0,
                 radial_offset=0., axis_tilt_deg=0., axial_advance=0.)
        for q in (0., .2, .6, 1.):
            g = tf.geometry(p, q)
            self.assertAlmostEqual(g['diametric_clearance'], .2, places=10)

    def test_wall_thins_along_taper(self):
        p = {k: v['nominal'] for k, v in self.make()['parameters'].items()}
        w0 = tf.geometry(p, 0.)['wall_thickness']
        w1 = tf.geometry(p, 1.)['wall_thickness']
        self.assertAlmostEqual(w0 - w1,
                               p['engagement_length'] * math.tan(2 * math.pi / 180.), places=10)

    def test_worst_case_bounds_sampled(self):
        cfg = self.make(); cfg['monte_carlo_samples'] = 2000
        result, profile, samples = tf.run_analysis(cfg)
        self.assertTrue(all(samples['minimum_local_clearance'] >=
                            result['worst_case']['minimum_local_clearance'] - 1e-10))
        self.assertTrue(all(samples['maximum_local_clearance'] <=
                            result['worst_case']['maximum_local_clearance'] + 1e-10))
        self.assertTrue(all(samples['minimum_wall_thickness'] >=
                            result['worst_case']['minimum_wall_thickness'] - 1e-10))
        self.assertEqual(len(profile), cfg['profile_stations'])

    def test_rss_in_simple_case(self):
        cfg = self.make()
        for name, data in cfg['parameters'].items():
            data['lower'] = 0.; data['upper'] = 0.
        cfg['parameters']['shaft_od'].update(lower=-.03, upper=.03)
        cfg['parameters']['hole_entry_dia'].update(lower=-.04, upper=.04)
        cfg['parameters']['radial_offset'].update(nominal=0., lower=0., upper=0.)
        p, _ = tf.read_config(cfg)
        r = tf.rss_metrics(p, tf.param_values(p, 'midpoint'), 0., -1., 1.5)
        self.assertAlmostEqual(r['rss_3sigma_half_width'], math.hypot(.03, .04), places=12)

    def test_axial_advance_effect(self):
        p = {k: v['nominal'] for k, v in self.make()['parameters'].items()}
        p['radial_offset'] = p['axis_tilt_deg'] = 0.
        g0 = tf.geometry(p, 0.)['diametric_clearance']
        p['axial_advance'] += .1
        g1 = tf.geometry(p, 0.)['diametric_clearance']
        self.assertAlmostEqual(g1 - g0, -2*.1*math.tan(2 * math.pi/180), places=12)


if __name__ == '__main__':
    unittest.main()
