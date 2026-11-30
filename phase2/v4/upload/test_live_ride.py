"""Floor changes in live mode (PROCESS-LOG entry 103): synthetic acc / pressure, pressure 3.3 s late as on the iPhone, a stub
place model (only the rules are tested). Run: python -m unittest test_live_ride.py   (a few seconds)"""
import unittest

import numpy as np

import live

LAG = 3.3


class Stub:
    models, kind = {4: 1, 5: 1}, 'stub'

    def vote_floor(self, *a, **k):
        return None


class Walk:
    """pressure = [(time, hPa)] joined by straight lines; moving = [(from, to)]; place(t) = what the model would say at t."""

    def __init__(self, pressure, moving=(), place=lambda t: 'canteen', floor=5, lag=LAG, p=1.0):
        self.tr = live.LiveTracker({'*': Stub(), 'iPhone19,2': Stub()}, 'iPhone19,2', floor, graph={})
        self.tr.arrival = lambda point, to: 'esca_down' if to == 4 else 'esca_up'
        self.windows, self.rows, self.lag = [], [], lag
        end = pressure[-1][0]
        t = np.arange(0, end, 0.02)
        rng = np.random.default_rng(1)
        z = 9.8 + rng.normal(0, 0.05, len(t))
        for a, b in moving:
            m = (t >= a) & (t < b)
            z[m] += 3 * np.sin(2 * np.pi * 1.8 * t[m])
        self.acc = np.c_[t, np.zeros(len(t)), np.zeros(len(t)), z]
        self.mag = np.c_[t, np.full(len(t), 20.0), np.zeros(len(t)), np.full(len(t), -30.0)]
        tb = np.arange(0, end, 1.0)
        self.baro = np.c_[tb, np.interp(tb, *zip(*pressure)) + rng.normal(0, 0.01, len(tb))]

        def guess(win, floor):
            self.tr.odd = False
            self.windows.append((self.now, float(win['acc'][0, 0]), floor))
            return [(place(self.now), p)]
        self.tr._guess = guess

    def run(self, at=None):
        prev = 0.0
        for now in np.arange(0.5, self.acc[-1, 0] + 0.5, 0.5):
            self.now = float(now)
            if at and at[0] == self.now:
                at[1](self.tr)
            ch = {'acc': self.acc[(self.acc[:, 0] > prev) & (self.acc[:, 0] <= now)], 'mag': self.mag[(self.mag[:, 0] > prev) & (self.mag[:, 0] <= now)],
                  'baro': self.baro[(self.baro[:, 0] > prev - self.lag) & (self.baro[:, 0] <= now - self.lag)]}
            self.tr.add({k: v for k, v in ch.items() if len(v)})
            self.rows.append((self.now, self.tr.update()))
            prev = now
        return self

    def switches(self):
        return [(t, st['floor']) for (t, st), (_, b) in zip(self.rows[1:], self.rows) if st['floor'] != b['floor']]

    def at(self, t):
        return next(st for x, st in self.rows if x >= t)


DOWN = [(0, 1000.0), (30, 1000.0), (42, 1000.55), (80, 1000.55)]
UP = [(0, 1000.5), (30, 1000.5), (42, 999.95), (80, 999.95)]


