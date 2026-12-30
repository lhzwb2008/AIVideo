"""Temporal regression tests independent of fonts, Chrome, model calls and codecs."""
import copy
import unittest

if __package__:
    from . import motion
else:
    import motion


class MotionTests(unittest.TestCase):
    keys = [[0, 230, 380, 390, -9, 100], [58, 450, 410, 566, 5, 100], [100, 535, 360, 490, 0, 100]]

    def track(self, action, keys=None, duration=5.35, **options):
        layer = dict(kind="paint", keys=keys or self.keys, action=action, when=50, **options)
        return motion.trajectory(layer, duration)

    def test_travel_cannot_drive_secondary_frequency(self):
        fixed = [[k[0], 250, 250, *k[3:]] for k in self.keys]
        for action, axis in [("swing", 3), ("hover", 1), ("drift", 0)]:
            base = self.track("hold")
            moving = self.track(action)
            still = self.track(action, fixed)
            ref = self.track("hold", fixed)
            for frame in range(161):
                u = frame/160
                self.assertAlmostEqual(moving(u)[axis]-base(u)[axis], still(u)[axis]-ref(u)[axis])

    def test_original_two_jitter_cases(self):
        contract = [[0,670,440,560,6,100],[56,480,417,535,-7,100],[100,368,363,492,3,100]]
        for keys, duration in [(contract, 5.3), (self.keys, 5.35)]:
            sample = self.track("swing", keys, duration)
            angles = [sample(i/(30*duration))[3] for i in range(int(30*duration))]
            steps = [b-a for a,b in zip(angles, angles[1:])]
            self.assertLess(max(map(abs, steps)), .5)
            self.assertLessEqual(sum(a*b < 0 for a,b in zip(steps, steps[1:])), 4)

    def test_monotone_through_key_and_no_overshoot(self):
        f = self.track("hold")
        eps = 1e-5
        before, at, after = [f(.58+d) for d in (-eps, 0, eps)]
        self.assertAlmostEqual(at[0], 450)
        self.assertGreater((at[0]-before[0])/eps, 100)
        for a,b,c in zip(before[:5],at[:5],after[:5]):
            self.assertLess(abs(a-2*b+c)/eps, .1)
        for n in range(201):
            x,y,w,r,alpha,_ = f(n/200)
            self.assertTrue(230 <= x <= 535 and 360 <= y <= 410 and 390 <= w <= 566)
            self.assertTrue(-9 <= r <= 5 and alpha == 100)

    def test_short_spike_borrows_from_hold_and_returns_to_rest(self):
        keys = [[0,250,360,480,0,100],[49,250,360,480,0,100],[50,650,360,480,0,100],[100,650,360,480,0,100]]
        f = self.track("shake", keys, 4)
        x = [f(n/120)[0] for n in range(121)]
        self.assertLess(max(abs(a-b) for a,b in zip(x, x[1:])), 46)
        self.assertEqual((x[0], x[60], x[-1]), (250,650,650))
        self.assertAlmostEqual(f(.5)[2],492)
        self.assertAlmostEqual(f(1)[2],480)

    def test_time_based_effects_and_legacy_shake(self):
        keys = [[0,450,380,450,0,100],[100,450,380,450,0,100]]
        for action in ["shake","bounce","pulse","hit","fall","fold"]:
            short, long = [self.track(action, keys, s) for s in (2, 7)]
            for dt in [-.25, -.1, 0, .05, .2]:
                a, b = short(.5+dt/2), long(.5+dt/7)
                for v, w in zip(a,b):
                    self.assertAlmostEqual(v,w)
                self.assertEqual(a[0],450)

    def test_paper_settles_but_ball_rebounds(self):
        layer = dict(action="bounce", when=40, keys=[
            [0,205,533,320,-5,100], [38,395,533,320,0,100], [100,395,533,320,0,100]])
        for kind in ("cash", "contract", "report", "pick", "calendar", "tag"):
            sample = motion.trajectory(dict(layer, kind=kind), 4.7)
            ys = [sample(i/141)[1] for i in range(142)]
            self.assertLess(ys[0], ys[-1])
            self.assertEqual(ys, sorted(ys))
            self.assertEqual(set(ys[57:]), {533})
        ball = motion.trajectory(dict(layer, kind="ball"), 4.7)
        self.assertGreater(ball(.4)[1], ball(.45)[1])
        self.assertEqual(ball(.4)[1], ball(.6)[1])

    def test_baked_samples_are_repeatable_and_keep_the_source(self):
        layer = dict(kind="contract", action="swing", keys=copy.deepcopy(self.keys))
        board = dict(fps=30, shots=[dict(start=3, end=8.35, layers=[layer])])
        motion.prepare(board)
        track = layer["track"]
        self.assertGreaterEqual(len(track),321)
        self.assertNotEqual(track[0],track[-1])
        motion.prepare(board)
        self.assertEqual(layer["track"],track)
        self.assertEqual(self.keys,layer["keys"])
