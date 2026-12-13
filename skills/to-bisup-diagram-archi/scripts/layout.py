"""Six rows: three bands, two service gaps and an optional network inside the last band."""
from collections import Counter, defaultdict
from math import ceil
from itertools import combinations
import unicodedata

from model import BANDS


def text_width(s):
    # Conservative UI-font estimate for 9 pt labels. Archi's PNG is the final check.
    def measure(c):
        if c in " .,:;ilI!|":
            return 4
        if c in "ЖШЩЮФМДW@%шщюжмЫ":
            return 11
        if unicodedata.east_asian_width(c) in ("W", "F"):
            return 14
        return 9 if c.isupper() else 8
    return sum(map(measure, s))


def header(name, width):
    lines = 1
    space = width - 36
    length = 0
    for word in name.split():
        size = text_width(word)
        if length and length + size > space:
            lines += 1
            length = 0
        length += size + 4
    return 14 + lines * 16


def even(x):
    return int(ceil(x / 2)) * 2


def measure(m, key, width):
    b = m.blocks[key]
    kids = m.children(key)
    if kids:
        width = max(width, 24 + max(measure(m, child, width - 24) for child in kids))
    b.w = even(max(width, 44 + max(map(text_width, b.name.split()))))
    title = header(b.name, b.w)
    if not kids:
        b.h = max(32 if b.kind == "Artifact" else 56, title)
    else:
        y = title
        for child in kids:
            c = m.blocks[child]
            c.x, c.y = (b.w - c.w) // 2, y
            y += c.h + 8
        b.h = y + 4
    return b.w


def order_rows(m):
    # Adjacent layers only. Crossing count is invariant for edges with disjoint ends in reversed order.
    adj = defaultdict(set)
    for a, r, b in m.edges:
        if r in ("Serving", "Realization", "Association"):
            adj[a].add(b)
            adj[b].add(a)

    def cost():
        pos = {i: (n + .5) / len(row) for row in m.rows for n, i in enumerate(row)}
        cross, span, business = 0, 0, 0
        for upper, lower in zip(m.rows, m.rows[1:]):
            pairs = [(pos[a], pos[b]) for a in upper for b in lower if b in adj[a]]
            count = sum((x - u) * (y - v) < 0 for (x, y), (u, v) in combinations(pairs, 2))
            cross += count
            if upper is m.rows[0]:
                business = count
            span += sum(abs(x-y) for x, y in pairs)
        return cross, business, round(span, 5)

    best = cost()
    for _ in range(3):
        changed = False
        for k in (1, 2, 3, 4, 3, 2, 1):
            row = m.rows[k]
            for i in range(len(row)-1):
                row[i], row[i+1] = row[i+1], row[i]
                score = cost()
                if score < best:
                    changed, best = True, score
                else:
                    row[i], row[i+1] = row[i+1], row[i]
        if not changed:
            break


