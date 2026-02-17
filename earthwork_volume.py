import FreeCAD as App
import Part
from FreeCAD import Vector
import os
import csv
import math

# ==========================================
# 설정
# ==========================================
TERRAIN_NAME = "Terrain"
CL3D_NAME = "CL_Alignment_3D"
STATION_GROUP_NAME = "Stations"
DESIGN_PROFILE_NAME = "Design_Profile_PVI"

# 단면(아주 단순): 폭만 사용 (FG는 폭 전체에서 동일 고도 가정)
ROAD_WIDTH_MM = 8000.0      # 8m
OFFSET_STEP_MM = 500.0      # 폭 방향 샘플 간격 (0.5m)
CL_STEP_MM = 1000.0         # 중심선 샘플링 간격(접선/좌표 보간용)

Z_SEARCH_HEIGHT = 2000000.0 # 수직 교차선 높이 2km

CSV_FILENAME = "earthwork_volume_report.csv"

EPS = 1e-9


# ==========================================
# 유틸
# ==========================================
def doc_output_dir(doc):
    try:
        if getattr(doc, "FileName", ""):
            d = os.path.dirname(doc.FileName)
            if d:
                return d
    except Exception:
        pass

    return os.path.expanduser("~")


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
    total = cumdist[-1]
    if s <= 0.0:
        v = sample_pts[1] - sample_pts[0]
        return v.normalize()

    if s >= total:
        v = sample_pts[-1] - sample_pts[-2]
        return v.normalize()

    for i in range(len(cumdist) - 1):
        if cumdist[i] <= s <= cumdist[i + 1]:
            v = sample_pts[i + 1] - sample_pts[i]
            if v.Length < EPS:
                return Vector(1, 0, 0)

            return v.normalize()

    v = sample_pts[-1] - sample_pts[-2]
    return v.normalize()


def parse_station_from_name(name):
    try:
        return float(name.split("_")[1])
    except Exception:
        return None


def load_stations_from_group(doc, group_name):
    grp = doc.getObject(group_name)
    if grp is None:
        raise Exception(f"{group_name} 그룹이 없습니다.")

    ss = []
    for o in grp.Group:
        s = parse_station_from_name(o.Name)
        if s is None:
            continue

        ss.append(s)

    ss = sorted(list(set(ss)))
    if len(ss) < 2:
        raise Exception("Stations가 2개 미만입니다.")

    return ss


def profile_points_from_wire(profile_wire):
    w = get_best_wire(profile_wire)
    if w is None or len(w.Vertexes) < 2:
        raise Exception("Design Profile에서 유효한 Wire/Vertex를 얻지 못했습니다.")

    pts = [v.Point for v in w.Vertexes]
    pts.sort(key=lambda p: p.x)  # station 오름차순
    return pts


def z_at_station_profile(profile_pts, s):
    if s <= profile_pts[0].x:
        return profile_pts[0].y

    if s >= profile_pts[-1].x:
        return profile_pts[-1].y

    for i in range(len(profile_pts) - 1):
        a = profile_pts[i]
        b = profile_pts[i + 1]

        if a.x - EPS <= s <= b.x + EPS:
            dx = b.x - a.x
            if abs(dx) < EPS:
                return a.y

            t = (s - a.x) / dx
            return a.y + (b.y - a.y) * t

    return profile_pts[-1].y


def terrain_z_at_xy(terrain_shape, x, y):
    p_low = Vector(x, y, -Z_SEARCH_HEIGHT)
    p_high = Vector(x, y, Z_SEARCH_HEIGHT)
    vertical = Part.makeLine(p_low, p_high)

    section = terrain_shape.section(vertical)

    if section.Vertexes:
        return max(v.Point.z for v in section.Vertexes)

    return None


