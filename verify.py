"""Rebuild the dashboard's evidence from the public K21 result tables. Python 3.9+."""
import csv, hashlib, html, io, json, re, sys, urllib.request
from pathlib import Path

BASE = "https://storage.googleapis.com/k21-tally-archive/results/"
HERE = Path(__file__).resolve().parent
EXTRA = ["거소·선상투표", "관외사전투표", "재외투표", "잘못 투입·구분된 투표지"]
LABEL = ["시도 합계", "구시군 합계", "읍면동 소계", "관내사전투표", "일반 투표구"] + EXTRA

def check(test, msg):
    if not test:
        raise ValueError(msg)

def read_table(raw):
    text = raw.decode("utf-8")
    return [[html.unescape(re.sub("<[^>]+>", "", x)).strip()
             for x in re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.S)]
            for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", text, re.S) if "<td" in row]

def compute(get):
    hashes = {}
    def source(name):
        raw = get(name)
        hashes[name] = hashlib.sha256(raw).hexdigest()
        return raw
    src = source("results.csv")
    records = list(csv.reader(io.StringIO(src.decode("utf-8-sig"))))
    header = records.pop(0)
    check(header[:6]+header[11:]==["시도","구시군","읍면동","투표구","선거인수","투표수","계","무효","기권"], "column contract")
    def metrics(row):
        check(len(row)==14, "width")
        return [int(x.replace(",", "")) for x in row[4:]]
    for n, row in enumerate(records, 2):
        x = metrics(row)
        check(x[0]==x[1]+x[9] and x[1]==x[7]+x[8] and x[7]==sum(x[2:7]), f"arithmetic at CSV {n}")
    root = source("index.html")
    pages = re.findall(r"""href=['"]([a-z]+\.html)['"]""",root.decode())
    check(len(pages)==len(set(pages))==17, "province links")
    web = read_table(root)
    check(records[0][:2]==["전국","합계"] and len(web)==1 and metrics(web[0])==metrics(records[0]), "national table")
    def group(title,n,link=""):
        return dict(name=title,first=n,last=n,url=link,count=[0]*9,votes=[0]*9,
                    lines=[[] for _ in LABEL],total=metrics(records[n-2]))
    nation = group("전국",2,"index.html")
    areas = [nation]
    pos = 1
    checked = 0
    def reconcile(parent, children):
        nonlocal checked
        n = parent["first"]
        check(children and [sum(col) for col in zip(*children)]==parent["total"], f"parent balance at CSV {n}")
        checked += 1
    for page in pages:
        rows = read_table(source(page))
        region = group(rows[0][0], pos+2, page)
        areas.append(region)
        districts, details, parts, extra = [], [], [], []
        district = town = None
        for j, row in enumerate(rows):
            n = pos+2
            raw = records[pos]
            x = metrics(raw)
            a,b,d,e = raw[:4]
            check(row[0] in ("",a) and row[1] in ("",b) and row[2:4]==[d,e] and x==metrics(row), f"{page} row {j+1}, CSV {n}")
            check(a==region["name"], f"province context {n}")
            if j==0:
                check(b.startswith("합계") and not d and not e, f"province {n}")
                kind = 0
            elif d=="합계" and not e:
                check(district is None and b and row[1]==b, f"district {n}")
                kind = 1
                district = group(b,n)
                districts.append(x)
                details,extra = [],[]
            else:
                check(district and b==district["name"], f"district context {n}")
                if e=="소계" or d==EXTRA[-1]:
                    if town:
                        reconcile(town,parts)
                        town = None
                if e=="소계":
                    check(d and extra==EXTRA[:3], f"town {n}")
                    kind=2
                    town=group(d,n)
                    parts=[]
                    details.append(x)
                elif not e and d in EXTRA:
                    kind=5+EXTRA.index(d)
                    extra.append(d)
                    details.append(x)
                    if kind==8:
                        check(extra==EXTRA, f"special rows {n}")
                        reconcile(district,details)
                        district=None
                else:
                    check(town and not d and e, f"leaf {n}")
                    kind=3 if e=="관내사전투표" else 4
                    parts.append(x)
            for g in (nation,region):
                g["count"][kind]+=1
                g["votes"][kind]+=x[1]
                g["last"]=n
                if g is region:
                    g["lines"][kind].append(n)
            pos+=1
        check(not district and not town, f"incomplete {page}")
        reconcile(region,districts)
    check(pos==len(records), "unmatched CSV rows")
    reconcile(nation, [r["total"] for r in areas[1:]])
    for g in areas:
        v=g["votes"]
        check(v[0]==v[1]==sum(v[3:])==v[2]+sum(v[5:])==g["total"][1], g["name"])
        t=g["total"]
        g["total"]=[t[0],t[1],t[7],t[8],t[9]]
        if g is not nation:
            g["lines"]=[",".join(str(n) for n in ns) for ns in g["lines"]]
        else:
            del g["lines"]
    return dict(areas=areas,hashes=hashes,labels=LABEL,checks=checked)

def public(name):
    with urllib.request.urlopen(BASE+name,timeout=40) as f:
        return f.read(12000001)

def check_controls(folder):
    def testcase(kind):
        def get(name):
            raw = (folder/name).read_bytes()
            if name!="results.csv":
                return raw
            data = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
            n=next(i for i,r in enumerate(data) if r[3]=="관내사전투표")
            if kind=="one":
                data[n][5]=str(int(data[n][5])+1)
            elif kind=="dup":
                data.insert(n,data[n][:])
            elif kind=="swap":
                data[n][6],data[n][7]=data[n][7],data[n][6]
            out=io.StringIO()
            csv.writer(out).writerows(data)
            return out.getvalue().encode()
        try:
            compute(get)
        except ValueError as exc:
            check(("arithmetic" if kind=="one" else "CSV") in str(exc),f"unexpected failure {exc}")
            print("synthetic",kind,"rejected:",exc)
            return
        raise AssertionError("unexpected acceptance "+kind)
    for kind in ("one","dup","swap"):
        testcase(kind)

if __name__=="__main__":
    directory=Path(sys.argv[1]) if len(sys.argv)>1 else None
    got=compute((lambda n:(directory/n).read_bytes()) if directory else public)
    target=(HERE/"index.html").read_text(encoding="utf-8")
    embedded=json.loads(target.split('<script type="application/json" id="facts">',1)[1].split("</script>",1)[0])
    check(got["hashes"]==embedded["hashes"], "source bytes changed, review before reuse")
    check(got==embedded, "dashboard data mismatch")
    print("MATCH",got["checks"],got["areas"][0]["votes"])
    if directory and "--controls" in sys.argv:
        check_controls(directory)