class RideTest(unittest.TestCase):
    def test_ride_standing_walking_up_down(self):
        for moving in ((), ((30, 42),), ((25, 60),)):
            for pressure, start, to in ((DOWN, 5, 4), (UP, 4, 5)):
                w = Walk(pressure, moving, floor=start).run()
                s = w.switches()
                self.assertEqual([f for _, f in s], [to], (moving, start, s))
                self.assertTrue(42 - 6 <= s[0][0] <= 42 + 5, (moving, start, s))           # within 5 s of the end of the ride
                self.assertEqual(w.at(s[0][0])['floor_seq'], 1)
                seen = next(t for t, st in w.rows if st['riding'])
                self.assertTrue(30 < seen < s[0][0], (moving, seen, s))                     # riding is known before the switch
                self.assertEqual(next(st for t, st in w.rows if st['riding'])['riding'], 'down' if to == 4 else 'up')

    def test_point_is_locked_then_arrives(self):
        w = Walk(DOWN, place=lambda t: 'canteen' if t < 30 else 'sr9').run()               # the model would hop to sr9 mid-ride
        sw = w.switches()[0][0]
        seen = next(t for t, st in w.rows if st['riding'])
        for t, st in w.rows:
            if seen <= t < sw:
                self.assertTrue(st['locked'], t)
                self.assertIsNone(st['dot'], t)
                self.assertIsNotNone(st['point'], t)
        held = [st['point'] for t, st in w.rows if seen <= t < sw]
        self.assertTrue(all(p == held[0] for p in held), held)                              # it never moves while riding
        self.assertEqual(w.at(sw)['point'], {'floor': 4, 'place': 'esca_down', 'guess': True})
        self.assertEqual(w.rows[-1][1]['point'], {'floor': 4, 'place': 'sr9', 'guess': False})   # the next confident place replaces it

    def test_unsure_place_never_replaces_the_arrival(self):
        w = Walk(DOWN, p=0.5).run()                                                         # nothing is ever lit
        self.assertEqual(w.rows[-1][1]['point'], {'floor': 4, 'place': 'esca_down', 'guess': True})   # entry 106: the ride itself names the escalator
        w = Walk(DOWN, moving=((0, 20),), place=lambda t: 'canteen')
        w.run()
        self.assertEqual(w.at(w.switches()[0][0])['point']['place'], 'esca_down')

    def test_fresh_stand_after_the_switch(self):
        w = Walk(DOWN).run()
        sw = w.switches()[0][0]
        late = [(t, first) for t, first, floor in w.windows if floor == 4]
        self.assertTrue(late and min(first for _, first in late) >= sw - 1e-6, (sw, late[:2]))   # no ride samples in a 4F guess
        self.assertTrue(all(t >= sw for t, _ in late))

    def test_first_guess_right_after_the_switch(self):
        for pressure, start in ((DOWN, 5), (UP, 4)):
            w = Walk(pressure, floor=start).run()
            sw = w.switches()[0][0]
            first = next(t for t, _, floor in w.windows if floor != start)
            self.assertLessEqual(first - sw, live.NAME_AFTER_S + live.POLL_S)

    def test_no_phantom_stop_on_the_old_floor(self):
        w = Walk([(0, 1000.0), (29, 1000.0), (30, 1000.55), (70, 1000.55)], moving=((20, 30),)).run()    # stairs, then standing
        self.assertEqual([s['floor'] for s in w.rows[-1][1]['stops']], [5, 4])

    def test_straight_back(self):
        for gap in (1, 5, 12, 40):
            back = [(0, 1000.0), (30, 1000.0), (42, 1000.55), (42 + gap, 1000.55), (54 + gap, 1000.0), (90 + gap, 1000.0)]
            w = Walk(back, moving=((42, 42 + gap),)).run()
            self.assertEqual([f for _, f in w.switches()], [4, 5], gap)

    def test_false_start_is_released(self):
        bump = [(0, 1000.0), (30, 1000.0), (34, 1000.2), (38, 1000.0), (90, 1000.0)]         # a door / lift wind, no floor change
        w = Walk(bump, place=lambda t: 'canteen' if t < 45 else 'sr9').run()
        self.assertEqual(w.switches(), [])
        self.assertTrue(any(st['riding'] for _, st in w.rows))
        self.assertFalse(w.rows[-1][1]['locked'])
        self.assertEqual(w.rows[-1][1]['point'], {'floor': 5, 'place': 'sr9', 'guess': False})

    def test_weather_drift_is_no_ride(self):
        w = Walk([(0, 1000.0), (300, 1000.3)], moving=((100, 110), (200, 210))).run()
        self.assertEqual((w.switches(), any(st['riding'] for _, st in w.rows)), ([], False))

    def test_connector_waits_then_moves(self):
        flat = [(0, 1000.0), (80, 1000.0)]
        w = Walk(flat, moving=((20, 24),), place=lambda t: 'esca_down' if t < 22 else 'sr9').run()
        moved = next(t for t, st in w.rows if st['point'] and st['point']['place'] == 'sr9')
        self.assertTrue(24 + live.LOCK_S <= moved <= 24 + live.LOCK_S + 6, moved)           # lit after 3 s, then LOCK_S without a ride
        self.assertTrue(all(st['locked'] for t, st in w.rows if 20.5 <= t < 27), 'locked while leaving the escalator')
        w = Walk(flat, moving=((20, 24),), place=lambda t: 'canteen' if t < 20 else 'sr9').run()   # not a connector: no wait
        moved = next(t for t, st in w.rows if st['point'] and st['point']['place'] == 'sr9')
        self.assertLessEqual(moved, 24 + live.LIT_AFTER_S + 2)

    def test_connector_ride_drops_the_mid_ride_place(self):
        w = Walk(DOWN, place=lambda t: 'esca_down' if t < 30 else 'sr9').run()
        for t, st in w.rows:
            if 10 <= t < w.switches()[0][0]:
                self.assertEqual(st['point'], {'floor': 5, 'place': 'esca_down', 'guess': False}, t)

    def test_floor_by_hand(self):
        w = Walk([(0, 1000.0), (60, 1000.0)])
        w.run(at=(30.0, lambda tr: tr.set_floor(4)))
        self.assertEqual(w.switches(), [(30.0, 4)])                                          # and it stays there
        self.assertEqual(w.rows[-1][1]['floor_seq'], 1)
        self.assertTrue(all(first >= 29.4 for _, first, floor in w.windows if floor == 4))

    def test_no_pressure_phone(self):
        w = Walk([(0, 1000.0), (40, 1000.0)], moving=((15, 20),), place=lambda t: 'esca_down' if t < 15 else 'sr9')
        w.baro = w.baro[:0]
        w.run()
        self.assertEqual((w.switches(), any(st['riding'] for _, st in w.rows)), ([], False))

    def test_new_play_clears_the_ride(self):
        w = Walk(DOWN[:2] + [(38, 1000.35)]).run()
        self.assertTrue(w.tr.state['riding'])
        w.tr.add({'acc': w.acc[:200]})                                                       # clock back at 0: a new phyphox play
        st = w.tr.update()
        self.assertEqual((st['riding'], st['locked'], st['floor']), (None, False, 5))


