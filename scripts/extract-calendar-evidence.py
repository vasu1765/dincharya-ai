#!/usr/bin/env python3
"""Extract compact factual fixtures from three pinned public Panchang editions."""
import argparse
import calendar
from datetime import date, timedelta
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import ZipFile
from importlib.metadata import version

from pypdf import PdfReader


PAC = (
    ("2324",1945,date(2023,3,22),date(2024,3,21),"calibration",
     "38c50c8d11071369e895ec21e09120be49ab576f6a40334965da7eb22b7b8522"),
    ("2425",1946,date(2024,3,21),date(2025,3,22),"holdout",
     "e8aff02c95c47556e05ecab776fd2641ee6e5c4d2ec5f5d16652843c62546fb0"),
)
DRIK_HASH="2ec0b3eda6a7b6ac7c1a662fabb3e498b393fce4ebeafeb5968cb6632da834b0"
MONTHS=dict(zip(("Chaitra","Vaisakha","Jyaishtha","Ashadha","Sravana","Bhadra","Asvina",
                 "Kartika","Margasirsa","Pausha","Magha","Phalguna"),
                ("chaitra","vaishakha","jyeshtha","ashadha","shravana","bhadrapada","ashvina",
                 "kartika","margashirsha","pausha","magha","phalguna"),strict=True))
TITHIS=dict(zip(("Pratipad","Dvitiya","Tritiya","Chaturthi","Panchami","Shashthi","Saptami",
                 "Ashtami","Navami","Dasami","Ekadasi","Dvadasi","Trayodasi","Chaturdasi","Purnima"),
                range(1,16),strict=True))
TITHIS.update(Chaturti=4,Shasthi=6,Amavasya=15,Pratipada=1,Dwitiya=2,Dashami=10,
              Ekadashi=11,Dwadashi=12,Trayodashi=13,Chaturdashi=14)

JULIAN=re.compile(r"Julian\s*Day:\s*(\d+)\.5")
PAC_ROW=re.compile(r"Sunrise:\s*h\.\s*(\d+)-(\d+)\s+Sunset:.*?Tithi\s*:\s*\(([^)]+)\)\s*(.*?)Nakshatra",re.S)
PAC_EDGE=re.compile(r"([A-Za-z]+)\s+h\.\s*(\d+)-(\d+)")
DRIK_CLOCK=r"(\d\d:\d\d)"
DRIK_ROW=re.compile(
    rf"(?m)^(?:(\d{{1,2}})\n{DRIK_CLOCK}|{DRIK_CLOCK}\n(\d{{1,2}}))\n"
    rf"(?:\d{{1,2}}(?:,\s*\d{{1,2}})?)\n{DRIK_CLOCK}\n([A-Za-z]+)\s+(Shukla|Krishna)\s*$"
)


def read_pinned(path,sha):
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=sha:
        raise ValueError("public source digest mismatch")
    return raw


def ordinal(label, paksha):
    return TITHIS[label]+(15 if paksha=="Krishna" else 0)


def pac_rows(pdf,first,last):
    rows={}
    for page in pdf.pages[21:122]:
        text=page.extract_text()
        markers=list(JULIAN.finditer(text))
        for i,marker in enumerate(markers):
            day=date(1970,1,1)+timedelta(days=int(marker[1])-2440587)
            if not first<=day<last:
                continue
            content=text[marker.end():markers[i+1].start() if i+1<len(markers) else len(text)]
            m=PAC_ROW.search(content)
            if not m:
                raise ValueError(f"unparsed PAC daily row: {day}")
            *kind,name,paksha=m[3].split()
            assert kind in ([],["Mala"],["Suddha"]) and paksha in ("Sukla","Krishna")
            period=m[4].split("then")
            start_label=period[0].split()[0]
            current=ordinal(start_label,paksha)
            edges=[]
            for j,s in enumerate(period):
                boundary=PAC_EDGE.search(s)
                if not boundary:
                    assert len(period)==1 and "ahoratra" in s
                    continue
                ending=(current-1+j)%30+1
                assert TITHIS[boundary[1]]==(ending-1)%15+1
                hour,minute=map(int,boundary.groups()[1:])
                assert 0<=minute<60 and 0<=hour<31
                edges.append([ending%30+1,hour*60+minute])
            if day in rows:
                raise ValueError("duplicate PAC day")
            rows[day]=[day.isoformat(),int(m[1])*60+int(m[2]),current,MONTHS[name],
                       "adhika" if kind==["Mala"] else "ordinary",edges]
    expected=[first+timedelta(days=i) for i in range((last-first).days)]
    if sorted(rows)!=expected:
        raise ValueError("PAC daily coverage has gaps")
    return [rows[d] for d in expected]


def drik_rows(pdf):
    rows=[]
    for month in range(1,13):
        page=month*2-1
        readings=[]
        for match in DRIK_ROW.finditer(pdf.pages[page].extract_text()):
            day=int(match[1] or match[4])
            dawn=match[2] or match[3]
            readings.append((day,dawn,ordinal(match[6],match[7])))
        expected=list(range(1,calendar.monthrange(2023,month)[1]+1))
        groups=[readings[i:i+len(expected)] for i in range(len(readings))
                if [r[0] for r in readings[i:i+len(expected)]]==expected]
        if not groups:
            # The printed grid wraps would-be sixth-week final dates into the
            # blank first row, before the previous month's faded dates.
            for wrapped in (1,2):
                if [r[0] for r in readings[:wrapped]]!=expected[-wrapped:]:
                    continue
                for i in range(wrapped,len(readings)):
                    portion=readings[i:i+len(expected)-wrapped]
                    if i+len(portion)==len(readings) and [r[0] for r in portion]==expected[:-wrapped]:
                        groups.append(portion+readings[:wrapped])
        if len(groups)!=1:
            raise ValueError(f"unresolved Delhi day-grid layout: month={month}")
        rows.extend([date(2023,month,day).isoformat(),dawn,n] for day,dawn,n in groups[0])
    return rows


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("public_dir",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    if version("pypdf")!="6.1.1":
        raise ValueError("pin PDF extractor at 6.1.1")
    data={"schema":"published-calendar-grid-v1","time_zone":"Asia/Kolkata","editions":[]}
    for tag,saka,first,last,split,sha in PAC:
        name=f"EnglishRP{tag}.zip"
        with ZipFile(BytesIO(read_pinned(args.public_dir/name,sha))) as archive:
            pdf=PdfReader(BytesIO(archive.read(f"RP_{saka}SE.pdf")))
            rows=pac_rows(pdf,first,last)
        data["editions"].append(dict(source="IMD Positional Astronomy Centre",role=split,
            url="https://packolkata.imd.gov.in/download/"+name,sha256=sha,kind="pac_central",
            first=first.isoformat(),end=last.isoformat(),rows=rows))
    pdf=PdfReader(BytesIO(read_pinned(args.public_dir/"Delhi2023.pdf",DRIK_HASH)))
    data["editions"].append(dict(source="Drik Panchang",role="independent_delhi_check",
        url="https://www.drikpanchang.com/download/hindu-calendar/2023/delhi/purnimanta/Hindu-Calendar-2023.pdf",
        sha256=DRIK_HASH,kind="delhi_sunrise",rows=drik_rows(pdf)))
    args.output.write_text(json.dumps(data,ensure_ascii=True,separators=(",",":"))+"\n")


if __name__=="__main__":
    main()
