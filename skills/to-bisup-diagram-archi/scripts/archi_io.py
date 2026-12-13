"""Native Archi XML. A concept, its view object and its connector have different IDs."""
from collections import defaultdict
from uuid import uuid5, NAMESPACE_URL
from xml.etree import ElementTree as ET

from model import BANDS, FILL, LAYERS, NET, Block, Model

NS = "http://www.archimatetool.com/archimate"
XSI = "{http://www.w3.org/2001/XMLSchema-instance}type"
ET.register_namespace("archimate", NS)
ET.register_namespace("xsi", XSI.split("}")[0][1:])
FOLDERS = {"strategy": "Strategy", "business": "Business", "application": "Application",
           "technology": "Technology & Physical", "motivation": "Motivation",
           "implementation_migration": "Implementation & Migration", "other": "Other",
           "relations": "Relations", "diagrams": "Views"}


def typed(parent, tag, kind, ident, **attrs):
    return ET.SubElement(parent, tag, {XSI: "archimate:" + kind, "id": ident, **attrs})


def serialize(m):
    def uid(*parts):
        return "id-" + uuid5(NAMESPACE_URL, "/".join(("bisup", m.name, *parts))).hex

    root = ET.Element(f"{{{NS}}}model", name=m.name, id=uid("model"), version="5.0.0")
    folders = {k: ET.SubElement(root, "folder", name=v, id=uid("folder", k), type=k)
               for k, v in FOLDERS.items()}
    view = typed(folders["diagrams"], "element", "ArchimateDiagramModel", uid("view"), name=m.name)
    incoming, outgoing = defaultdict(list), defaultdict(list)
    for edge in m.edges:
        a, r, b = edge
        typed(folders["relations"], "element", r+"Relationship", uid("r", *edge),
              source=uid("e", a), target=uid("e", b))
        incoming[b].append(uid("c", *edge))
        outgoing[a].append(edge)

    def add(parent, i):
        b = m.blocks[i]
        if i in BANDS:
            obj = typed(parent, "child", "Group", uid("v", i), name=b.name,
                        textAlignment="1", fillColor=BANDS[i][1], fontColor="#000000")
        else:
            el = typed(folders[LAYERS[b.kind]], "element", b.kind, uid("e", i), name=b.name)
            if b.manual:
                ET.SubElement(el, "documentation").text = "Ручная операция без ПО."
            obj = typed(parent, "child", "DiagramObject", uid("v", i), archimateElement=el.get("id"),
                        fillColor=FILL[LAYERS[b.kind]], fontColor="#000000")
            if incoming[i]:
                obj.set("targetConnections", " ".join(incoming[i]))
        for edge in outgoing[i]:
            a, r, target = edge
            t = m.blocks[target]
            link = typed(obj, "sourceConnection", "Connection", uid("c", *edge),
                         source=obj.get("id"), target=uid("v", target), archimateRelationship=uid("r", *edge),
                         lineColor="#000000")
            for x, y in m.routes.get(edge, []):
                ET.SubElement(link, "bendpoint", startX=str(x-b.cx), startY=str(y-b.cy),
                              endX=str(x-t.cx), endY=str(y-t.cy))
        p = m.blocks.get(b.parent)
        ET.SubElement(obj, "bounds", x=str(b.x - (p.x if p else 0)), y=str(b.y - (p.y if p else 0)),
                      width=str(b.w), height=str(b.h))
        for child in m.children(i):
            add(obj, child)

    for i in m.children(""):
        add(view, i)
    ET.indent(root)
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True) + b"\n"


def kind(e):
    return e.get(XSI, "").split(":")[-1]


def style(node, allowed):
    extra = set(node.attrib) - {XSI, "id", *allowed.split()}
    if extra:
        raise ValueError(f"Посторонние настройки оформления {node.get('id')} {sorted(extra)}")