class EscalatorLock(unittest.TestCase):
    """Entry 106: the point locks to the escalator, not to what the place model says while riding."""

    def test_route_and_dot_lock_at_once(self):
        for aim, toward, want in (('esca_up', 'esca_up', 'esca_up'), (None, 'esca_up', 'lt1a'), ('esca_up', 'lt1b', 'lt1a')):
            w = Walk(UP, moving=((18, 28),), place=lambda t: 'lt1a' if t < 28 else 'lt2b', floor=4)

            def walk_to(tr, u=w.tr.update):
                tr.aim = aim if tr.session.floor == 4 else None
                if tr.walk_since is not None and tr.still_since is None:
                    tr.toward = toward
                return u()
            w.tr.update = lambda: walk_to(w.tr)
            w.run()
            self.assertEqual(w.at(29.5)[ 'point']['place'], want, (aim, toward))
            self.assertEqual(w.at(45)['floor'], 5)

    def test_dot_passes_the_escalator(self):
        """The dot runs a step too far (esca_up -> y4502) before the stand begins; leaving the escalator is not arriving."""
        for start, node, want in (('lt1b', 'esca_up', 'esca_up'), ('esca_up', 'esca_up', 'lt1b')):
            w = Walk(UP, moving=((18, 28),), place=lambda t: 'lt2b' if t >= 28 else 'lt1b', floor=4)

            class Dot:
                def __init__(self, *a): pass
                def update(self, steps, h): return node, 'y4502', 0.2
                def xy(self, pos): return None

            def update(tr, u=w.tr.update):
                tr.aim = 'esca_up' if tr.session.floor == 4 else None
                if tr.anchor and tr.walk_since is None:
                    tr.anchor = (4, start)
                return u()
            w.tr.update = lambda: update(w.tr)
            real, live.route.Dot = live.route.Dot, Dot
            try:
                w.run()
            finally:
                live.route.Dot = real
            self.assertEqual(w.at(29.5)['point']['place'], want, start)

    def test_ride_takes_the_point_to_its_escalator(self):
        for p, floor, place, away in ((UP, 4, 'esca_up', 5), (DOWN, 5, 'esca_down', 4)):
            w = Walk(p, place=lambda t: 'canteen' if floor == 5 else 'lt2b', floor=floor).run()
            riding = [st for _, st in w.rows if st['riding'] and st['floor'] == floor]
            self.assertTrue(riding)
            self.assertTrue(all(st['point'] == {'floor': floor, 'place': place, 'guess': False} for st in riding))
            self.assertEqual([f for _, f in w.switches()], [away])

    def test_at_the_lift_the_point_stays_there(self):
        w = Walk(UP, place=lambda t: 'lift_stairs5', floor=4).run()
        riding = [st['point']['place'] for _, st in w.rows if st['riding'] and st['floor'] == 4]
        self.assertTrue(riding and set(riding) == {'lift_stairs5'})

    def test_not_a_ride_gives_the_old_point_back(self):
        w = Walk([(0, 1000.0), (30, 1000.0), (34, 1000.2), (80, 1000.2)], place=lambda t: 'canteen').run()
        self.assertIn('esca_down', [st['point']['place'] for _, st in w.rows if st['point']])
        self.assertEqual(w.rows[-1][1]['point'], {'floor': 5, 'place': 'canteen', 'guess': False})
        self.assertEqual(w.switches(), [])


if __name__ == '__main__':
    unittest.main()
