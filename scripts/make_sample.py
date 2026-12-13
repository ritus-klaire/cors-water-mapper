"""Generate data/village_water_assets_sample.csv (synthetic, fictional village near Tirupati).
Flags are NOT written here; the QA engine computes them on ingest."""
import csv, math
from pathlib import Path

def hav(a, b):
    R = 6371000.0
    p1, p2 = math.radians(a[1]), math.radians(b[1])
    dl = math.radians(b[0] - a[0]); dp = p2 - p1
    h = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*R*math.asin(math.sqrt(h))

# (id, type, (lon, lat), method, acc, date, by, material, dia, year, cond)
P = [
 ("W-S01","source",(79.4000,13.6000),"cors_rtk",0.03,"2026-08-12","survey_team_a","RCC",None,2016,"good"),
 ("W-P01","pump",(79.4008,13.6004),"cors_rtk",0.04,"2026-08-12","survey_team_a","steel",100,2018,"good"),
 ("W-T01","tank",(79.4020,13.6012),"dgps",0.45,"2026-08-13","survey_team_a","RCC",None,2017,"fair"),
 ("W-V01","valve",(79.4032,13.6010),"cors_rtk",0.05,"2026-08-13","survey_team_a","cast_iron",100,2018,"good"),
 ("W-V02","valve",(79.4044,13.6006),"handheld_gps",0.80,"2026-08-14","survey_team_b","cast_iron",80,2019,"fair"),
 ("W-V03","valve",(79.404403,13.600603),"handheld_gps",0.90,"2026-08-14","survey_team_b","cast_iron",80,2019,"fair"),
 ("W-M01","meter",(79.4056,13.6002),"dgps",0.50,"2026-08-14","survey_team_b","brass",25,2022,"good"),
 ("W-M02","meter",(79.4040,13.6024),"digitized_from_map",12.0,"2026-08-15","desk_review",None,None,None,None),
]
L = [  # lines: id, from, to, method, acc, date, by, material, dia, year, cond
 ("W-L01","W-S01","W-P01","cors_rtk",0.05,"2026-08-12","survey_team_a","steel",100,2018,"good"),
 ("W-L02","W-P01","W-T01","cors_rtk",0.05,"2026-08-12","survey_team_a","steel",100,2018,"good"),
 ("W-L03","W-T01","W-V01","dgps",0.50,"2026-08-13","survey_team_a","cast_iron",100,2018,"good"),
 ("W-L04","W-V01","W-V02","handheld_gps",0.90,"2026-08-14","survey_team_b","cast_iron",80,2019,"fair"),
 ("W-L05","W-V02","W-M01","handheld_gps",12.0,"2019-03-20","survey_team_old","PVC",63,2015,"poor"),
 ("W-L06","W-V01","W-M02","dgps",0.60,"2026-08-15","survey_team_b","PVC",50,2020,"good"),
]
pts = {p[0]: p[2] for p in P}
rows = []
H = ["record_type","asset_id","asset_type","geometry_wkt","survey_method","accuracy_m","surveyed_at","surveyed_by",
     "material","diameter_mm","install_year","condition","edge_id","from_asset","to_asset","length_m","pipeline_asset"]
def w(**k): return {h: k.get(h, "") for h in H}
for p in P:
    rows.append(w(record_type="asset", asset_id=p[0], asset_type=p[1], geometry_wkt=f"POINT({p[2][0]} {p[2][1]})",
      survey_method=p[3], accuracy_m=p[4], surveyed_at=p[5], surveyed_by=p[6], material=p[7] or "",
      diameter_mm=p[8] or "", install_year=p[9] or "", condition=p[10] or ""))
lens = {}
for l in L:
    a, b = pts[l[1]], pts[l[2]]
    mid = ((a[0]+b[0])/2, (a[1]+b[1])/2 + 0.00003)
    lens[l[0]] = round(hav(a, mid) + hav(mid, b), 1)
    rows.append(w(record_type="asset", asset_id=l[0], asset_type="pipeline",
      geometry_wkt=f"LINESTRING({a[0]} {a[1]}, {mid[0]:.6f} {mid[1]:.6f}, {b[0]} {b[1]})",
      survey_method=l[3], accuracy_m=l[4], surveyed_at=l[5], surveyed_by=l[6], material=l[7],
      diameter_mm=l[8], install_year=l[9], condition=l[10]))
E = [("E01","W-S01","W-P01","W-L01"),("E02","W-P01","W-T01","W-L02"),("E03","W-T01","W-V01","W-L03"),
     ("E04","W-V01","W-V02","W-L04"),("E05","W-V02","W-M01","W-L05"),("E06","W-V01","W-M02","W-L06"),
     ("E07","W-V03","W-V09","")]  # E07 points at a nonexistent asset
for e in E:
    ln = lens.get(e[3]) or ""
    rows.append(w(record_type="edge", edge_id=e[0], from_asset=e[1], to_asset=e[2], length_m=ln, pipeline_asset=e[3]))
out = Path(__file__).resolve().parent.parent / "data" / "village_water_assets_sample.csv"
with open(out, "w", newline="") as f:
    wr = csv.DictWriter(f, H); wr.writeheader(); wr.writerows(rows)
print("wrote", out, len(rows), "rows")
