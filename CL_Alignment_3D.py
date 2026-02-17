import FreeCAD as App
import Part
from FreeCAD import Vector

# ==========================================
# 설정
# ==========================================
ALIGN_NAME = "CL_Alignment_2D"
PROFILE_NAME = "Design_Profile_PVI"

OUT_NAME  = "CL_Alignment_3D"
OUT_LABEL = "CL_Alignment_3D"

SAMPLE_INTERVAL = 20000.0   # 2m (정밀도)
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


def z_at_station(profile_pts, station):
    if station <= profile_pts[0].x:
        return profile_pts[0].y

    if station >= profile_pts[-1].x:
        return profile_pts[-1].y

    for i in range(len(profile_pts)-1):
        a = profile_pts[i]
        b = profile_pts[i+1]

        if a.x - EPS <= station <= b.x + EPS:
            ds = b.x - a.x
            if abs(ds) < EPS:
                return a.y
            t = (station - a.x) / ds
            return a.y + (b.y - a.y) * t

    return profile_pts[-1].y


def upsert_part_feature(doc, name, label, shape):
    obj = doc.getObject(name)
    if obj is None:
        obj = doc.addObject("Part::Feature", name)

    obj.Label = label
    obj.Shape = shape
    return obj


# ==========================================
# 실행
# ==========================================
doc = App.ActiveDocument
if doc is None:
    raise Exception("활성 문서가 없습니다.")

doc.recompute()

align_obj = doc.getObject(ALIGN_NAME)
profile_obj = doc.getObject(PROFILE_NAME)

if align_obj is None:
    raise Exception("CL_Alignment_2D 객체가 없습니다.")

if profile_obj is None:
    raise Exception("Design_Profile_PVI 객체가 없습니다.")

align_wire = get_best_wire(align_obj.Shape)
if align_wire is None:
    raise Exception("Alignment Wire 추출 실패.")

profile_wire = get_best_wire(profile_obj.Shape)
profile_pts = [v.Point for v in profile_wire.Vertexes]

if len(profile_pts) < 2:
    raise Exception("Profile 점이 2개 미만입니다.")

profile_pts.sort(key=lambda p: p.x)

# ------------------------------------------
# 1) 평면 샘플링
# ------------------------------------------
xy_pts = align_wire.discretize(Distance=SAMPLE_INTERVAL)

if len(xy_pts) < 2:
    xy_pts = align_wire.discretize(Number=2)

cumdist = build_cumdist(xy_pts)

# ------------------------------------------
# 2) 3D 점 생성
# ------------------------------------------
points_3d = []

for i, p in enumerate(xy_pts):
    station = cumdist[i]
    z = z_at_station(profile_pts, station)

    points_3d.append(Vector(p.x, p.y, z))

# ------------------------------------------
# 3) 3D Wire 생성
# ------------------------------------------
edges = []
for i in range(len(points_3d)-1):
    p1 = points_3d[i]
    p2 = points_3d[i+1]
    if p1.distanceToPoint(p2) > EPS:
        edges.append(Part.makeLine(p1, p2))

wire3d = Part.Wire(edges)

out_obj = upsert_part_feature(doc, OUT_NAME, OUT_LABEL, wire3d)

doc.recompute()

print("CL_Alignment_3D 생성 완료")
print("Length:", wire3d.Length)
print("Point count:", len(points_3d))
