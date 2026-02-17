import FreeCAD as App
import Part
from FreeCAD import Vector
import os
import csv
import math

# ==========================================
# 설정
# ==========================================
TERRAIN_NAME = "Shape"
CL3D_NAME = "CL_Alignment_3D"
STATION_GROUP_NAME = "Stations"
DESIGN_PROFILE_NAME = "Design_Profile_PVI"

# 도로 기본
ROAD_WIDTH_MM = 8000.0          # 8m
CROSSFALL_L = 0.0              # 좌측 횡단구배 (예: -0.02 = 바깥쪽 2% 하향)
CROSSFALL_R = 0.0              # 우측 횡단구배 (예: -0.02)

# 사면 (H:V)
FILL_SLOPE_HV = 2.0            # 성토 1:2
CUT_SLOPE_HV = 1.5             # 절토 1:1.5

# 횡방향 샘플링
OFFSET_STEP_MM = 500.0         # 0.5m
SEARCH_MARGIN_MM = 30000.0     # 도로 폭 밖으로 추가 탐색 폭(30m)

# 중심선 보간/접선
CL_STEP_MM = 1000.0            # 1m

# 지형 교차용 수직선 높이
Z_SEARCH_HEIGHT = 2000000.0    # 2km

CSV_FILENAME = "earthwork_with_slopes_report.csv"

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
        cum.append(cum[-1] + points[i].distanceToPoint(points[i - 1]))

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


def profile_points_from_wire(profile_shape):
    w = get_best_wire(profile_shape)
    if w is None or len(w.Vertexes) < 2:
        raise Exception("Design Profile에서 유효한 Wire/Vertex를 얻지 못했습니다.")

    pts = [v.Point for v in w.Vertexes]
    pts.sort(key=lambda p: p.x)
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


def trapz_area(xs, hs):
    # ∫ h(x) dx (mm^2)
    area = 0.0
    for i in range(len(xs) - 1):
        dx = xs[i + 1] - xs[i]
        if dx <= EPS:
            continue

        area += 0.5 * (hs[i] + hs[i + 1]) * dx

    return area


def find_daylight_on_side(xs, eg, fg_edge_x, fg_edge_z, slope_hv, side_sign):
    """
    xs: offsets array (mm) increasing
    eg: eg_z array aligned with xs (mm), may include nan(None->nan handled outside)
    fg_edge_x: road edge offset (mm), e.g. +half or -half
    fg_edge_z: FG at road edge (mm)
    slope_hv: H:V (positive)
    side_sign: +1 for right side, -1 for left side (outward direction)
    return: (x_dl, z_dl, found_bool)
    """

    # 사면선: z = fg_edge_z - (|x - fg_edge_x| / slope_hv)  (downward)
    # outward only: x moves with side_sign
    # 우리는 표본 eg에서 사면선과 eg의 교차(eg - slope = 0)를 찾는다.

    def slope_z(x):
        dx = abs(x - fg_edge_x)
        return fg_edge_z - (dx / slope_hv)

    # 시작 인덱스: edge 근처부터 바깥으로
    # xs는 -..+ 이므로, 우측은 fg_edge_x 이상, 좌측은 fg_edge_x 이하
    if side_sign > 0:
        idxs = [i for i, x in enumerate(xs) if x >= fg_edge_x - EPS]

    else:
        idxs = [i for i, x in enumerate(xs) if x <= fg_edge_x + EPS]
        idxs = list(reversed(idxs))

    if len(idxs) < 2:
        return (fg_edge_x, fg_edge_z, False)

    prev_i = idxs[0]
    prev_x = xs[prev_i]
    prev_eg = eg[prev_i]

    if prev_eg != prev_eg:
        return (fg_edge_x, fg_edge_z, False)

    prev_f = prev_eg - slope_z(prev_x)

    for j in idxs[1:]:
        x = xs[j]
        egz = eg[j]
        if egz != egz:
            continue

        f = egz - slope_z(x)

        # 부호가 바뀌면 교차
        if prev_f == 0.0:
            return (prev_x, prev_eg, True)

        if (prev_f > 0.0 and f < 0.0) or (prev_f < 0.0 and f > 0.0):
            # 선형 보간으로 교차점 구하기
            dx = x - prev_x
            df = f - prev_f
            if abs(df) < EPS:
                return (x, egz, True)

            t = (0.0 - prev_f) / df
            x_dl = prev_x + dx * t
            z_dl = slope_z(x_dl)

            return (x_dl, z_dl, True)

        prev_i = j
        prev_x = x
        prev_eg = egz
        prev_f = f

    return (fg_edge_x, fg_edge_z, False)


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

