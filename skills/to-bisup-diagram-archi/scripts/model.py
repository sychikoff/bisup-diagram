"""BISUP profile. Semantic edges and visual containment are deliberately distinct."""
from dataclasses import dataclass, field
from collections import defaultdict
import re

from jgs.compliance_validate import validate_slice
from jgs.naming_convention import detect_conflicts

BANDS = {
    "@business": ("Бизнес-слой", "#ffff80"),
    "@application": ("Слой приложений", "#80ffff"),
    "@technology": ("Технологический слой", "#80ff80"),
}
LAYERS = {
    "BusinessProcess": "business",
    "ApplicationService": "application", "ApplicationComponent": "application",
    **{k: "technology" for k in ("TechnologyService", "Device", "SystemSoftware",
                                  "Artifact", "Node", "CommunicationNetwork", "TechnologyInterface")},
}
FILL = {"business": "#ffffb5", "application": "#b5ffff", "technology": "#c9e7b7"}
NEST = {
    ("BusinessProcess", "BusinessProcess"): "Composition",
    ("ApplicationComponent", "ApplicationComponent"): "Composition",
    ("Device", "SystemSoftware"): "Composition",
    ("Node", "SystemSoftware"): "Composition",
    ("SystemSoftware", "SystemSoftware"): "Composition",
    ("Artifact", "Artifact"): "Composition",
    ("SystemSoftware", "Artifact"): "Access",
    ("Device", "Artifact"): "Access",
    ("Node", "Artifact"): "Access",
    ("CommunicationNetwork", "Device"): "Aggregation",
}
NET = ("Device", "CommunicationNetwork", "TechnologyInterface", "Node")
PATTERNS = [(a, r, b) for (a, b), r in NEST.items()] + [
    ("BusinessProcess", "Triggering", "BusinessProcess"),
    ("ApplicationService", "Serving", "BusinessProcess"),
    ("ApplicationComponent", "Realization", "ApplicationService"),
    ("TechnologyService", "Serving", "ApplicationComponent"),
    ("Device", "Realization", "TechnologyService"),
    ("Node", "Realization", "TechnologyService"),
] + [(a, "Association", b) for a in NET for b in NET]
PROFILE = {
    "element_types": list(LAYERS), "abstraction_levels": LAYERS,
    "relationship_types": sorted({r for a, r, b in PATTERNS}),
    "permitted_patterns": [dict(source=a, relationship=r, target=b) for a, r, b in PATTERNS],
}

@dataclass
class Block:
    kind: str
    name: str
    parent: str = ""
    manual: bool = False
    x: int = 0
    y: int = 0
    w: int = 0
    h: int = 0

    @property
    def cx(self):
        return self.x + self.w // 2

    @property
    def cy(self):
        return self.y + self.h // 2

    @property
    def bottom(self):
        return self.y + self.h

    @property
    def right(self):
        return self.x + self.w

@dataclass
class Model:
    name: str
    blocks: dict = field(default_factory=dict)
    edges: list = field(default_factory=list)
    routes: dict = field(default_factory=dict)
    rows: list = field(default_factory=lambda: [[] for _ in range(6)])

    def children(self, key):
        return [i for i, b in self.blocks.items() if b.parent == key]

    def connect(self, a, rel, b):
        edge = (a, rel, b)
        if a == b or edge in self.edges or (rel == "Association" and (b, rel, a) in self.edges):
            raise ValueError(f"Петля или повтор связи {edge}")
        self.edges.append(edge)


def label(value):
    if not isinstance(value, str) or not value.strip() or re.search(r"[\x00-\x08\x0b-\x1f]", value):
        raise ValueError(f"Нужно непустое название без управляющих символов, получено {value!r}")
    return " ".join(value.split())


def array(obj, key, required=False):
    items = obj.get(key, [])
    if not isinstance(items, list) or (required and not items):
        raise ValueError(f"{key} - нужен список" + (" с данными" if required else ""))
    return items


def fields(obj, keys):
    if not isinstance(obj, dict):
        raise ValueError(f"Ожидается объект, получено {obj!r}")
    extra = set(obj) - set(keys.split())
    if extra:
        raise ValueError(f"Неизвестные поля {sorted(extra)}")


