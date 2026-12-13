"""Compile a reviewed process inventory to a native Archi model and audit the saved XML."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory, NamedTemporaryFile
from xml.etree import ElementTree as ET

from model import parse, semantic
from layout import layout
from archi_io import read_model, serialize
from qa import assess
from acceptance import source_check, verify_pixels


def compile_model(data):
    m = parse(data)
    errors, _ = semantic(m)
    if errors:
        raise ValueError("\n".join(errors))
    xml = serialize(layout(m))
    report = assess(read_model(xml))
    source_check(xml, data)
    return xml, report


def export_png(archi, xml):
    """Render locally with an isolated workspace. Do not start or edit the user's open model."""
    with TemporaryDirectory(prefix="bisup-") as tmp:
        work = Path(tmp)
        source, saved, dest = work/"model.archimate", work/"saved.archimate", work/"report"
        source.write_bytes(xml)
        args = [str(archi), "-application", "com.archimatetool.commandline.app", "-nosplash",
                "-consoleLog", "-data", str(work/"instance"), "-configuration", str(work/"config"),
                "--loadModel", str(source), "--html.createReport", str(dest), "--saveModel", str(saved)]
        proc = subprocess.run(args, timeout=120, capture_output=True)
        pngs = list(dest.glob("*/images/id-*.png"))
        if proc.returncode or not saved.exists() or len(pngs) != 1:
            raise ValueError(f"Archi не создал отчёт. Код {proc.returncode}. " +
                             (proc.stdout+proc.stderr)[-1200:].decode("utf8", "replace"))
        second = assess(read_model(saved.read_bytes()))
        if second != assess(read_model(xml)):
            raise ValueError("После сохранения в Archi изменился результат QA")
        return pngs[0].read_bytes()


def unique_keys(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError(f"Повтор поля {key}")
        data[key] = value
    return data


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        out.write(content)
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def main(argv=None):
    cli = argparse.ArgumentParser(description="Сборка и проверка одной трёхслойной модели БИСУП")
    subs = cli.add_subparsers(dest="command", required=True)
    for name in ("build", "check", "accept"):
        sub = subs.add_parser(name)
        sub.add_argument("input", type=Path)
        if name == "build":
            sub.add_argument("output", type=Path)
            sub.add_argument("--archi", type=Path, help="Путь к Archi для получения PNG")
            sub.add_argument("--force", action="store_true", help="Заменить предыдущий результат")
        else:
            sub.add_argument("--source", type=Path, required=name == "accept", help="Согласованный JSON")
        if name == "accept":
            sub.add_argument("--archi", type=Path, required=True)
            sub.add_argument("--reviewed-png", type=Path, required=True)
            sub.add_argument("--report", type=Path, help="Записать результат приёмки в новый .json")
        sub.add_argument("--strict", action="store_true", help="Вернуть 1 и при предупреждениях")
    args = cli.parse_args(argv)
    try:
        if args.command != "build":
            xml = args.input.read_bytes()
            m = read_model(xml)
            report = assess(m)
            if args.source:
                source_check(xml, json.loads(args.source.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys))
            report["source_checked"] = bool(args.source)
            report["status"] = "draft" if report["errors"] or report["warnings"] else "unchecked_render"
            if args.command == "accept" and args.report and (args.report.exists() or
                    args.report.suffix.lower() != ".json"):
                raise ValueError("Для отчёта приёмки нужен новый JSON-файл")
            if args.command == "accept" and report["status"] != "draft":
                png = export_png(args.archi, xml)
                report["pixels"] = verify_pixels(m, png, args.reviewed_png.read_bytes())
                report["status"] = "accepted"
            if args.command == "accept":
                report["xml_sha256"] = hashlib.sha256(xml.replace(b"\r\n", b"\n")).hexdigest()
                if args.report:
                    write(args.report, (json.dumps(report, ensure_ascii=False, indent=2)+"\n").encode())
        else:
            path = args.output
            if path.suffix.lower() != ".archimate" or path.resolve() == args.input.resolve():
                raise ValueError("Выберите отдельный файл с расширением .archimate")
            qa, png = path.with_suffix(".qa.json"), path.with_suffix(".png")
            outputs = [path, qa, png]
            if path.with_suffix(".acceptance.json").exists():
                raise ValueError("Для предыдущей модели уже есть отчёт приёмки. Укажите новое имя")
            if args.input.resolve() in [out.resolve() for out in outputs]:
                raise ValueError("Выходной файл совпадает со входным")
            if not args.force and any(out.exists() for out in outputs):
                raise ValueError("Результат уже существует. Выберите другое имя или укажите --force")
            data = json.loads(args.input.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys)
            xml, report = compile_model(data)
            report["source_checked"] = True
            report["status"] = "draft" if report["errors"] or report["warnings"] else "unchecked_render"
            if not report["errors"]:
                preview = export_png(args.archi, xml) if args.archi else None
                if not preview and png.exists():
                    raise ValueError("Старый PNG рядом с моделью. Выберите новое имя или укажите --archi")
                write(path, xml)
                if preview:
                    write(png, preview)
                write(qa, (json.dumps(report, ensure_ascii=False, indent=2)+"\n").encode())
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return int(bool(report["errors"] or ((args.strict or args.command == "accept") and report["warnings"])))
    except (ValueError, OSError, ET.ParseError, subprocess.TimeoutExpired) as exc:
        print(f"Ошибка БИСУП - {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
