import FreeCAD as App
import Part
from FreeCAD import Vector

# ==========================================
# 설정
# ==========================================
CL3D_NAME = "CL_Alignment_3D"
STATION_GROUP = "Stations"
SECTION_GROUP = "Sections"

ROAD_WIDTH = 8000.0     # 8m
ROAD_THICK = 1000.0     # 1m

BASE_STEP = 1000.0      # 1m: 중심선 샘플링(정밀)
EPS = 1e-9


# ==========================================
# 유틸
# ==========================================
def get_best_wire(shape):
    if hasattr(shape, "Wires") and shape.Wires:
        return max(shape.Wires, key=lambda w: w.Length)

    edges = getattr(shape, "Edges", None) or []
    if edges:
        groups = Part.sortEdges(edges)
        if groups and groups[0]:
            return Part.Wire(groups[0])
        return Part.Wire(edges)

    return None


def build_cumdist(points):
    cum = [0.0]
    for i in range(1, len(points)):
        cum.append(cum[-1] + points[i].distanceToPoint(points[i-1]))
    return cum


def point_at_station(sample_pts, cumdist, s):
    if s <= 0.0:
        return sample_pts[0]

    total = cumdist[-1]
    if s >= total:
        return sample_pts[-1]

    for i in range(len(cumdist) - 1):
        a = cumdist[i]
        b = cumdist[i + 1]
        if a - EPS <= s <= b + EPS:
            seg = b - a
            if seg < EPS:
                return sample_pts[i]
            t = (s - a) / seg
            p1 = sample_pts[i]
            p2 = sample_pts[i + 1]
            return Vector(
                p1.x + (p2.x - p1.x) * t,
                p1.y + (p2.y - p1.y) * t,
                p1.z + (p2.z - p1.z) * t
            )

    return sample_pts[-1]


def tangent_at_station(sample_pts, cumdist, s):
    # station 주변에서 tangent 추정
    total = cumdist[-1]
    if s <= 0.0:
        v = (sample_pts[1] - sample_pts[0])
        return v.normalize()

    if s >= total:
        v = (sample_pts[-1] - sample_pts[-2])
        return v.normalize()

    for i in range(len(cumdist)-1):
        if cumdist[i] <= s <= cumdist[i+1]:
            v = (sample_pts[i+1] - sample_pts[i])
            if v.Length < EPS:
                return Vector(1,0,0)
            return v.normalize()

    v = (sample_pts[-1] - sample_pts[-2])
    return v.normalize()


def station_from_name(name):
    try:
        return float(name.split("_")[1])
    except:
        return None


# ==========================================
# 실행
# ==========================================
doc = App.ActiveDocument
if doc is None:
    raise Exception("활성 문서가 없습니다.")

doc.recompute()

cl3d = doc.getObject(CL3D_NAME)
stations_grp = doc.getObject(STATION_GROUP)

if cl3d is None:
    raise Exception("CL_Alignment_3D 없음")

if stations_grp is None:
    raise Exception("Stations 그룹 없음")

wire3d = get_best_wire(cl3d.Shape)
if wire3d is None:
    raise Exception("CL_Alignment_3D에서 Wire 추출 실패")

# 중심선 샘플링
sample_pts = wire3d.discretize(Distance=BASE_STEP)
if len(sample_pts) < 2:
    sample_pts = wire3d.discretize(Number=2)

cumdist = build_cumdist(sample_pts)
total_len = cumdist[-1]
print("CL_3D sampled length:", total_len)

# Sections 그룹 생성/정리
sec_grp = doc.getObject(SECTION_GROUP)
if sec_grp is None:
    sec_grp = doc.addObject("App::DocumentObjectGroup", SECTION_GROUP)

for o in list(sec_grp.Group):
    doc.removeObject(o.Name)

doc.recompute()

half = ROAD_WIDTH * 0.5
up = Vector(0,0,1)

# Stations로부터 station 값 모으고 정렬
stations = []
for o in stations_grp.Group:
    s = station_from_name(o.Name)
    if s is None:
        continue
    if 0.0 - EPS <= s <= total_len + EPS:
        stations.append(s)

stations = sorted(list(set(stations)))
print("Stations used:", len(stations), "range:", stations[0], "to", stations[-1])

# 단면 생성
for s in stations:
    center = point_at_station(sample_pts, cumdist, s)
    t = tangent_at_station(sample_pts, cumdist, s)
    side = up.cross(t)

    if side.Length < EPS:
        side = Vector(1,0,0)
    else:
        side = side.normalize()

    p1 = center + side * (-half)
    p2 = p1 - up * ROAD_THICK
    p3 = center + side * (half) - up * ROAD_THICK
    p4 = center + side * (half)

    wire = Part.makePolygon([p1, p2, p3, p4, p1])

    sec = doc.addObject("Part::Feature", f"SEC_{int(round(s))}")
    sec.Shape = wire
    sec_grp.addObject(sec)

doc.recompute()
print("Sections rebuilt OK")
