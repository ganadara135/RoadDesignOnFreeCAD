import FreeCAD as App
import Part
from FreeCAD import Vector
import os
import csv

# ==========================================
# 설정
# ==========================================
EXIST_NAME = "Existing_Profile"
DESIGN_NAME = "Design_Profile_PVI"

DELTA_OUT_NAME  = "Delta_Profile"
DELTA_OUT_LABEL = "Delta_Profile (Design-Existing)"

# CSV 저장 위치: 문서 저장 폴더 우선, 없으면 홈
CSV_FILENAME = "profile_delta_report.csv"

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


def doc_output_dir(doc):
    try:
        if getattr(doc, "FileName", ""):
            d = os.path.dirname(doc.FileName)
            if d:
                return d
    except Exception:
        pass

    return os.path.expanduser("~")


def wire_vertices_xy(wire):
    # wire.Vertexes의 Point에서 (x,y) 추출
    pts = [v.Point for v in wire.Vertexes]
    if len(pts) < 2:
        raise Exception("프로파일 Wire의 Vertex가 2개 미만입니다.")

    # X 오름차순 정렬(혹시 순서가 꼬였을 때 방어)
    pts.sort(key=lambda p: p.x)
    return pts


def build_station_map(pts):
    # station(x) -> y 값을 딕셔너리로 만들되, x가 매우 근접하면 마지막 값 우선
    m = {}
    for p in pts:
        m[float(p.x)] = float(p.y)
    return m


def segment_zero_cross(s0, z0, s1, z1):
    # 선형 구간에서 z=0 교차점 station 반환 (z0*z1<0일 때만 의미)
    dz = z1 - z0
    if abs(dz) < EPS:
        return None

    t = (0.0 - z0) / dz
    if 0.0 <= t <= 1.0:
        return s0 + (s1 - s0) * t

    return None


# ==========================================
# 실행
# ==========================================
doc = App.ActiveDocument
if doc is None:
    raise Exception("활성 문서가 없습니다.")

doc.recompute()

exist_obj = doc.getObject(EXIST_NAME)
design_obj = doc.getObject(DESIGN_NAME)

if exist_obj is None or getattr(exist_obj, "Shape", None) is None:
    raise Exception(f"{EXIST_NAME} 객체가 없거나 Shape가 없습니다.")

if design_obj is None or getattr(design_obj, "Shape", None) is None:
    raise Exception(f"{DESIGN_NAME} 객체가 없거나 Shape가 없습니다.")

exist_wire = exist_obj.Shape
design_wire = design_obj.Shape

# 1) 각 프로파일의 (station, y) 포인트 확보
exist_pts = wire_vertices_xy(exist_wire)
design_pts = wire_vertices_xy(design_wire)

exist_map = build_station_map(exist_pts)
design_map = build_station_map(design_pts)

# 공통 station 집합
stations = sorted(set(exist_map.keys()) & set(design_map.keys()))
if len(stations) < 2:
    raise Exception("Existing/Design 프로파일의 공통 Station이 2개 미만입니다. (Stations 그리드가 동일한지 확인)")

# 2) ΔZ 프로파일 포인트 생성
delta_pts = []
rows = []  # CSV용

for s in stations:
    z_exist = exist_map[s]
    z_design = design_map[s]
    dz = z_design - z_exist
    delta_pts.append(Vector(s, dz, 0.0))

    rows.append({
        "station_mm": s,
        "exist_elev_mm": z_exist,
        "design_elev_mm": z_design,
        "delta_mm": dz
    })

# 3) Delta_Profile Wire 생성/갱신
delta_wire = Part.makePolygon(delta_pts)
delta_obj = upsert_part_feature(doc, DELTA_OUT_NAME, DELTA_OUT_LABEL, delta_wire)

doc.recompute()

# 4) ΔZ>0 / ΔZ<0 구간 길이, 면적(적분) 계산
fill_len_mm = 0.0
cut_len_mm = 0.0

fill_area_mm2 = 0.0  # ∫ max(dz,0) ds
cut_area_mm2  = 0.0  # ∫ max(-dz,0) ds

min_dz = None
max_dz = None

