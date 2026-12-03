from unittest import TestCase

from cal005a_inventory import days
from cal006_inventory import END_EXTRA, FIRST_EXTRA, supplement


def rows():
    result = []
    for index, day in enumerate(days(FIRST_EXTRA,END_EXTRA),1):
        julian = day.toordinal()-719163+2440587
        result.append(f'<div class="modal fade" id="dayModal{index}">\n'
                      f'<p><strong>Julian Day:</strong> {julian}.5</p>\n'
                      '<p><strong>Sunrise:</strong> 6-03</p>\n'
                      '<p><strong>Tithi:</strong> (Phalguna Krishna) Dasami h. 24-46 then Ekadasi h. 26-52</p>\n')
    return "".join(result)+'<div class="modal fade" id="dayModal31"><p><strong>Tithi:</strong> -</p>'


class SupplementTests(TestCase):
    def test_uses_julian_dates_and_preserves_post_midnight_ist(self):
        records = supplement(rows().encode())
        self.assertEqual(len(records),30)
        self.assertEqual(records[0],["2027-03-22",363,25,"phalguna","ordinary",[[26,1486],[27,1612]]])
        self.assertEqual(records[-1][0],"2027-04-20")

    def test_rejects_missing_duplicate_or_mismatched_day(self):
        for wrong in (rows().replace('id="dayModal2"','id="dayModal1"'),
                      rows().replace("2461486.5","2461487.5"),
                      rows().replace('<strong>Sunrise:</strong> 6-03','<strong>Sunrise:</strong> 6-63',1)):
            with self.subTest():
                with self.assertRaises(ValueError):
                    supplement(wrong.encode())

    def test_rejects_nonconsecutive_endpoints(self):
        with self.assertRaises(ValueError):
            supplement(rows().replace("then Ekadasi", "then Dvadasi",1).encode())
