"""Independent check of the 2028 lunar record with PyEphem (VSOP87/ELP), not the project's engine."""
import ephem,json,glob,math,sys
from datetime import datetime,timedelta
from collections import Counter
B=sys.argv[1]; IST=timedelta(hours=5,minutes=30); T=2*math.pi
def lon(b,t): x=b(t,epoch=t); return float(ephem.Ecliptic(ephem.Equatorial(x.g_ra,x.g_dec,epoch=t),epoch=t).lon)
def elong(t): return ((lon(ephem.Moon,t)-lon(ephem.Sun,t))%T)/T*30
o=ephem.Observer(); o.lat,o.lon,o.elevation,o.pressure,o.horizon='28.6139','77.2090',0,0,'-0:50'
def rise(d): o.date=ephem.Date(datetime(d.year,d.month,d.day)-IST); return o.next_rising(ephem.Sun(),use_center=True)
def cross(t,k):                       # time near t at which the elongation is k (tithis)
    for _ in range(12):
        e=(elong(t)-k+15)%30-15; t=ephem.Date(t-e*0.9843)
    return t
M="chaitra vaishakha jyeshtha ashadha shravana bhadrapada ashvina kartika margashirsha pausha magha phalguna".split()
days=[datetime(2027,11,20)+timedelta(n) for n in range(450)]; sun={d:rise(d) for d in days}; el={d:elong(sun[d]) for d in days}
new=[]; d=days[0]
while d<days[-1]:
    t=cross(ephem.Date(d),0)
    if not new or t-new[-1]>5: new.append(t)
    d+=timedelta(29.53)
new=[t for t in new if ephem.Date(days[2])<t<ephem.Date(days[-3])]; want={}
for a,b in zip(new,new[1:]):
    s=(math.degrees(lon(ephem.Sun,a))-24.24)%360; month=M[(int(s//30)+1)%12]
    for n in range(1,31):
        t0,t1=cross(ephem.Date(a+(n-1)*.9843),n-1),cross(ephem.Date(a+n*.9843),n%30)
        inside=[x for x in days if t0<=sun[x]<t1]
        near=min(abs(sun[x]-t)*86400 for t in(t0,t1) for x in days if abs(sun[x]-t)<1)
        want.setdefault(n,[]).append((t0,t1,month,inside,near))
bad=[]; diff=Counter(); n_rows=0; margins=[]; own_d=[]; far=[]
for f in sorted(glob.glob(B+"/*.profile")):
    p=json.load(open(f)); base=f.split("/")[-1][:-8]; conv,n=base.rsplit("-",1); n=int(n)
    for r in p["forecasts"]:
        n_rows+=1; a=datetime.fromisoformat(r["anchor"])
        c=min(want[n],key=lambda w:abs((w[0]+w[1])/2-ephem.Date(a)))
        t0,t1,month,inside,near=c
        if conv=="purnimanta" and n>15: month=M[(M.index(month)+1)%12]
        kind="selected" if len(inside)==1 else "skipped" if not inside else "repeated"
        got=r["status"]; diff[got,kind,near<300]+=1
        if got=="selected":
            own=min(abs(sun[inside[0]]-t)*86400 for t in (t0,t1)); margins.append(abs(r['margin_seconds']-near)); own_d.append(abs(r['margin_seconds']-own)); far.append((r['margin_seconds']-near,base,r['day'],round(near),round(own),r['margin_seconds']))
            if kind!="selected" or inside[0]!=datetime.fromisoformat(r["day"]) or near<300 or month!=r["month"]: bad.append((base,r,kind,[str(x)[:10] for x in inside],round(near),month))
        elif got=="guarded":
            if near>=300: bad.append((base,r,round(near)))
        elif got!=kind: bad.append((base,r,kind,round(near)))
print("rows",n_rows,"| status (record, recomputed, within 5 min of sunrise):",dict(diff)); print("largest margin difference",round(max(margins)),"s"); print("disagreements",len(bad)); [print(b) for b in bad[:12]]

print('against own sunrise only: largest',round(max(own_d)),'s'); far.sort(); print(far[0],far[-1]); print('smallest recomputed margin',min(x[3] for x in far))