def channel(blocks, edges, title_end=0, tab_edge=None):
    """Assign ordered ports to each face and pack horizontal runs into separate tracks."""
    ports = {}
    incident = defaultdict(list)
    for a, r, b in edges:
        incident[a].append(b)
        incident[b].append(a)
    for node, others in incident.items():
        box = blocks[node]
        pitch = min(32, (box.w - 40) // max(1, len(others)-1))
        for j, other in enumerate(sorted(others, key=lambda t: blocks[t].cx)):
            ports[node, other] = box.cx + round((j - (len(others)-1)/2) * pitch)

    # Avoid coincident vertical trunks from opposite sides of the channel.
    used = set()
    spans = {}
    for edge in edges:
        a, _, b = edge
        x, y = ports[a, b], ports[b, a]
        for key, v in [(a, x), (b, y)]:
            box = blocks[key]
            # Keep the lower band's tab legible even for a crowded first component.
            left = max(box.x + 16, title_end if key == a else 0)
            choices = range(left, box.right - 15)
            def score(t):
                tab = tab_edge is not None and key == a and abs(t-tab_edge) < 14
                crowded = any(abs(t-q) < 10 for q in used)
                return crowded, tab, abs(t-v)
            p = min(choices, key=score)
            if key == a:
                x = p
            elif abs(x-v) <= 24 and box.x+16 <= x <= box.right-16:
                y = x
            else:
                y = p
            used.add(x if key == a else y)
        spans[edge] = x, y

    # A low track starts at the lower block. Penalise an intersection with either vertical leg.
    order = []
    for edge, (x, y) in sorted(spans.items(), key=lambda item: -abs(item[1][1] - item[1][0])):
        if x == y:
            continue
        lo, hi = sorted((x, y))
        # Score insertion positions by moving one existing segment at a time below the new one.
        costs = [0]
        for old in order:
            u, v = spans[old]
            left, right = sorted((u, v))
            below = (lo < u < hi) + (left < y < right)
            above = (lo < v < hi) + (left < x < right)
            costs.append(costs[-1] + above - below)
        order.insert(costs.index(min(costs)), edge)
    packed = []
    for edge in order:
        lo, hi = sorted(spans[edge])
        # Move through disjoint tracks only. Merging prematurely can force two avoidable crossings.
        floor = 0
        for j, old in enumerate(packed):
            if any(not (max(spans[o])+12 < lo or hi+12 < min(spans[o])) for o in old):
                floor = j + 1
        if floor == len(packed):
            packed.append([])
        packed[floor].append(edge)
    tracks = packed
    index = {edge: j for j, track in enumerate(tracks) for edge in track}
    return spans, index, max(1, len(tracks))


def layout(m):
    order_rows(m)
    boxes = m.blocks
    rows = m.rows
    degree = Counter(i for a, r, b in m.edges if r in ("Serving", "Realization", "Association", "Triggering")
                     for i in (a, b))
    sizes, gaps = [164, 184, 216, 206, 304, 146], [48, 36, 52, 36, 44, 40]
    heights, widths = [], []
    for k, row in enumerate(rows):
        for i in row:
            measure(m, i, max(sizes[k], 48 + 16 * degree[i]))
        h = max((boxes[i].h for i in row), default=0)
        if k < 4:
            for i in row:
                boxes[i].h = h
        heights.append(h)
        widths.append(sum(boxes[i].w for i in row) + gaps[k]*max(0, len(row)-1))

    width = even(max(760, max(widths) + 76, max(widths[2], widths[4]) + 172, text_width(m.name) + 104))
    for k, row in enumerate(rows):
        if not row:
            continue
        # Leave room for the small tab title at the left edge of each band.
        reserve = 96 if k in (2, 4) else 0
        extra = (width - widths[k] - 76 - reserve) / len(row)
        if extra/2 >= reserve:
            extra += reserve / len(row)
            reserve = 0
        x = 24 + 38 + reserve + extra/2
        for i in row:
            boxes[i].x = round(x)
            x += boxes[i].w + gaps[k] + extra

    row_of = {i: k for k, row in enumerate(rows) for i in row}
    bridges, bypass = defaultdict(list), defaultdict(list)
    for edge in m.edges:
        a, r, b = edge
        if r in ("Composition", "Aggregation", "Access"):
            continue
        ka, kb = row_of[a], row_of[b]
        if ka == kb:
            delta = rows[ka].index(b) - rows[ka].index(a)
            if (ka == 0 and delta == 1) or (ka == 5 and abs(delta) == 1):
                m.routes[edge] = []
            else:
                bypass[ka].append(edge)
        else:
            bridges[min(ka, kb)].append(edge if ka > kb else (b, r, a))

    channels = [channel(boxes, bridges[k], {1: 166, 3: 204}.get(k, 0),
                        24 + width//2 if k in (1, 3) else None) for k in range(5)]
    gap = [48 + 16*(n-1) for _, _, n in channels]
    top = 24
    # Reserve a track above steps for non-sequential transitions, below devices for peers.
    step_offset = 14 + 16*len(bypass[0])
    process = boxes["@process"]
    process.x, process.y, process.w = 36, top+36, width-24
    y = process.y + header(m.name, process.w) + step_offset
    base = [y]
    process.h = y + heights[0] + 16 - process.y
    for k in range(5):
        pad = (28, 54, 24, 54, 20 + 16*len(bypass[4]))[k]
        base.append(base[-1] + heights[k] + gap[k] + pad)

    def move_children(i):
        b = boxes[i]
        for j in m.children(i):
            c = boxes[j]
            c.x += b.x
            c.y += b.y
            move_children(j)

    for k, row in enumerate(rows):
        for i in row:
            box = boxes[i]
            box.y = base[k] + ((heights[k] - box.h)//2 if k == 5 else 0)
            move_children(i)
    end = base[5] + heights[5] + 16*len(bypass[5]) if rows[5] else base[4] + heights[4] + 16*len(bypass[4])
    bands = [(top, process.bottom+12), (base[2]-42, base[2]+heights[2]+24), (base[4]-42, end+28)]
    for key, (y, bottom) in zip(BANDS, bands):
        b = boxes[key]
        b.x, b.w, b.y, b.h = 24, width, y, bottom-y
    for k, (spans, tracks, _) in enumerate(channels):
        for edge, (x, z) in spans.items():
            a, r, b = edge
            y = base[k+1] - (78 if k in (1, 3) else 24) - 16*tracks.get(edge, 0)
            points = [(x, y), (z, y)] if x != z else ([] if boxes[a].cx == boxes[b].cx == x else [(x, y)])
            if edge in m.edges:
                m.routes[edge] = points
            else:
                m.routes[b, r, a] = points[::-1]
    for k, edges in bypass.items():
        ports, _, _ = channel(boxes, edges)
        for j, (edge, (x, z)) in enumerate(ports.items()):
            y = base[k] - 18 - 16*j if k == 0 else base[k] + heights[k] + 20 + 16*j
            m.routes[edge] = [(x, y), (z, y)]
    return m