def read_model(xml):
    """Recover the saved single-view profile, checking both sides of every reference."""
    root = ET.fromstring(xml)
    if root.tag != f"{{{NS}}}model" or root.get("version") != "5.0.0":
        raise ValueError("Ожидается XML Archi версии 5.0.0")
    ids = [e.get("id") for e in root.iter() if e.tag in (root.tag, "folder", "element", "child", "sourceConnection")]
    if not all(ids) or len(set(ids)) != len(ids):
        raise ValueError("Пустой или повторный XML id")
    concepts, rels, views = {}, {}, []
    for folder in root.iter("folder"):
        for e in folder.findall("element"):
            k = kind(e)
            if k == "ArchimateDiagramModel":
                views.append(e)
            elif k.endswith("Relationship"):
                rels[e.get("id")] = e
            elif k in LAYERS and folder.get("type") == LAYERS[k]:
                concepts[e.get("id")] = e
            else:
                raise ValueError(f"Недопустимый тип элемента или папка {k}")
    if len(views) != 1:
        raise ValueError("Проверка рассчитана на одно представление БИСУП")
    style(views[0], "name")
    m = Model(root.get("name", ""))
    visual, objects = {}, {}
    bands = {v[0]: i for i, v in BANDS.items()}

    def visit(parent, holder):
        for o in parent.findall("child"):
            if o.get("fontColor") != "#000000":
                raise ValueError(f"Цвет подписи должен быть чёрным {o.get('id')}")
            if kind(o) == "Group":
                style(o, "name textAlignment fillColor fontColor")
                if o.get("textAlignment") != "1":
                    raise ValueError("Название группы должно быть слева")
                key = bands.get(o.get("name"))
                if not key or holder or o.get("fillColor", "").lower() != BANDS[key][1]:
                    raise ValueError(f"Проверьте название, положение и цвет группы {o.get('name')}")
                block = Block("Group", o.get("name"))
            else:
                eid = o.get("archimateElement")
                if kind(o) != "DiagramObject" or eid not in concepts:
                    raise ValueError(f"Объект без элемента {o.get('id')}")
                e = concepts[eid]
                style(o, "archimateElement targetConnections fillColor fontColor")
                style(e, "name")
                if o.get("fillColor", "").lower() != FILL[LAYERS[kind(e)]]:
                    raise ValueError(f"Неверная заливка {e.get('name')}")
                key = "@process" if holder == "@business" else eid
                if eid in objects:
                    raise ValueError(f"Повторное изображение элемента {eid}")
                visual[o.get("id")] = eid
                block = Block(kind(e), e.get("name", ""), holder,
                              e.findtext("documentation") == "Ручная операция без ПО.")
                objects[eid] = (key, o)
            if key in m.blocks:
                raise ValueError(f"Повторный контейнер {key}")
            bounds = o.find("bounds")
            if bounds is None:
                raise ValueError(f"Нет координат {key}")
            p = m.blocks.get(holder)
            block.x = int(bounds.get("x", 0)) + (p.x if p else 0)
            block.y = int(bounds.get("y", 0)) + (p.y if p else 0)
            block.w, block.h = int(bounds.get("width", 0)), int(bounds.get("height", 0))
            m.blocks[key] = block
            visit(o, key)
    visit(views[0], "")
    if set(concepts) != set(objects) or not (set(BANDS) | {"@process"}) <= set(m.blocks):
        raise ValueError("Отсутствует слой, процесс или представление элемента")
    if m.blocks["@process"].kind != "BusinessProcess":
        raise ValueError("Бизнес-слой должен содержать процесс")
    tech_top = min(m.blocks[k].y for k in m.children("@technology")) if m.children("@technology") else None
    for i, b in m.blocks.items():
        if i.startswith("@"):
            continue
        k = None
        if b.parent == "@process" and b.kind == "BusinessProcess":
            k = 0
        elif not b.parent and b.kind in ("ApplicationService", "TechnologyService"):
            k = 1 if b.kind == "ApplicationService" else 3
        elif b.parent == "@application" and b.kind == "ApplicationComponent":
            k = 2
        elif b.parent == "@technology" and b.kind in NET:
            k = 4 if b.y == tech_top and b.kind in ("Device", "Node") else 5
        elif not b.parent or b.parent.startswith("@"):
            raise ValueError(f"Неверное расположение {b.name}")
        if k is not None:
            m.rows[k].append(i)
    if not all(m.rows[:5]):
        raise ValueError("В модели нет обязательного ряда элементов")
    used, arrivals = set(), defaultdict(list)
    for src, (a, o) in objects.items():
        for c in o.findall("sourceConnection"):
            rid = c.get("archimateRelationship")
            tgt = visual.get(c.get("target"))
            if kind(c) != "Connection" or c.get("source") != o.get("id") or tgt is None or rid in used or rid not in rels:
                raise ValueError(f"Повреждена ссылка соединения {c.get('id')}")
            rel = rels[rid]
            style(c, "source target archimateRelationship lineColor")
            style(rel, "source target")
            if c.get("lineColor") != "#000000":
                raise ValueError(f"Неверный цвет линии {rid}")
            if (rel.get("source"), rel.get("target")) != (src, tgt):
                raise ValueError(f"Не совпадают концы связи и стрелки {rid}")
            used.add(rid)
            arrivals[tgt].append(c.get("id"))
            b = objects[tgt][0]
            r = kind(rel).removesuffix("Relationship")
            m.connect(a, r, b)
            pts = []
            for bp in c.findall("bendpoint"):
                x = m.blocks[a].cx + int(bp.get("startX", 0))
                y = m.blocks[a].cy + int(bp.get("startY", 0))
                if (x, y) != (m.blocks[b].cx + int(bp.get("endX", 0)),
                              m.blocks[b].cy + int(bp.get("endY", 0))):
                    raise ValueError(f"Несогласованные смещения bendpoint {rid}")
                pts.append((x, y))
            if pts and m.blocks[b].parent == a:
                raise ValueError(f"Неожиданный изгиб внутри контейнера {rid}")
            if m.blocks[b].parent != a:
                m.routes[a, r, b] = pts
    if used != set(rels) or len(used) != len(list(views[0].iter("sourceConnection"))):
        raise ValueError("Есть связи без изображения или лишние стрелки")
    for i, (_, o) in objects.items():
        if sorted(o.get("targetConnections", "").split()) != sorted(arrivals[i]):
            raise ValueError(f"Неверный список входящих стрелок {i}")
    return m
