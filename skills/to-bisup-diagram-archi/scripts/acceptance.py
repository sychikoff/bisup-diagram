"""Final visual gates for the native 1x Archi export. Never infer success from XML alone."""
import hashlib
from io import BytesIO
from xml.etree import ElementTree as ET

from archi_io import kind, serialize
from model import BANDS, FILL, LAYERS, parse
from layout import layout
from qa import anchor


def source_check(xml, data):
    """Compare concepts, links and order with the reviewed source, independent of pixel positions."""
    expected = ET.fromstring(serialize(layout(parse(data))))
    actual = ET.fromstring(xml)

    def graph(root):
        return {e.get("id"): (kind(e), e.get("name"), e.get("source"), e.get("target"),
                               e.findtext("documentation")) for e in root.iter("element")}

    def sequence(root):
        visual = {e.get("id") for e in root.iter("element") if kind(e) == "BusinessProcess"}
        holder = next(c for c in root.iter("child") if c.get("archimateElement") in visual and c.findall("child"))
        return [e.get("archimateElement") for e in sorted(holder.findall("child"),
                                                         key=lambda e: int(e.find("bounds").get("x", 0)))]

    if graph(expected) != graph(actual):
        raise ValueError("Элементы, подписи, ручные операции или связи отличаются от входного JSON")
    if sequence(expected) != sequence(actual):
        raise ValueError("Порядок этапов слева направо отличается от входного JSON")


def verify_pixels(m, png, reviewed):
    try:
        from PIL import Image, ImageColor
    except ImportError as exc:
        raise ValueError("Для приёмки PNG нужен Pillow. Сборка и проверка XML работают без него.") from exc
    image = Image.open(BytesIO(png)).convert("RGB")
    approved = Image.open(BytesIO(reviewed)).convert("RGB")
    if image.size != approved.size or image.tobytes() != approved.tobytes():
        raise ValueError("Просмотренный PNG отличается от текущего экспорта Archi")
    boxes = m.blocks
    w = max(b.right for b in boxes.values()) - min(b.x for b in boxes.values())
    h = max(b.bottom for b in boxes.values()) - min(b.y for b in boxes.values())
    if not (0 <= image.width-w <= 64 and 0 <= image.height-h <= 64):
        raise ValueError("Нужен штатный экспорт Archi в масштабе 1:1")
    dx = (image.width-w)//2 - min(b.x for b in boxes.values())
    dy = (image.height-h)//2 - min(b.y for b in boxes.values())
    for i, b in boxes.items():
        color = BANDS[i][1] if i in BANDS else FILL[LAYERS[b.kind]]
        # Sample inside the lower edge, clear of group tabs, round corners and icons.
        stripe = image.crop((b.x+dx+12, b.bottom+dy-6, b.right+dx-12, b.bottom+dy-2))
        hits = sum(n for n, rgb in stripe.getcolors(stripe.width*stripe.height)
                   if rgb == ImageColor.getrgb(color))
        if hits < .55*stripe.width*stripe.height:
            raise ValueError(f"На экспорте не подтверждён цвет {color} у блока {b.name}")

    checked = 0
    for (a, r, b), bends in m.routes.items():
        src, dst = boxes[a], boxes[b]
        prev = bends[-1] if bends else (src.cx, src.cy)
        x, y = anchor(dst, prev)
        # Local coordinates point from the tip back along the last segment.
        ux, uy = (prev[0] > x) - (prev[0] < x), (prev[1] > y) - (prev[1] < y)

        def dark(depth, offset):
            pixel = image.getpixel((x+dx+depth*ux-offset*uy, y+dy+depth*uy+offset*ux))
            return max(pixel) < 148

        def count(d, lo, hi):
            return sum(dark(d, j) for j in range(lo, hi+1))

        stem = sum(count(d, -1, 1) > 0 for d in range(2, 9))
        sides = sum(count(d, -5, -2) + count(d, 2, 5) for d in range(3, 8))
        if r == "Realization":
            base = max(count(d, -7, 7) for d in range(8, 13))
            shaft = [count(d, -1, 1) > 0 for d in range(12, 22)]
            ok = (ux, uy) == (0, 1) and base >= 10 and stem <= 3 and sides >= 4 and 1 <= sum(shaft) <= 8
        elif r == "Serving":
            ok = (ux, uy) == (0, 1) and stem >= 6 and 3 <= sides <= 15
        elif r == "Triggering":
            ok = stem >= 6 and sum(count(d, -2, 2) for d in range(3, 7)) >= 16
        elif r == "Association":
            ok = stem >= 5 and sides <= 2
        else:
            ok = False
        if not ok:
            raise ValueError(f"Не подтверждён наконечник {src.name} -{r}-> {dst.name} у ({x}, {y})")
        checked += 1
    return dict(fills=len(boxes), terminals=checked, png_sha256=hashlib.sha256(png).hexdigest())
