"""Independent PAC/Delhi inventory for ordinary monthly Purnimanta rules."""
from bisect import bisect_right
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import json

from cal004b_inventory import (DIAGNOSTIC, GUARD, MINUTE_ROUNDING, _ENGINE_ROOT,
                              cycle_number, require, stamp)
from dincharya.lunar_candidate import _rule, _window
from dincharya.lunar_persistence import digest

FILES = ("EnglishRP2627.zip", "delhi-2026-12.html", "delhi-2027-01.html",
         "delhi-2027-02.html", "delhi-2027-03.html", "Delhi2027.pdf")
ONE_DAY = timedelta(days=1)


def days(first, end):
    return (first+i*ONE_DAY for i in range((end-first).days))


def index(rows):
    indexed = {}
    for row in rows:
        day = date.fromisoformat(row[0])
        require(day not in indexed, "duplicate publisher civil day")
        indexed[day] = row[1:]
    return indexed


def edge_band(value):
    return value-MINUTE_ROUNDING[0], value+MINUTE_ROUNDING[1]


def distance_band(a, b):
    return max(0, (max(a[0], b[0])-min(a[1], b[1])).total_seconds()), max(
        abs((a[0]-b[1]).total_seconds()), abs((a[1]-b[0]).total_seconds()))


def disposition(start, end, dawns):
    """Decide only if every time in each supplied band gives the same result."""
    selected = []
    guarded = False
    for day, dawn in dawns:
        if dawn[1] < start[0]-timedelta(seconds=GUARD) or dawn[0] > end[1]+timedelta(seconds=GUARD):
            continue
        for edge in (start, end):
            lower, upper = distance_band(edge, dawn)
            if upper <= GUARD:
                guarded = True
            elif lower <= GUARD:
                return "unsupported", [], "publisher_rounding_straddles_sunrise_guard"
        if start[1] < dawn[0] and dawn[1] < end[0]:
            selected.append(day)
    if guarded:
        return "guarded", selected, "boundary_uncertainty"
    if not selected:
        return "skipped", [], "skipped_at_sunrise"
    if len(selected) > 1:
        return "repeated", selected, "repeated_requires_policy"
    return "selected", selected, "single_sunrise"


@dataclass(frozen=True)
class Interval:
    ordinal: int
    start: datetime
    end: datetime
    dawns: tuple
    row: dict
    blocker: str | None


def pinned_publications(public):
    manifest = (_ENGINE_ROOT/"independent-reference-sources.json").read_bytes()
    fixture = (_ENGINE_ROOT/"independent-calendar-references.json").read_bytes()
    accepted = json.loads((_ENGINE_ROOT/"independent-qualification-results.json").read_bytes())
    require((digest(manifest), digest(fixture)) ==
            (accepted["reference_manifest_sha256"], accepted["reference_fixture_sha256"]),
            "OC-001 source linkage mismatch")
    entries = {item["file"]:item for item in json.loads(manifest)["sources"]}
    extracted = {item["edition"]:item for item in json.loads(fixture)["sources"]}
    pinned = [entries[name] for name in FILES]
    records = [extracted[item["edition"]] for item in pinned]
    for item, record in zip(pinned, records, strict=True):
        require(digest((public/item["file"]).read_bytes()) == item["sha256"] == record["sha256"],
                "publication digest mismatch")
    return manifest, pinned, [record["extraction"] for record in records]


def evidence(public):
    manifest, pinned, extracted = pinned_publications(public)
    pac, *html, pdf = extracted
    return manifest, pinned, PublisherInventory(pac, html, pdf)