def parse(data):
    fields(data, "process steps transitions applications application_services devices technology_services network links")
    m = Model(label(data.get("process")))
    for k, (name, _) in BANDS.items():
        m.blocks[k] = Block("Group", name)
    m.blocks["@process"] = Block("BusinessProcess", m.name, "@business")

    def insert(obj, kind, parent="", row=None):
        keys = "id name"
        if row == 0:
            keys += " manual"
        if row in (1, 3):
            keys += " providers consumers"
        if kind != "BusinessProcess" and row not in (1, 3):
            keys += " children"
        if kind is None:
            keys += " type"
        fields(obj, keys)
        key = obj.get("id")
        if not isinstance(key, str) or not re.fullmatch(r"[\w.-]+", key) or key in m.blocks:
            raise ValueError(f"Некорректный или повторный id {key!r}")
        if not kind:
            kind = obj.get("type", "Device" if row == 4 else "")
            if not isinstance(kind, str) or (row == 4 and kind not in ("Device", "Node")) or (
                    row == 5 and kind not in NET):
                raise ValueError(f"{key} - неподходящий тип {kind!r}")
        if not isinstance(obj.get("manual", False), bool):
            raise ValueError(f"{key} - manual принимает true или false")
        m.blocks[key] = Block(kind, label(obj.get("name")), parent, obj.get("manual", False))
        if row is not None:
            m.rows[row].append(key)
        if parent and parent not in BANDS:
            rel = NEST.get((m.blocks[parent].kind, kind))
            if not rel:
                raise ValueError(f"Недопустимая вложенность {parent} > {key} ({kind})")
            m.connect(parent, rel, key)
        for child in array(obj, "children"):
            insert(child, kind if kind == "ApplicationComponent" else None, key)
        return key

    for key, kind, parent, row in [
        ("steps", "BusinessProcess", "@process", 0),
        ("applications", "ApplicationComponent", "@application", 2),
        ("devices", None, "@technology", 4),
        ("network", None, "@technology", 5),
    ]:
        for obj in array(data, key, key != "network"):
            insert(obj, kind, parent, row)
    for key, kind, row in [("application_services", "ApplicationService", 1),
                           ("technology_services", "TechnologyService", 3)]:
        for obj in array(data, key, True):
            sid = insert(obj, kind, row=row)
            for field_name, other in [("providers", row+1), ("consumers", row-1)]:
                for ref in array(obj, field_name, True):
                    if ref not in m.rows[other]:
                        raise ValueError(f"{sid}.{field_name} - неизвестный объект или неверный слой {ref!r}")
                    if field_name == "providers":
                        m.connect(ref, "Realization", sid)
                    else:
                        m.connect(sid, "Serving", ref)

    steps = m.rows[0]
    if "transitions" not in data:
        for a, b in zip(steps, steps[1:]):
            m.connect(a, "Triggering", b)
    for key, rel, allowed in [("transitions", "Triggering", steps),
                              ("links", "Association", m.rows[4] + m.rows[5])]:
        for pair in array(data, key):
            if not isinstance(pair, list) or len(pair) != 2 or any(i not in allowed for i in pair):
                raise ValueError(f"{key} - проверьте пару {pair!r}")
            m.connect(pair[0], rel, pair[1])
    return m


def semantic(m):
    """Run JGS against a curated subset, then check row-specific obligations."""
    els = [dict(id=i, name=b.name, type=b.kind, layer=LAYERS.get(b.kind))
           for i, b in m.blocks.items() if b.kind != "Group"]
    rels = [dict(id=f"r{n}", source=a, type=r, target=b)
            for n, (a, r, b) in enumerate(m.edges)]
    errors = [f"{f['object_refs']} {f['problem']}" for f in validate_slice(
        {"elements": els, "relationships": rels}, allowlist=PROFILE)]
    warnings = []
    siblings = defaultdict(list)
    for el in els:
        b = m.blocks[el["id"]]
        siblings[b.parent].append(el)
        if b.parent and b.parent not in BANDS:
            r = NEST.get((m.blocks[b.parent].kind, b.kind))
            if not r or (b.parent, r, el["id"]) not in m.edges:
                errors.append(f"Вложенность без нужной связи {b.parent} > {el['id']}")
    for group in siblings.values():
        for issue in detect_conflicts(group, policy={"case": "lower"}):
            warnings.append(f"Проверьте совпадающие названия {issue['names']} {issue['element_ids']}")
    row = {i: k for k, ids in enumerate(m.rows) for i in ids}
    seen = set()
    covered = set()
    for a, r, b in m.edges:
        if r == "Association":
            if row.get(a) not in (4, 5) or row.get(b) not in (4, 5):
                errors.append(f"Проверьте сетевую связь {a} - {b}")
        elif r in ("Access", "Composition", "Aggregation"):
            if m.blocks[b].parent != a:
                errors.append(f"{a} {r} {b} не соответствует вложенности")
            continue
        elif r == "Triggering":
            if row.get(a) != 0 or row.get(b) != 0:
                errors.append(f"Переход вне процесса {a} -> {b}")
        elif (row.get(a), row.get(b), r) not in {
                (1, 0, "Serving"), (2, 1, "Realization"),
                (3, 2, "Serving"), (4, 3, "Realization")}:
            errors.append(f"Неверное направление или тип связи {a} {r} {b}")
        seen.update([a, b])
        covered.update([(a, "out", r), (b, "in", r)])
    for i, k in row.items():
        b = m.blocks[i]
        if k == 0 and b.manual and (i, "in", "Serving") in covered:
            errors.append(f"{i} - ручной шаг связан с сервисом")
        if k in (0, 2) and not b.manual and (i, "in", "Serving") not in covered:
            errors.append(f"{i} - нет обслуживающего сервиса")
        if k in (1, 3) and ((i, "in", "Realization") not in covered or (i, "out", "Serving") not in covered):
            errors.append(f"{i} - сервис без реализации или потребителя")
        if k == 2 and (i, "out", "Realization") not in covered:
            errors.append(f"{i} - ПО не реализует ни одного сервиса процесса")
        if k >= 4 and i not in seen:
            errors.append(f"{i} - нет связи с инфраструктурой или сервисом")

    # Every disconnected island is suspect even when every node has a neighbour.
    net = defaultdict(set)
    for a, r, b in m.edges:
        if r == "Association":
            net[a].add(b)
            net[b].add(a)
    reachable = {i for i in m.rows[4] if (i, "out", "Realization") in covered}
    todo = list(reachable)
    while todo:
        nxt = net[todo.pop()] - reachable
        todo.extend(nxt)
        reachable.update(nxt)
    for i in set(m.rows[4] + m.rows[5]) - reachable:
        errors.append(f"{i} - нет пути до поставщика технологического сервиса")
    if len(m.rows[0]) > 1:
        for i in m.rows[0]:
            if not any((i, d, "Triggering") in covered for d in ("in", "out")):
                warnings.append(f"Шаг без переходов - {m.blocks[i].name}")
    return errors, warnings
