"""Check the saved geometry, independently of the layout engine."""
from itertools import combinations

from model import BANDS, semantic
from layout import header, text_width


def anchor(b, point):
    x, y = point
    if b.x < x < b.right and (y <= b.y or y >= b.bottom):
        return x, b.y if y <= b.y else b.bottom
    if b.y < y < b.bottom and (x <= b.x or x >= b.right):
        return b.x if x <= b.x else b.right, y
    return b.cx, b.cy


def segment(p, q):
    (x, y), (u, v) = p, q
    if x == u:
        return "v", x, min(y, v), max(y, v)
    if y == v:
        return "h", y, min(x, u), max(x, u)
    return None


def intersects(seg, b):
    axis, pos, start, end = seg
    if axis == "h":
        return b.y < pos < b.bottom and max(start, b.x) < min(end, b.right)
    return b.x < pos < b.right and max(start, b.y) < min(end, b.bottom)


def assess(m):
    errors, warnings = semantic(m)
    boxes = m.blocks
    groups = [boxes[i] for i in BANDS]
    if len({(b.x, b.w) for b in groups}) > 1:
        errors.append("Границы трёх слоёв не совпадают")
    for k, (up, down) in zip((1, 3), zip(groups, groups[1:])):
        for i in m.rows[k]:
            b = boxes[i]
            if not (up.bottom < b.y and b.bottom < down.y and up.x <= b.x and b.right <= up.right):
                errors.append(f"Сервис за пределами полосы {b.name}")
    if m.rows[5] and max(boxes[k].bottom for k in m.rows[4]) >= min(boxes[k].y for k in m.rows[5]):
        errors.append("Выделите отдельный ряд под сеть")

    for k, ids in enumerate(m.rows):
        if not ids:
            continue
        line = [boxes[i] for i in ids]
        if k != 5 and len({b.y for b in line}) != 1:
            errors.append(f"Верхние границы ряда {k} не выровнены")
        if k == 5 and len({b.cy for b in line}) != 1:
            errors.append("Ось сетевого ряда смещена")
        if k == 0 and [b.x for b in line] != sorted(b.x for b in line):
            errors.append("Этапы переставлены относительно порядка объектов процесса")
        if k <= 3 and len({b.h for b in line}) != 1:
            errors.append(f"В ряду {k} разная высота блоков")
        for b in line:
            if k in (1, 2, 3) and b.w > max(460, .55 * groups[0].w):
                errors.append(f"Блок растянут на ширину слоя {b.name}")
            if k == 1 and not b.name.casefold().startswith("сервис "):
                warnings.append(f"Уточните название прикладного сервиса {b.name}")
    for i, b in boxes.items():
        if b.w <= 0 or b.h <= 0 or not b.name.strip():
            errors.append(f"Нет размера или подписи {i}")
        if b.kind != "Group" and (b.h < header(b.name, b.w) or
                any(text_width(w) > b.w-32 for w in b.name.split())):
            errors.append(f"Проверьте размер подписи {b.name}")
        if b.parent:
            p = boxes[b.parent]
            pad = 24 if p.kind == "Group" else header(p.name, p.w)
            if not (p.x < b.x and p.y+pad <= b.y and b.bottom < p.bottom and b.right < p.right):
                errors.append(f"Выход из контейнера или наложение на заголовок {p.name} > {b.name}")
    for p in ["", *boxes]:
        for i, j in combinations(m.children(p), 2):
            a, b = boxes[i], boxes[j]
            if max(a.x, b.x) < min(a.right, b.right) and max(a.y, b.y) < min(a.bottom, b.bottom):
                errors.append(f"Наложение блоков {a.name} / {b.name}")

    def ancestors(k):
        while k:
            yield k
            k = boxes[k].parent

    def caption(edge):
        a, r, b = edge
        return f"{boxes[a].name} -{r}-> {boxes[b].name}"

    pieces = []
    for edge, bends in m.routes.items():
        a, _, b = edge
        src, dst = boxes[a], boxes[b]
        first, last = (bends[0], bends[-1]) if bends else ((dst.cx, dst.cy), (src.cx, src.cy))
        line = [anchor(src, first), *bends, anchor(dst, last)]
        rel = edge[1]
        if rel in ("Serving", "Realization") and (
                src.y <= dst.bottom or line[0][1] != src.y or line[-1][1] != dst.bottom or
                any(q[1] > p[1] for p, q in zip(line, line[1:]))):
            errors.append(f"Межслойная стрелка должна идти снизу вверх {caption(edge)}")
        if rel == "Triggering":
            if not bends and not (src.right < dst.x and src.cy == dst.cy):
                errors.append(f"Переход должен вести вправо по оси шагов {caption(edge)}")
            if bends and m.rows[0].index(b) == m.rows[0].index(a)+1:
                errors.append(f"Между соседними шагами нужна прямая линия {caption(edge)}")
            if bends and any(y >= src.y for x, y in bends):
                errors.append(f"Ветвь процесса должна проходить над этапами {caption(edge)}")
        if any(abs(p[0]-q[0])+abs(p[1]-q[1]) < 14 for p, q in (line[:2], line[-2:])):
            errors.append(f"Не хватает места у конца стрелки {caption(edge)}")
        containers = set(ancestors(a)) | set(ancestors(b))
        for p, q in zip(line, line[1:]):
            seg = segment(p, q)
            if not seg or p == q:
                errors.append(f"Диагональ или нулевой участок {caption(edge)} {p} {q}")
                continue
            for i, block in boxes.items():
                if i in containers and i not in (a, b):
                    if (block.kind == "Group" and seg[0] == "v" and
                            block.x < seg[1] < block.x + text_width(block.name) + 12 and
                            max(seg[2], block.y) < min(seg[3], block.y + 18)):
                        errors.append(f"Линия поверх названия слоя {caption(edge)}")
                    if (block.kind == "Group" and seg[0] == "v" and
                            abs(seg[1] - block.cx) < 10 and
                            max(seg[2], block.y) < min(seg[3], block.y + 18)):
                        errors.append(f"Линия у края вкладки слоя {caption(edge)}")
                    continue
                if intersects(seg, block):
                    errors.append(f"Линия через блок {block.name} у связи {caption(edge)}")
            pieces.append((edge, seg))
    crossings = []
    for (e, s), (f, t) in combinations(pieces, 2):
        if s[0] == t[0]:
            if s[1] == t[1] and max(s[2], t[2]) < min(s[3], t[3]):
                errors.append(f"Совпадают отрезки {caption(e)} / {caption(f)}")
        else:
            h, v = (s, t) if s[0] == "h" else (t, s)
            if e != f and h[2] <= v[1] <= h[3] and v[2] <= h[1] <= v[3]:
                crossings.append(dict(x=v[1], y=h[1], lines=[caption(e), caption(f)]))
    if crossings:
        warnings.append(f"Пересечений линий - {len(crossings)}. Проверьте маршруты на экспорте Archi.")
    return {"elements": len(boxes)-3, "relationships": len(m.edges), "visible_lines": len(m.routes),
            "crossings": crossings, "errors": errors, "warnings": warnings}
