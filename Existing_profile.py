import FreeCAD as App
import Part
from FreeCAD import Vector

# ==========================================
# 설정
# ==========================================
STATION_GROUP_NAME = "Stations"
TERRAIN_NAME = "Shape"

PROFILE_OUT_NAME  = "Existing_Profile"
PROFILE_OUT_LABEL = "Existing_Profile"

Z_SEARCH_HEIGHT = 1000000.0   # 수직 검색 높이 (1km)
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
    # STA_20000 → 20000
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

station_group = doc.getObject(STATION_GROUP_NAME)
terrain_obj   = doc.getObject(TERRAIN_NAME)

if station_group is None:
    raise Exception("Stations 그룹이 없습니다.")

if terrain_obj is None:
    raise Exception("Terrain 객체가 없습니다.")

terrain_shape = terrain_obj.Shape

# ------------------------------------------
# 1) Station 객체 정렬
# ------------------------------------------
stations = []

for obj in station_group.Group:
    s = parse_station_from_name(obj.Name)
    if s is None:
        continue

    if not obj.Shape.Vertexes:
        continue

    p = obj.Shape.Vertexes[0].Point
    stations.append((s, p))

if len(stations) < 2:
    raise Exception("측점이 2개 미만입니다.")

# station 값 기준 정렬
stations.sort(key=lambda x: x[0])

print("Station count:", len(stations))

# ------------------------------------------
# 2) 각 Station에서 Terrain Z 추출
# ------------------------------------------
profile_pts = []

for s, p in stations:

    # 수직선 생성
    p_low  = Vector(p.x, p.y, -Z_SEARCH_HEIGHT)
    p_high = Vector(p.x, p.y,  Z_SEARCH_HEIGHT)

    vertical_line = Part.makeLine(p_low, p_high)

    section = terrain_shape.section(vertical_line)

    z_val = None

    if section.Vertexes:
        # 가장 높은 교차점 선택
        z_val = max(v.Point.z for v in section.Vertexes)

    if z_val is None:
        print(f"[경고] Station {s}에서 지형 교차 실패 → 0으로 설정")
        z_val = 0.0

    profile_pts.append(Vector(s, z_val, 0.0))


if len(profile_pts) < 2:
    raise Exception("종단 점 생성 실패.")

# ------------------------------------------
# 3) Existing_Profile Wire 생성
# ------------------------------------------
profile_wire = Part.makePolygon(profile_pts)

out_obj = upsert_part_feature(doc, PROFILE_OUT_NAME, PROFILE_OUT_LABEL, profile_wire)

doc.recompute()

print("Existing_Profile 생성 완료")
print("Station 범위:", profile_pts[0].x, "to", profile_pts[-1].x)
print("점 개수:", len(profile_pts))
