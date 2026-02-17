import FreeCAD as App
import Part
from FreeCAD import Vector
import csv
import os

# ======================================
# 사용자 설정
# ======================================
ALIGNMENT_CSV_PATH = r"d:\FreeCad\파이프라인0217\alignment_xy.csv"  # <-- 경로 수정

ALIGN_NAME  = "CL_Alignment_2D"
ALIGN_LABEL = "CL_Alignment_2D"

TOL = 1e-6


# ======================================
# CSV 로딩
# ======================================
def load_alignment_points(path):
    if not os.path.exists(path):
        raise Exception(f"CSV 파일이 없습니다: {path}")

    pts = []

    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)

        if "easting_mm" not in r.fieldnames or "northing_mm" not in r.fieldnames:
            raise Exception("CSV 헤더에 easting_mm, northing_mm 필요")

        for row in r:
            x = row["easting_mm"].strip()
            y = row["northing_mm"].strip()

            if x == "" or y == "":
                continue

            pts.append(Vector(float(x), float(y), 0.0))

    if len(pts) < 2:
        raise Exception("Alignment 점이 2개 미만입니다.")

    return pts


def dedupe_points(pts, tol=TOL):
    out = [pts[0]]
    for p in pts[1:]:
        if p.distanceToPoint(out[-1]) > tol:
            out.append(p)
    return out


# ======================================
# Alignment Wire 생성
# ======================================
def build_alignment_wire(points):
    pts = dedupe_points(points)

    edges = []
    for i in range(len(pts)-1):
        p1 = pts[i]
        p2 = pts[i+1]

        if p1.distanceToPoint(p2) > TOL:
            edges.append(Part.makeLine(p1, p2))

    if not edges:
        raise Exception("Edge 생성 실패")

    return Part.Wire(edges)


def upsert_part_feature(doc, name, label, shape):
    obj = doc.getObject(name)
    if obj is None:
        obj = doc.addObject("Part::Feature", name)

    obj.Label = label
    obj.Shape = shape
    return obj


# ======================================
# 실행
# ======================================
doc = App.ActiveDocument
if doc is None:
    raise Exception("활성 문서가 없습니다.")

doc.recompute()

pts = load_alignment_points(ALIGNMENT_CSV_PATH)

wire = build_alignment_wire(pts)

obj = upsert_part_feature(doc, ALIGN_NAME, ALIGN_LABEL, wire)

doc.recompute()

print("Alignment 생성/갱신 완료")
print("객체:", obj.Name)
print("Edge 수:", len(obj.Shape.Edges))
print("총 길이:", obj.Shape.Length)