class PublisherInventory:
    def __init__(self, pac, html, pdf):
        self.pac = index(pac["rows"])
        self.pac_first = date.fromisoformat(pac["first"])
        self.pac_end = date.fromisoformat(pac["end"])
        require(self.pac_first < self.pac_end and sorted(self.pac) == list(days(self.pac_first, self.pac_end)),
                "invalid or incomplete PAC horizon")
        require(bool(html), "missing Delhi monthly grid")
        self.local = {}
        self.snapshots = []
        for grid in html:
            block = index(grid["rows"])
            require(not (self.local.keys() & block.keys()), "duplicate Delhi monthly source day")
            self.local.update(block)
            self.snapshots.append((date.fromisoformat(grid["selected_day"]), grid["labels"]))
        self.pdf = index(pdf["rows"])
        require(bool(self.pdf), "missing Delhi PDF grid")
        self.headings = pdf["displayed_purnimanta_months"]
        self.edges = sorted((stamp(day, minute), ordinal)
                            for day, row in self.pac.items() for ordinal, minute in row[4])
        self.times = [at for at, _ in self.edges]
        self.new_moons = [at for at, ordinal in self.edges if ordinal == 1]
        self.labels = {}

    def horizon(self):
        return dict(pac_first=self.pac_first.isoformat(), pac_end_exclusive=self.pac_end.isoformat(),
                    delhi_html_first=min(self.local).isoformat(), delhi_html_last=max(self.local).isoformat(),
                    delhi_pdf_first=min(self.pdf).isoformat(), delhi_pdf_last=max(self.pdf).isoformat())

    def label(self, moon):
        if moon not in self.labels:
            # Read explicit PAC Amanta labels from every applicable published
            # Central Station sunrise. They establish the month, not Delhi's dawn.
            i = bisect_right(self.new_moons, moon)
            close = self.new_moons[i] if i < len(self.new_moons) else stamp(self.pac_end)
            first, last = moon.date(), min(close.date()+ONE_DAY, self.pac_end)
            labels = {tuple(self.pac[d][2:4]) for d in days(first, last)
                      if edge_band(moon)[1] < stamp(d, self.pac[d][0]) < edge_band(close)[0]}
            require(len(labels) == 1, "ambiguous PAC month classification")
            self.labels[moon] = next(iter(labels))
        return self.labels[moon]

    def identity(self, ordinal, start, end, convention="purnimanta", *, intercalation="ordinary"):
        require(convention in ("amanta","purnimanta"), "unsupported independent calendar convention")
        require(intercalation in ("ordinary","adhika"), "unsupported independent month policy")
        midpoint = start+(end-start)/2
        i = bisect_right(self.new_moons, midpoint)
        require(0 < i < len(self.new_moons), "lunar interval lacks enclosing conjunctions")
        current, following = self.new_moons[i-1:i+1]
        current_cycle, following_cycle = cycle_number(current), cycle_number(following)
        require(following_cycle == current_cycle+1, "nonconsecutive conjunction identities")
        full = [at for at,n in self.edges if n == 16 and current < at < following]
        require(len(full) == 1 and (ordinal <= 15) == (midpoint < full[0]),
                "ambiguous full-moon or Paksha boundary")
        _, kind = self.label(current)
        require(kind==intercalation, "unsupported intercalary month")
        # The independent source labels the current intercalary lunation.
        # Adjacent ordinary Purnimanta Krishna conversion remains withheld
        # when it would need to step across the intercalary month.
        source_moon = current if convention=="amanta" or ordinal<=15 or kind=="adhika" else following
        month, canonical_kind = self.label(source_moon)
        require(canonical_kind==intercalation, "unsupported adjacent intercalary conversion")
        return month, current_cycle if source_moon==current else following_cycle

    def check_month_snapshots(self, first, end):
        checked = []
        for day, labels in self.snapshots:
            if not first <= day < end:
                continue
            dawn, ordinal = self.sunrise(day)
            i = bisect_right(self.times, dawn)-1
            require(self.edges[i][1] == ordinal, "month snapshot has inconsistent sunrise ordinal")
            start, finish = self.times[i:i+2]
            current = self.new_moons[bisect_right(self.new_moons, start+(finish-start)/2)-1]
            amanta, kind = self.label(current)
            purnimanta, _ = self.identity(ordinal, start, finish)
            require(labels == {"amanta":{"month":amanta, "intercalation":kind},
                               "purnimanta":{"month":purnimanta, "intercalation":kind}},
                    "Delhi month snapshot conflicts with PAC month mapping")
            checked.append(day.isoformat())
        require(checked, "no direct Delhi month snapshot inside window")
        return checked

    def sunrise(self, day):
        require(day in self.local, "missing Delhi sunrise day")
        local = self.local[day]
        if min(self.pdf) <= day <= max(self.pdf):
            require(day in self.pdf and local == self.pdf[day], "conflicting Delhi publisher formats")
        minutes, ordinal = local
        return stamp(day, minutes), ordinal

    def derive_window(self, first, end, convention="purnimanta"):
        _window(first, end)
        require(self.pac_first < first < end < self.pac_end, "window outside PAC transition horizon")
        require(min(self.pdf) <= first < end <= max(self.pdf)+ONE_DAY,
                "window outside Delhi PDF horizon")
        # The exact published sequence overlaps the civil window plus neighboring
        # sunrise days. Leave room for transitions and rounding at the edges.
        lower, upper = stamp(first-2*ONE_DAY), stamp(end+2*ONE_DAY)
        lo, hi = bisect_right(self.times, lower)-1, bisect_right(self.times, upper)
        require(lo >= 0 and hi < len(self.edges), "incomplete window transition brackets")
        span = self.edges[lo:hi+1]
        require(all(a < b and m == n%30+1 for (a,n),(b,m) in zip(span,span[1:])),
                "duplicate, missing or out-of-order PAC transition")
        by_ordinal = {n:[] for n in range(1,31)}
        for (start,n),(finish,_) in zip(span,span[1:]):
            if edge_band(finish)[1] <= stamp(first) or edge_band(start)[0] >= stamp(end):
                continue
            dawns = tuple((d, *self.sunrise(d)) for d in days(start.date()-ONE_DAY, finish.date()+2*ONE_DAY))
            status, matches, reason = disposition(edge_band(start), edge_band(finish),
                                                   [(d,edge_band(t)) for d,t,_ in dawns])
            anchor = matches[0] if matches else start.date()
            # A time band that crosses civil midnight cannot establish the
            # anchor for a withheld no-sunrise occurrence.
            if not matches and edge_band(start)[0].date() != edge_band(start)[1].date():
                status, reason = "unsupported", "publisher_rounding_straddles_civil_anchor"
            if not first <= anchor < end:
                if status == "unsupported":
                    by_ordinal[n].append(Interval(n,start,finish,dawns,{},reason))
                continue
            blocker = reason if status == "unsupported" else None
            # A guarded dawn can have either adjacent printed label. Away
            # from guards, the complete phase span must agree with the grid.
            if status in ("selected","repeated","skipped") and any(
                    (ordinal == n) != (d in matches) for d,_,ordinal in dawns):
                blocker = "PAC transitions conflict with Delhi sunrise ordinal"
            try:
                month, cycle = self.identity(n,start,finish,convention)
                displayed = month if convention=="purnimanta" else self.identity(n,start,finish)[0]
                require(displayed in self.headings[anchor.month-1], "Delhi month heading does not corroborate")
            except ValueError as exc:
                month, cycle, blocker = None, None, str(exc)
                status, reason = "unsupported", "unsupported_month_identity"
            row = dict(cycle=cycle, month=month, intercalation="ordinary", anchor=anchor.isoformat(),
                       status=status, reason=reason, day=anchor.isoformat() if status=="selected" else None)
            by_ordinal[n].append(Interval(n,start,finish,dawns,row,blocker))
        return by_ordinal


def rule(ordinal):
    return dict(frequency="monthly", ordinal=ordinal, month=None, convention="purnimanta",
                intercalation="ordinary", repeated="review", birth_basis="explicit_rule")


def inventory_for(typed_rule, by_ordinal):
    _rule(typed_rule)
    require(typed_rule == rule(typed_rule["ordinal"]), "unsupported independent inventory rule scope")
    occurrences = by_ordinal[typed_rule["ordinal"]]
    rows = [o.row for o in occurrences if o.row]
    blockers = sorted({o.blocker for o in occurrences if o.blocker})
    identities = [row["cycle"] for row in rows if row["cycle"] is not None]
    if len(set(identities)) != len(identities):
        blockers.append("duplicate lunation identity")
    if not any(row["day"] for row in rows):
        blockers.append("no usable selected occurrence")
    return rows, blockers