def trapz_area(xs, hs_pos, hs_neg):
    # xs: offset array (mm), hs_pos: fill height (mm), hs_neg: cut height (mm)
    fill = 0.0
    cut = 0.0

    for i in range(len(xs) - 1):
        dx = xs[i + 1] - xs[i]
        if dx <= EPS:
            continue

        fill += 0.5 * (hs_pos[i] + hs_pos[i + 1]) * dx
        cut += 0.5 * (hs_neg[i] + hs_neg[i + 1]) * dx

    return fill, cut


# ==========================================
# 실행
# ==========================================
doc = App.ActiveDocument
if doc is None:
    raise Exception("활성 문서가 없습니다.")

doc.recompute()

terrain_obj = doc.getObject(TERRAIN_NAME)
cl3d_obj = doc.getObject(CL3D_NAME)
prof_obj = doc.getObject(DESIGN_PROFILE_NAME)

if terrain_obj is None:
    raise Exception(f"{TERRAIN_NAME} 객체가 없습니다.")

if cl3d_obj is None:
    raise Exception(f"{CL3D_NAME} 객체가 없습니다.")

if prof_obj is None:
    raise Exception(f"{DESIGN_PROFILE_NAME} 객체가 없습니다.")

terrain_shape = terrain_obj.Shape

cl_wire = get_best_wire(cl3d_obj.Shape)
if cl_wire is None:
    raise Exception("CL_Alignment_3D에서 Wire 추출 실패.")

stations = load_stations_from_group(doc, STATION_GROUP_NAME)

profile_pts = profile_points_from_wire(prof_obj.Shape)

# 중심선 샘플링(보간/접선 계산용)
cl_samples = cl_wire.discretize(Distance=CL_STEP_MM)
if len(cl_samples) < 2:
    cl_samples = cl_wire.discretize(Number=2)

cumdist = build_cumdist(cl_samples)
cl_len = cumdist[-1]

# stations를 중심선 길이에 맞춰 클램프
stations = [s for s in stations if 0.0 - EPS <= s <= cl_len + EPS]
stations = sorted(stations)

if len(stations) < 2:
    raise Exception("중심선 길이 범위 내 Stations가 2개 미만입니다.")

half = ROAD_WIDTH_MM * 0.5

# 폭 방향 offset 샘플
offsets = []
x = -half
while x < half - EPS:
    offsets.append(x)
    x += OFFSET_STEP_MM

offsets.append(half)

# Station별 결과 저장
station_rows = []

for s in stations:
    center = point_at_station(cl_samples, cumdist, s)
    t = tangent_at_station(cl_samples, cumdist, s)

    up = Vector(0, 0, 1)
    side = up.cross(t)
    if side.Length < EPS:
        side = Vector(1, 0, 0)

    else:
        side = side.normalize()

    fg_z = z_at_station_profile(profile_pts, s)

    xs = []
    fill_h = []
    cut_h = []

    missing = 0
    for off in offsets:
        p = center + side * off

        eg_z = terrain_z_at_xy(terrain_shape, p.x, p.y)
        if eg_z is None:
            missing += 1
            eg_z = float("nan")

        h = fg_z - eg_z if eg_z == eg_z else float("nan")  # nan 체크

        xs.append(off)

        if h == h:
            fill_h.append(max(h, 0.0))
            cut_h.append(max(-h, 0.0))

        else:
            fill_h.append(0.0)
            cut_h.append(0.0)

    fill_area_mm2, cut_area_mm2 = trapz_area(xs, fill_h, cut_h)

    station_rows.append({
        "station_mm": s,
        "fg_center_z_mm": fg_z,
        "fill_area_m2": fill_area_mm2 / 1e6,
        "cut_area_m2": cut_area_mm2 / 1e6,
        "terrain_miss_count": missing
    })

# 체적(인접 station 사이 평균단면법)
fill_vol_mm3 = 0.0
cut_vol_mm3 = 0.0

cum_fill_mm3 = 0.0
cum_cut_mm3 = 0.0

