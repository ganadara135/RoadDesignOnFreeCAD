import FreeCAD as App
import Part
from FreeCAD import Vector
import csv
import os

# ==========================================
# 설정
# ==========================================
STATION_GROUP_NAME = "Stations"
PVI_CSV_PATH = r"D:\FreeCad\파이프라인0217\design_pvi2.csv"     # <-- 수정

OUT_NAME  = "Design_Profile_PVI"
OUT_LABEL = "Design_Profile_PVI"

# (c) + (a) 조합
MIN_L = 60000.0          # 최소 수직곡선 길이 (mm)
K_DEFAULT = 3000000.0    # 자동 L = K_DEFAULT * |g2-g1|
CLEARANCE = 0.0          # 여유고(mm). 필요시 500=0.5m 등

EPS = 1e-9


# ==========================================
# 유틸
# ==========================================
def upsert_part_feature(doc, name, label, shape):
    obj = doc.getObject(name)
    if obj is None:
        obj = doc.addObject("Part::Feature", name)

    obj.Label = label
    obj.Shape = shape
    return obj


def parse_station_from_name(name):
    # STA_20000 -> 20000
    try:
        return float(name.split("_")[1])
    except:
        return None


def load_stations_from_group(doc, group_name):
    grp = doc.getObject(group_name)
    if grp is None:
        raise Exception(f"{group_name} 그룹이 없습니다.")

    items = []
    for o in grp.Group:
        s = parse_station_from_name(o.Name)
        if s is None:
            continue
        items.append(s)

    if len(items) < 2:
        raise Exception("Stations가 2개 미만입니다.")

    items = sorted(list(set(items)))
    return items


# ==========================================
# PVI + 수직곡선 엔진
# ==========================================
class PVIPoint:
    def __init__(self, station, elev, L=None):
        self.s = float(station)
        self.z = float(elev)
        self.L = float(L) if (L is not None and str(L).strip() != "") else None


class VerticalCurve:
    def __init__(self, pvi_index, s_pvi, z_pvi, g1, g2, L):
        self.pvi_index = pvi_index
        self.s_pvi = float(s_pvi)
        self.z_pvi = float(z_pvi)
        self.g1 = float(g1)
        self.g2 = float(g2)
        self.L = float(L)

        self.s_bvc = self.s_pvi - self.L * 0.5
        self.s_evc = self.s_pvi + self.L * 0.5
        self.z_bvc = self.z_pvi - self.g1 * (self.L * 0.5)

    def z_on_curve(self, s):
        x = s - self.s_bvc
        dz = self.g1 * x + ((self.g2 - self.g1) / (2.0 * self.L)) * (x ** 2)
        return self.z_bvc + dz


class VerticalProfile:
    def __init__(self, pvis):
        if len(pvis) < 2:
            raise Exception("PVI는 최소 2개가 필요합니다.")

        self.pvis = sorted(pvis, key=lambda p: p.s)

        self.grades = []
        for i in range(len(self.pvis) - 1):
            a = self.pvis[i]
            b = self.pvis[i + 1]
            ds = b.s - a.s
            if abs(ds) < EPS:
                raise Exception("PVI station이 중복되었습니다.")
            self.grades.append((b.z - a.z) / ds)

        self.curves = []
        self._build_curves()

    def _pick_L(self, i, g1, g2):
        # (c) L 있으면 우선, 없으면 K 자동
        p = self.pvis[i]
        if p.L is not None:
            return max(p.L, MIN_L)

        dg = abs(g2 - g1)
        if dg < 1e-12:
            return 0.0

        L = K_DEFAULT * dg
        return max(L, MIN_L)

    def _build_curves(self):
        for i in range(1, len(self.pvis) - 1):
            g1 = self.grades[i - 1]
            g2 = self.grades[i]

            if abs(g2 - g1) < 1e-12:
                continue

            L = self._pick_L(i, g1, g2)
            if L <= 0.0:
                continue

            self.curves.append(VerticalCurve(i, self.pvis[i].s, self.pvis[i].z, g1, g2, L))

        self._resolve_overlaps_simple()

    def _resolve_overlaps_simple(self):
        # 간단 방어: 겹치면 앞 곡선 길이만 줄임
        if not self.curves:
            return

        self.curves.sort(key=lambda c: c.s_bvc)
        for i in range(len(self.curves) - 1):
            a = self.curves[i]
            b = self.curves[i + 1]
            if a.s_evc > b.s_bvc:
                mid = 0.5 * (a.s_pvi + b.s_pvi)
                new_L = max(MIN_L, 2.0 * max(0.0, (mid - a.s_pvi)))
                if new_L < a.L:
                    a.L = new_L
                    a.s_bvc = a.s_pvi - a.L * 0.5
                    a.s_evc = a.s_pvi + a.L * 0.5
                    a.z_bvc = a.z_pvi - a.g1 * (a.L * 0.5)

    def station_range(self):
        return (self.pvis[0].s, self.pvis[-1].s)

    def z_at(self, s):
        # (a) 끝점 클램프
        s = float(s)

        if s <= self.pvis[0].s:
            return self.pvis[0].z

        if s >= self.pvis[-1].s:
            return self.pvis[-1].z

        for cv in self.curves:
            if cv.s_bvc <= s <= cv.s_evc:
                return cv.z_on_curve(s)

        for i in range(len(self.pvis) - 1):
            a = self.pvis[i]
            b = self.pvis[i + 1]
            if a.s <= s <= b.s:
                return a.z + self.grades[i] * (s - a.s)

        return self.pvis[-1].z


# ==========================================
# CSV 로딩
# ==========================================
def load_pvis_from_csv(path):
    if not os.path.exists(path):
        raise Exception(f"CSV 파일이 없습니다: {path}")

    pvis = []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        if "station_mm" not in r.fieldnames or "elev_mm" not in r.fieldnames:
            raise Exception(f"CSV 헤더 필요: station_mm,elev_mm(,L_mm) / 현재:{r.fieldnames}")

        for row in r:
            ss = (row.get("station_mm") or "").strip()
            zz = (row.get("elev_mm") or "").strip()
            Ll = (row.get("L_mm") or "").strip()

            if ss == "" or zz == "":
                continue

            pvis.append(PVIPoint(float(ss), float(zz), Ll if Ll != "" else None))

    if len(pvis) < 2:
        raise Exception("PVI가 2개 미만입니다.")

    return pvis


# ==========================================
# 실행
# ==========================================
doc = App.ActiveDocument
if doc is None:
    raise Exception("활성 문서가 없습니다.")

doc.recompute()

stations = load_stations_from_group(doc, STATION_GROUP_NAME)
print("Stations loaded:", len(stations), "range:", stations[0], "to", stations[-1])

pvis = load_pvis_from_csv(PVI_CSV_PATH)
vp = VerticalProfile(pvis)
p0, p1 = vp.station_range()
print("PVI range:", p0, "to", p1, "| curves:", len(vp.curves))

# Stations에서 PVI 범위 밖은 의미가 없으니(클램프 되긴 함) 교집합만 사용
stations_in = [s for s in stations if (p0 - EPS) <= s <= (p1 + EPS)]
if len(stations_in) < 2:
    raise Exception("Stations가 PVI 범위와 겹치지 않습니다. station_mm 범위를 확인하세요.")

pts = []
for s in stations_in:
    z = vp.z_at(s) + CLEARANCE
    pts.append(Vector(s, z, 0.0))

wire = Part.makePolygon(pts)
obj = upsert_part_feature(doc, OUT_NAME, OUT_LABEL, wire)

doc.recompute()

print("Design profile created:", obj.Name, "| points:", len(pts))