for i in range(len(delta_pts) - 1):
    s0 = float(delta_pts[i].x)
    z0 = float(delta_pts[i].y)
    s1 = float(delta_pts[i + 1].x)
    z1 = float(delta_pts[i + 1].y)

    ds = s1 - s0
    if ds <= EPS:
        continue

    if min_dz is None or z0 < min_dz:
        min_dz = z0

    if max_dz is None or z0 > max_dz:
        max_dz = z0

    # 구간 부호 케이스 분기
    if z0 >= 0.0 and z1 >= 0.0:
        # 전부 성토
        fill_len_mm += ds
        fill_area_mm2 += (z0 + z1) * 0.5 * ds

    elif z0 <= 0.0 and z1 <= 0.0:
        # 전부 절토 (음수)
        cut_len_mm += ds
        cut_area_mm2 += ((-z0) + (-z1)) * 0.5 * ds

    else:
        # 부호 변화: 0 교차점에서 분할
        sx = segment_zero_cross(s0, z0, s1, z1)
        if sx is None:
            # 거의 평행/수치문제면 그냥 절대값 적분으로 방어 처리
            # (이 경우는 거의 없지만 안전장치)
            fill_area_mm2 += (max(z0, 0.0) + max(z1, 0.0)) * 0.5 * ds
            cut_area_mm2  += (max(-z0, 0.0) + max(-z1, 0.0)) * 0.5 * ds
            continue

        # s0~sx, sx~s1 두 구간으로 나눔 (교차점 dz=0)
        ds1 = sx - s0
        ds2 = s1 - sx

        if z0 > 0.0:
            # 앞은 성토, 뒤는 절토
            fill_len_mm += ds1
            fill_area_mm2 += (z0 + 0.0) * 0.5 * ds1

            cut_len_mm += ds2
            cut_area_mm2 += (0.0 + (-z1)) * 0.5 * ds2
        else:
            # 앞은 절토, 뒤는 성토
            cut_len_mm += ds1
            cut_area_mm2 += ((-z0) + 0.0) * 0.5 * ds1

            fill_len_mm += ds2
            fill_area_mm2 += (0.0 + z1) * 0.5 * ds2

# 마지막 점 반영해서 min/max 갱신
z_last = float(delta_pts[-1].y)
if min_dz is None or z_last < min_dz:
    min_dz = z_last

if max_dz is None or z_last > max_dz:
    max_dz = z_last

# 5) CSV 저장 (Station별 + 요약 섹션)
out_dir = doc_output_dir(doc)
csv_path = os.path.join(out_dir, CSV_FILENAME)

with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=["station_mm", "exist_elev_mm", "design_elev_mm", "delta_mm"])
    w.writeheader()
    for r in rows:
        w.writerow(r)

    # 빈 줄 + 요약
    f.write("\n")
    f.write("SUMMARY\n")
    f.write("item,value\n")
    f.write(f"station_start_mm,{stations[0]}\n")
    f.write(f"station_end_mm,{stations[-1]}\n")
    f.write(f"station_count,{len(stations)}\n")

    f.write(f"max_delta_mm,{max_dz}\n")
    f.write(f"min_delta_mm,{min_dz}\n")

    f.write(f"fill_length_mm,{fill_len_mm}\n")
    f.write(f"cut_length_mm,{cut_len_mm}\n")

    f.write(f"fill_area_mm2,{fill_area_mm2}\n")
    f.write(f"cut_area_mm2,{cut_area_mm2}\n")

    # 참고용 단위 변환
    f.write(f"fill_length_m,{fill_len_mm/1000.0}\n")
    f.write(f"cut_length_m,{cut_len_mm/1000.0}\n")

    f.write(f"fill_area_m2,{fill_area_mm2/1e6}\n")
    f.write(f"cut_area_m2,{cut_area_mm2/1e6}\n")

    ratio = ""
    if cut_area_mm2 > EPS:
        ratio = str(fill_area_mm2 / cut_area_mm2)

    f.write(f"fill_to_cut_area_ratio,{ratio}\n")

doc.recompute()

print("Delta_Profile created/updated:", delta_obj.Name)
print("CSV saved:", csv_path)

print("Fill length (m):", fill_len_mm / 1000.0)
print("Cut  length (m):", cut_len_mm / 1000.0)

print("Fill area (m^2):", fill_area_mm2 / 1e6)
print("Cut  area (m^2):", cut_area_mm2 / 1e6)

if cut_area_mm2 > EPS:
    print("Fill/Cut area ratio:", fill_area_mm2 / cut_area_mm2)
else:
    print("Fill/Cut area ratio: (Cut area = 0)")