for i in range(len(station_rows) - 1):
    a = station_rows[i]
    b = station_rows[i + 1]

    ds = (b["station_mm"] - a["station_mm"])
    if ds <= EPS:
        continue

    # area는 m2 단위로 저장했으므로 mm단위로 환산해서 계산
    Afill0 = a["fill_area_m2"] * 1e6
    Afill1 = b["fill_area_m2"] * 1e6
    Acut0  = a["cut_area_m2"] * 1e6
    Acut1  = b["cut_area_m2"] * 1e6

    seg_fill = 0.5 * (Afill0 + Afill1) * ds
    seg_cut  = 0.5 * (Acut0 + Acut1) * ds

    fill_vol_mm3 += seg_fill
    cut_vol_mm3  += seg_cut

# CSV 저장
out_dir = doc_output_dir(doc)
csv_path = os.path.join(out_dir, CSV_FILENAME)

with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
    fieldnames = [
        "station_mm",
        "fg_center_z_mm",
        "fill_area_m2",
        "cut_area_m2",
        "terrain_miss_count"
    ]
    w = csv.DictWriter(f, fieldnames=fieldnames)
    w.writeheader()

    # 누적 체적도 같이 쓰고 싶으면 여기서 구간별로 다시 계산하면서 누적열 추가
    cum_fill = 0.0
    cum_cut = 0.0

    for i in range(len(station_rows)):
        row = dict(station_rows[i])

        if i > 0:
            prev = station_rows[i - 1]
            ds = row["station_mm"] - prev["station_mm"]

            Afill0 = prev["fill_area_m2"] * 1e6
            Afill1 = row["fill_area_m2"] * 1e6
            Acut0  = prev["cut_area_m2"] * 1e6
            Acut1  = row["cut_area_m2"] * 1e6

            seg_fill = 0.5 * (Afill0 + Afill1) * ds
            seg_cut  = 0.5 * (Acut0 + Acut1) * ds

            cum_fill += seg_fill
            cum_cut  += seg_cut

        # 누적(m3)도 컬럼으로 추가
        row["cum_fill_m3"] = cum_fill / 1e9
        row["cum_cut_m3"]  = cum_cut / 1e9

        # 헤더에 없는 열도 쓰기 위해 fieldnames 확장 대신 writerow 전에 별도 처리
        # -> 간단히 DictWriter 대신 csv.writer로 쓰려면 더 깔끔하지만, 여기선 최소 수정
        # 그래서: DictWriter를 다시 만들지 않고, 파일에 직접 추가 컬럼을 붙여서 작성
        # (아래는 간단히 writerow 대신 수동 write)
        f.write(
            f'{row["station_mm"]},'
            f'{row["fg_center_z_mm"]},'
            f'{row["fill_area_m2"]},'
            f'{row["cut_area_m2"]},'
            f'{row["terrain_miss_count"]},'
            f'{row["cum_fill_m3"]},'
            f'{row["cum_cut_m3"]}\n'
        )

    f.write("\nSUMMARY\n")
    f.write("item,value\n")
    f.write(f"station_start_mm,{stations[0]}\n")
    f.write(f"station_end_mm,{stations[-1]}\n")
    f.write(f"station_count,{len(stations)}\n")
    f.write(f"road_width_m,{ROAD_WIDTH_MM/1000.0}\n")
    f.write(f"offset_step_m,{OFFSET_STEP_MM/1000.0}\n")

    f.write(f"fill_volume_m3,{fill_vol_mm3/1e9}\n")
    f.write(f"cut_volume_m3,{cut_vol_mm3/1e9}\n")

    ratio = ""
    if cut_vol_mm3 > EPS:
        ratio = str(fill_vol_mm3 / cut_vol_mm3)

    f.write(f"fill_to_cut_ratio,{ratio}\n")

doc.recompute()

print("Earthwork volume done.")
print("Fill volume (m3):", fill_vol_mm3 / 1e9)
print("Cut  volume (m3):", cut_vol_mm3 / 1e9)
print("CSV saved:", csv_path)
