from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from cal004b_inventory import IST
from cal007_anniversary import event_basis


class AnniversaryEvidenceTests(TestCase):
    def setUp(self):
        self.start=datetime(2026,1,10,8,tzinfo=IST)
        self.end=self.start+timedelta(days=1)
        self.dawn=self.start-timedelta(hours=2)
        self.ref=SimpleNamespace(
            times=[self.start-timedelta(days=1),self.start,self.end],
            edges=[(self.start-timedelta(days=1),22),(self.start,23),(self.end,24)],
            sunrise=Mock(return_value=(self.dawn,22)),
            identity=Mock(side_effect=lambda n,a,b,c,**opts: (
                ("pausha",321) if c=="amanta" else ("magha",322))),
        )

    def test_event_instant_and_sunrise_are_distinct_parameters(self):
        event=self.start+timedelta(hours=4)
        day=event_basis(self.ref,event,"sunrise","amanta")
        exact=event_basis(self.ref,event,"instant","purnimanta")
        self.assertEqual((day["rule"]["ordinal"],day["historical_cycle"]),(22,321))
        self.assertEqual((exact["rule"]["ordinal"],exact["rule"]["month"],exact["historical_cycle"]),
                         (23,"magha",322))

    def test_unset_basis_transport_and_uncertain_time_are_withheld(self):
        for event,basis in ((self.start,None),(self.start.replace(tzinfo=None),"instant"),
                            (self.start+timedelta(seconds=290),"instant")):
            with self.assertRaises(ValueError):
                event_basis(self.ref,event,basis,"amanta")
        self.ref.identity.assert_not_called()

    def test_conflicting_independent_sunrise_is_withheld(self):
        self.ref.sunrise.return_value=(self.dawn,23)
        with self.assertRaisesRegex(ValueError,"conflicts with PAC"):
            event_basis(self.ref,self.start,"sunrise","amanta")
        self.ref.identity.assert_not_called()