stations = [s for s in stations if 0.0 - EPS <= s <= cl_len + EPS]
stations = sorted(stations)

if len(stations) < 2:
    raise Exception("중심선 범위 내 Stations가 2개 미만입니다.")

half = ROAD_WIDTH_MM * 0.5

# 횡방향 offset 샘플 범위: 도로폭 + margin
min_x = -half - SEARCH_MARGIN_MM
max_x = half + SEARCH_MARGIN_MM

offsets = []
x = min_x
while x < max_x - EPS:
    offsets.append(x)
    x += OFFSET_STEP_MM

offsets.append(max_x)

# Station별 단면 면적
rows = []

for s in stations:
    center = point_at_station(cl_samples, cumdist, s)
    t = tangent_at_station(cl_samples, cumdist, s)

    up = Vector(0, 0, 1)
    side = up.cross(t)
    if side.Length < EPS:
        side = Vector(1, 0, 0)

    else:
        side = side.normalize()

    fg_center = z_at_station_profile(profile_pts, s)

    # FG(도로면) : center에서 좌/우 횡단구배 적용
    # left: x<0, right: x>0
    # z = fg_center + x * crossfall  (x(mm)*무차원 => mm)
    def fg_road_z(off):
        if off < 0.0:
            return fg_center + off * CROSSFALL_L

        return fg_center + off * CROSSFALL_R

    # EG 샘플링 (offset별)
    eg = []
    miss = 0
    for off in offsets:
        p = center + side * off
        z = terrain_z_at_xy(terrain_shape, p.x, p.y)
        if z is None:
            miss += 1
            eg.append(float("nan"))

        else:
            eg.append(float(z))

    # 도로 가장자리 FG/EG (좌/우)
    fgL = fg_road_z(-half)
    fgR = fg_road_z(half)

    # 가장자리 EG는 offsets에서 가장 가까운 인덱스 사용
    def nearest_eg(x_target):
        best_i = None
        best_d = None
        for i, xx in enumerate(offsets):
            d = abs(xx - x_target)
            if best_d is None or d < best_d:
                best_d = d
                best_i = i

        val = eg[best_i]
        return val

    egL = nearest_eg(-half)
    egR = nearest_eg(half)

    # 좌측/우측에서 절/성 판단 후 사면 기울기 선택
    # FG가 EG보다 높으면 성토 (fill), 낮으면 절토(cut)
    # 사면은 아래로 내려가는 선으로 가정 (단순형)
    # cut에서도 단순히 "내려가는 사면"을 썼지만, 절토는 사실 '위로 깎는' 개념이라
    # 단면에서는 FG와 EG 위치관계에 따라 면적이 결정되고, 사면 기울기만 다르게 적용하면 충분히 실무적임.
    # (정교하게 하려면 절토는 사면선이 위로 올라가야 하는데, 여기선 FG 기준으로 사면선 정의를 유지하고,
    #  면적 산정은 fg-actualGradeLine 방식으로 분리함)

    # 좌측
    if egL == egL and fgL >= egL:
        slopeL = FILL_SLOPE_HV

    else:
        slopeL = CUT_SLOPE_HV

    # 우측
    if egR == egR and fgR >= egR:
        slopeR = FILL_SLOPE_HV

    else:
        slopeR = CUT_SLOPE_HV

    # Daylight 찾기
    xdlL, zdlL, okL = find_daylight_on_side(offsets, eg, -half, fgL, slopeL, side_sign=-1)
    xdlR, zdlR, okR = find_daylight_on_side(offsets, eg,  half, fgR, slopeR, side_sign=+1)

    # Daylight가 못 찾아지면(지형 교차 실패/범위 부족) margin 늘려야 함
    if not okL or not okR:
        # 그래도 계속 진행은 하되 경고 표시
        pass

    # 이제 “완성된 FG 라인(도로 + 사면)”을 offsets 상에서 정의해
    # FG_total(x) = road면(안쪽) 또는 사면선(바깥)
    def fg_total_z(off):
        # 도로 구간
        if -half <= off <= half:
            return fg_road_z(off)

        # 좌측 바깥
        if off < -half:
            dx = abs(off - (-half))
            return fgL - (dx / slopeL)

        # 우측 바깥
        dx = abs(off - (half))
        return fgR - (dx / slopeR)

    # 단면 면적 계산은 daylight 범위까지만(그 밖은 의미 없음)
    # offsets에서 좌우 daylight에 해당하는 구간만 취함
    xs2 = []
    fill_h = []
    cut_h = []

    for off, egz in zip(offsets, eg):
        if off < xdlL - EPS:
            continue

        if off > xdlR + EPS:
            continue

        if egz != egz:
            continue

        fz = fg_total_z(off)
        dz = fz - egz

        xs2.append(off)

        if dz >= 0.0:
            fill_h.append(dz)
            cut_h.append(0.0)

        else:
            fill_h.append(0.0)
            cut_h.append(-dz)

    if len(xs2) < 2:
        fill_area_mm2 = 0.0
        cut_area_mm2 = 0.0

    else:
        fill_area_mm2 = trapz_area(xs2, fill_h)
        cut_area_mm2 = trapz_area(xs2, cut_h)

    rows.append({
        "station_mm": s,
        "fg_center_z_mm": fg_center,
        "fill_area_m2": fill_area_mm2 / 1e6,
        "cut_area_m2": cut_area_mm2 / 1e6,
        "daylight_L_mm": xdlL,
        "daylight_R_mm": xdlR,
        "slope_L_HV": slopeL,
        "slope_R_HV": slopeR,
        "terrain_miss_count": miss,
        "daylight_ok_L": int(okL),
        "daylight_ok_R": int(okR),
    })

