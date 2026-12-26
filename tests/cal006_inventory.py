"""Extend the pinned PAC inventory with the publisher's 1949 Chaitra supplement."""
import argparse
from datetime import date, timedelta
import json
from pathlib import Path
import re

from cal004b_inventory import encoded, require
from cal005a_batch import FIRST, run
from cal005a_inventory import PublisherInventory, days, pinned_publications
from prototypes.panchang.reference_extraction import MONTHS, ordinal, read_pinned

EXTRA = dict(file="pac-chaitra-1949.html",
             url="https://packolkata.imd.gov.in/panchang/en/chaitra2",
             sha256="08295af093b1abced86bc695aebd943fc7dba586800d42cf5808d6cc5b917b5e",
             edition="1949 Saka Era Chaitra supplement to the English Rashtriya Panchang")
FIRST_EXTRA, END_EXTRA = date(2027,3,22), date(2027,4,21)
# The pinned Delhi HTML ends on 31 March. Keep full neighboring sunrise
# coverage for the same validator used in CAL-005A.
EXTENDED_END = date(2027,3,29)
MODAL = re.compile(r'<div class="modal fade" id="dayModal(\d+)"')
JULIAN = re.compile(r"<strong>Julian Day:</strong>\s*(\d+)\.5</p>")
DAWN = re.compile(r"<strong>Sunrise:</strong>\s*(\d{1,2})[-:](\d\d)</p>")
TITHI = re.compile(r"<strong>Tithi:</strong>\s*([^<]+)</p>")
LABEL = re.compile(r"\((?:(Mala|Suddha|Shuddha) )?([A-Za-z]+) (Sukla|Krishna)\) (.+)")
ENDPOINT = re.compile(r"([A-Za-z]+) h\. (\d{1,2})-(\d\d)")


def _one(pattern, html, message):
    values = pattern.findall(html)
    require(len(values)==1,message)
    return values[0]


def supplement(raw):
    """Use each modal's Julian date, Central Station dawn and Tithi end times."""
    html = raw.decode("utf-8")
    markers = list(MODAL.finditer(html))
    require([int(m[1]) for m in markers]==list(range(1,32)), "missing or duplicate Chaitra source day")
    require(not JULIAN.search(html[markers[-1].end():]), "unexpected dated row after Chaitra day 30")
    result = []
    for i, expected in enumerate(days(FIRST_EXTRA, END_EXTRA)):
        section = html[markers[i].end():markers[i+1].start()]
        julian = int(_one(JULIAN,section,"missing or repeated Julian day"))
        day = date(1970,1,1)+timedelta(days=julian-2440587)
        require(day==expected,"published Julian day does not match Chaitra horizon")
        dawn_h, dawn_m = map(int,_one(DAWN,section,"missing Central Station dawn"))
        require(dawn_h<24 and dawn_m<60,"invalid Central Station dawn")
        label = LABEL.fullmatch(_one(TITHI,section,"missing or repeated daily Tithi"))
        require(label is not None,"unsupported or missing supplementary Tithi label")
        intercalary, month, paksha, periods = label.groups()
        require(month in MONTHS,"unrecognized supplementary month")
        edges = []
        current = None
        for interval in periods.split(" then "):
            ending = ENDPOINT.fullmatch(interval)
            require(ending is not None,"unrecognized supplementary Tithi endpoint")
            number = ordinal(ending[1],paksha)
            require(current is None or number==(current+len(edges)-1)%30+1,"nonconsecutive daily Tithi endpoints")
            current = number if current is None else current
            hour, minute = map(int,ending.groups()[1:])
            require(hour<31 and minute<60,"invalid supplementary Tithi minute")
            edges.append([number%30+1,hour*60+minute])
        result.append([day.isoformat(),dawn_h*60+dawn_m,current,MONTHS[month],
                       "adhika" if intercalary=="Mala" else "ordinary",edges])
    return result


def publications(public, supplementary):
    manifest, pins, extracted = pinned_publications(public)
    pac, *grids, pdf = extracted
    require(date.fromisoformat(pac["end"])==FIRST_EXTRA,"PAC supplement does not start after the pinned edition")
    supplement_rows = supplement(read_pinned(supplementary,EXTRA["sha256"]))
    sources = json.loads(manifest)
    sources["sources"].append(EXTRA)
    expanded = dict(pac, end=END_EXTRA.isoformat(), rows=[*pac["rows"],*supplement_rows])
    return encoded(sources), [*pins,EXTRA], PublisherInventory(expanded,grids,pdf)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("phase",choices=("inventory","candidate","qualify"))
    ap.add_argument("public",type=Path)
    ap.add_argument("supplementary",type=Path)
    ap.add_argument("wheels",type=Path)
    ap.add_argument("output",type=Path)
    a=ap.parse_args()
    run(a.phase,a.public,a.wheels,a.output,first=FIRST,end=EXTENDED_END,
        publications=lambda public:publications(public,a.supplementary))


if __name__=="__main__":
    main()
