import FreeCAD as App
import Part
from FreeCAD import Vector

# ==========================================
# 설정
# ==========================================
ALIGN_NAME = "CL_Alignment_2D"

STATION_INTERVAL = 50000.0   # 20m (mm)
START_STATION    = 0.0
GROUP_NAME       = "Stations"

# BASE_STEP 추천값
# 보통 BASE_STEP = STATION_INTERVAL / 10 정도면 충분
# Station 20m → BASE_STEP 2m (지금 설정)
# 곡선이 아주 많거나 급커브면 1m로 줄이면 더 정확
# discretize용: Station 간격보다 충분히 작게 (예: 1m~5m)
BASE_STEP = 2000.0           # 2m (mm). 정확도/속도 밸런스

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
    # s: 0..cumdist[-1]
    if s <= 0.0:
        return sample_pts[0]

    total = cumdist[-1]
    if s >= total:
        return sample_pts[-1]

    # 선형 탐색(점 수가 많으면 이진탐색으로 바꿀 수 있음)
    # 여기서는 간단/안정 우선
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


def format_station_label_mm(s_mm):
    # 예: 123450mm -> 123+45 (m 기준)
    s_m = s_mm / 1000.0
    km = int(s_m // 1000)
    m = int(s_m % 1000)
    return f"{km}+{m:03d}"


# ==========================================
# 실행
# ==========================================
doc = App.ActiveDocument
if doc is None:
    raise Exception("활성 문서가 없습니다.")

doc.recompute()

align_obj = doc.getObject(ALIGN_NAME)
if align_obj is None:
    raise Exception(f"{ALIGN_NAME} 객체가 없습니다.")

align_wire = get_best_wire(align_obj.Shape)
if align_wire is None:
    raise Exception("Alignment에서 Wire 추출 실패.")

total_length = align_wire.Length
print("Alignment length:", total_length)

# 그룹 생성
group = doc.getObject(GROUP_NAME)
if group is None:
    group = doc.addObject("App::DocumentObjectGroup", GROUP_NAME)

# 기존 측점 제거
for obj in list(group.Group):
    doc.removeObject(obj.Name)

doc.recompute()

# 1) 기준 샘플 점 생성
sample_pts = align_wire.discretize(Distance=BASE_STEP)
if len(sample_pts) < 2:
    sample_pts = align_wire.discretize(Number=2)

cumdist = build_cumdist(sample_pts)
total = cumdist[-1]
print("Discretized total length:", total)

# 2) Station 리스트 생성
stations = []
s = START_STATION

while s < total - EPS:
    stations.append(s)
    s += STATION_INTERVAL

stations.append(total)

print("Station count:", len(stations))

# 3) Station 객체 생성
for s in stations:
    p = point_at_station(sample_pts, cumdist, s)

    name = f"STA_{int(round(s))}"
    pt_obj = doc.addObject("Part::Feature", name)
    pt_obj.Shape = Part.Vertex(p)
    pt_obj.Label = format_station_label_mm(s)

    group.addObject(pt_obj)

doc.recompute()
print("측점 생성 완료:", GROUP_NAME)
