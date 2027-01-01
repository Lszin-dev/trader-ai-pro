import unittest
from datetime import datetime, timezone, timedelta
from quote_timing import wait_for_fresh_quote

class FakeStream:
    def __init__(self, start, ticks, state="receiving"):
        self.start, self.ticks, self.state = start, ticks, state
    def current(self, now):
        available = [stamp for arrival,stamp in self.ticks if arrival <= now]
        if not available:
            return None
        stamp = max(available)
        age = (now-stamp).total_seconds()
        if not -2 <= age <= 15:
            return None
        return {"quote_timestamp":stamp.isoformat(),"quote_age_seconds":age}
    def snapshot(self, now):
        return {"state":self.state}

class QuoteTimingTests(unittest.TestCase):
    def setUp(self):
        self.start=datetime(2026,12,2,12,0,35,tzinfo=timezone.utc)
        self.elapsed=0.0
    def wait(self,stream,timeout=65,stop=None):
        return wait_for_fresh_quote(stream,timeout,clock=lambda:self.start+timedelta(seconds=self.elapsed),
            monotonic=lambda:self.elapsed,sleep=self.advance,stop_requested=stop)
    def advance(self,seconds):
        self.elapsed+=seconds
    def test_stale_quote_waits_for_next_fresh_tick(self):
        tick=self.start+timedelta(seconds=25)
        stream=FakeStream(self.start,[(self.start,self.start-timedelta(seconds=35)),(tick+timedelta(seconds=4),tick)])
        result=self.wait(stream)
        self.assertEqual(result["state"],"aligned")
        self.assertEqual(result["wait_seconds"],29)
        self.assertEqual(result["quote_age_seconds"],4)
    def test_old_data_never_becomes_fresh(self):
        stream=FakeStream(self.start,[(self.start,self.start-timedelta(seconds=30))])
        self.assertEqual(self.wait(stream,5)["state"],"timeout")
        self.assertEqual(self.elapsed,5)
    def test_recent_quote_too_close_to_minute(self):
        self.start=self.start.replace(second=50)
        tick=self.start+timedelta(seconds=10)
        stream=FakeStream(self.start,[(self.start,self.start),(tick+timedelta(seconds=3),tick)])
        self.assertEqual(self.wait(stream)["wait_seconds"],13)
    def test_unavailable_and_stop(self):
        stream=FakeStream(self.start,[],state="disconnected")
        self.assertEqual(self.wait(stream)["state"],"stream_unavailable")
        self.assertEqual(self.wait(stream,stop=lambda:True)["state"],"stopped")
        self.assertEqual(self.elapsed,0)
    def test_usable_quote_immediate(self):
        stream=FakeStream(self.start,[(self.start,self.start-timedelta(seconds=3))])
        self.assertEqual(self.wait(stream)["state"],"aligned")
        self.assertEqual(self.elapsed,0)

    def phase(self, stream, second=6, timeout=65):
        return wait_for_fresh_quote(stream, timeout, earliest_second=second,
            clock=lambda:self.start+timedelta(seconds=self.elapsed),
            monotonic=lambda:self.elapsed, sleep=self.advance)

    def test_wait_until_six_with_current_quote(self):
        self.start=self.start.replace(second=2)
        result=self.phase(FakeStream(self.start,[(self.start,self.start)]))
        self.assertEqual((result["wait_seconds"],result["quote_age_seconds"]),(4,4))

    def test_phase_rechecks_expired_quote(self):
        self.start=self.start.replace(second=1)
        tick=self.start+timedelta(seconds=7)
        stream=FakeStream(self.start,[(self.start,self.start-timedelta(seconds=5)),(tick,tick)])
        result=self.phase(stream)
        self.assertEqual((result["wait_seconds"],result["quote_age_seconds"]),(7,0))

    def test_phase_timeout_not_extended(self):
        self.start=self.start.replace(second=0)
        result=self.phase(FakeStream(self.start,[(self.start,self.start)]),timeout=3)
        self.assertEqual(result,{"state":"timeout","wait_seconds":3})

    def test_phase_respects_lead_at_rollover(self):
        self.start=self.start.replace(second=55)
        tick=self.start+timedelta(seconds=5)
        result=self.phase(FakeStream(self.start,[(self.start,self.start),(tick,tick)]))
        self.assertEqual(result["wait_seconds"],11)

    def test_phase_invalid_settings(self):
        for bad in (True, -1, 9, 3.5):
            with self.assertRaises(ValueError):
                self.phase(None,bad)
