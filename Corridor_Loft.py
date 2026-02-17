import FreeCAD as App
import Part

SECTION_GROUP = "Sections"
OUT_NAME  = "Corridor_Loft"
OUT_LABEL = "Corridor_Loft"

MAKE_SOLID = True
RULED = False
CLOSED = False

MIN_SEP = 1.0   # mm. 이 거리보다 단면 중심이 가까우면 중복으로 간주

def upsert_part_feature(doc, name, label, shape):
    obj = doc.getObject(name)
    if obj is None:
        obj = doc.addObject("Part::Feature", name)
    obj.Label = label
    obj.Shape = shape
    return obj

def station_from_sec_name(name):
    try:
        return float(name.split("_")[1])
    except:
        return None

def as_wire(shape):
    if hasattr(shape, "Wires") and shape.Wires:
        return max(shape.Wires, key=lambda w: w.Length)
    edges = getattr(shape, "Edges", None) or []
    if edges:
        groups = Part.sortEdges(edges)
        if groups and groups[0]:
            return Part.Wire(groups[0])
        return Part.Wire(edges)
    return None

doc = App.ActiveDocument
doc.recompute()

grp = doc.getObject(SECTION_GROUP)
if grp is None:
    raise Exception("Sections 그룹이 없습니다.")

items = []
for obj in grp.Group:
    s = station_from_sec_name(obj.Name)
    if s is None:
        continue
    w = as_wire(obj.Shape)
    if w is None:
        continue
    c = w.BoundBox.Center
    items.append((s, w, c, obj.Name))

if len(items) < 2:
    raise Exception("Section이 2개 미만입니다.")

items.sort(key=lambda x: x[0])

# 너무 가까운 단면 제거
filtered = [items[0]]
for it in items[1:]:
    prev = filtered[-1]
    if it[2].distanceToPoint(prev[2]) >= MIN_SEP:
        filtered.append(it)
    else:
        print("[skip] too close:", prev[3], it[3])

wires = [it[1] for it in filtered]

print("Loft input sections:", len(wires))

loft_shape = Part.makeLoft(wires, MAKE_SOLID, RULED, CLOSED)
out = upsert_part_feature(doc, OUT_NAME, OUT_LABEL, loft_shape)

doc.recompute()
print("Corridor loft created:", out.Name)