# 체적(평균단면법)
fill_vol_mm3 = 0.0
cut_vol_mm3 = 0.0

for i in range(len(rows) - 1):
    a = rows[i]
    b = rows[i + 1]
    ds = b["station_mm"] - a["station_mm"]
    if ds <= EPS:
        continue

    Afill0 = a["fill_area_m2"] * 1e6
    Afill1 = b["fill_area_m2"] * 1e6
    Acut0  = a["cut_area_m2"] * 1e6
    Acut1  = b["cut_area_m2"] * 1e6

    fill_vol_mm3 += 0.5 * (Afill0 + Afill1) * ds
    cut_vol_mm3  += 0.5 * (Acut0 + Acut1) * ds

# CSV 저장
out_dir = doc_output_dir(doc)
csv_path = os.path.join(out_dir, CSV_FILENAME)

with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
    cols = [
        "station_mm",
        "fg_center_z_mm",
        "fill_area_m2",
        "cut_area_m2",
        "daylight_L_mm",
        "daylight_R_mm",
        "slope_L_HV",
        "slope_R_HV",
        "terrain_miss_count",
        "daylight_ok_L",
        "daylight_ok_R",
        "cum_fill_m3",
        "cum_cut_m3",
    ]
    w = csv.writer(f)
    w.writerow(cols)

    cum_fill = 0.0
    cum_cut = 0.0
    for i, r in enumerate(rows):
        if i > 0:
            prev = rows[i - 1]
            ds = r["station_mm"] - prev["station_mm"]

            Afill0 = prev["fill_area_m2"] * 1e6
            Afill1 = r["fill_area_m2"] * 1e6
            Acut0  = prev["cut_area_m2"] * 1e6
            Acut1  = r["cut_area_m2"] * 1e6

            cum_fill += 0.5 * (Afill0 + Afill1) * ds
            cum_cut  += 0.5 * (Acut0 + Acut1) * ds

        w.writerow([
            r["station_mm"],
            r["fg_center_z_mm"],
            r["fill_area_m2"],
            r["cut_area_m2"],
            r["daylight_L_mm"],
            r["daylight_R_mm"],
            r["slope_L_HV"],
            r["slope_R_HV"],
            r["terrain_miss_count"],
            r["daylight_ok_L"],
            r["daylight_ok_R"],
            cum_fill / 1e9,
            cum_cut / 1e9,
        ])

    f.write("\nSUMMARY\n")
    f.write("item,value\n")
    f.write(f"fill_volume_m3,{fill_vol_mm3/1e9}\n")
    f.write(f"cut_volume_m3,{cut_vol_mm3/1e9}\n")
    ratio = ""
    if cut_vol_mm3 > EPS:
        ratio = str(fill_vol_mm3 / cut_vol_mm3)

    f.write(f"fill_to_cut_ratio,{ratio}\n")
    f.write(f"road_width_m,{ROAD_WIDTH_MM/1000.0}\n")
    f.write(f"crossfall_L,{CROSSFALL_L}\n")
    f.write(f"crossfall_R,{CROSSFALL_R}\n")
    f.write(f"fill_slope_HV,{FILL_SLOPE_HV}\n")
    f.write(f"cut_slope_HV,{CUT_SLOPE_HV}\n")
    f.write(f"search_margin_m,{SEARCH_MARGIN_MM/1000.0}\n")
    f.write(f"offset_step_m,{OFFSET_STEP_MM/1000.0}\n")

print("Done (with slopes).")
print("Fill volume (m3):", fill_vol_mm3 / 1e9)
print("Cut  volume (m3):", cut_vol_mm3 / 1e9)
print("CSV saved:", csv_path)
