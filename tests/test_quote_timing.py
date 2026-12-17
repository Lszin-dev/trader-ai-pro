import unittest
from datetime import datetime, timezone, timedelta
from quote_timing import wait_for_fresh_quote, wait_for_candle_phase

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

    def test_phase_early_read_delayed_without_network(self):
        self.start=self.start.replace(second=1,microsecond=500000)
        result=wait_for_candle_phase(8, clock=lambda:self.start+timedelta(seconds=self.elapsed),
                       monotonic=lambda:self.elapsed,sleep=self.advance)
        self.assertEqual(result["state"],"delayed")
        self.assertEqual(result["wait_seconds"],6.5)

    def test_phase_late_read_never_waits_until_next_minute(self):
        result=wait_for_candle_phase(8,clock=lambda:self.start,monotonic=lambda:self.elapsed,sleep=self.advance)
        self.assertEqual(result["state"],"already_in_phase")
        self.assertEqual(self.elapsed,0)

    def test_phase_can_stop_and_invalid_parameter(self):
        result=wait_for_candle_phase(8,clock=lambda:self.start,monotonic=lambda:self.elapsed,
            sleep=self.advance,stop_requested=lambda:True)
        self.assertEqual(result["state"],"stopped")
        with self.assertRaises(ValueError):
            wait_for_candle_phase(60)

    def test_research_quote_alignment_respects_phase_and_freshness(self):
        self.start=self.start.replace(second=0)
        # At second 8 the original quote is stale, so wait for the new quote.
        stamp=self.start+timedelta(seconds=9)
        stream=FakeStream(self.start,[(self.start,self.start-timedelta(seconds=2)),(stamp,stamp)])
        result=wait_for_fresh_quote(stream,earliest_second=8,
            clock=lambda:self.start+timedelta(seconds=self.elapsed),
            monotonic=lambda:self.elapsed,sleep=self.advance)
        self.assertEqual(result["wait_seconds"],9)
        self.assertEqual(result["quote_age_seconds"],0)
