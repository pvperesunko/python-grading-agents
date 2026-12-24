"""Пакетная проверка. Программы студентов читаются только как данные."""
import argparse
from datetime import date, datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile, BadZipFile

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "Работы"
REPORT = ROOT / "Отчёты"
TASKS = ("Задание_1", "Задание_2", "Задание_3")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def child(base, name):
    path = base / name
    check(not path.is_symlink() and path.resolve().parent == base.resolve()
          and path.resolve().is_relative_to(ROOT), f"Недопустимый путь {path}")
    return path


def valid_day(value):
    check(date.fromisoformat(value).isoformat() == value, "Нужна дата ГГГГ-ММ-ДД")
    return value


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def save(path, data):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, ensure_ascii=False)


def import_zips():
    """Плоский ZIP: Иванов.py или одна папка студента с одной программой."""
    for archive in sorted((ROOT / "Выгрузки").glob("*.zip")):
        check(not archive.is_symlink(), f"Ссылка {archive}")
        match = re.fullmatch(r"(\d{4}-\d\d-\d\d)_(Задание_[123])", archive.stem)
        check(match, f"Ожидается имя 2026-12-21_Задание_1.zip, получено {archive.name}")
        day, task = match.groups()
        dest = child(child(WORK, valid_day(day)), task)
        pending = {}
        with ZipFile(archive) as z:
            check(sum(i.file_size for i in z.infolist()) <= 100_000_000, "Архив больше 100 МБ после распаковки")
            for info in z.infolist():
                if info.is_dir() or not info.filename.lower().endswith(".py"):
                    continue
                parts = info.filename.split("/")
                check(len(parts) <= 2 and all(re.fullmatch(r'[^<>:"/\\|?*\x00-\x1f]+', x)
                      and x.rstrip(" .") == x and not Path(x).is_reserved() for x in parts),
                      f"Нужен файл или одна папка студента: {info.filename}")
                sid = parts[0] if len(parts) == 2 else parts[0][:-3]
                check(sid.strip() == sid and sid and not Path(sid + ".py").is_reserved(),
                      f"Проверьте имя {info.filename}")
                target = child(dest, sid + ".py")
                check(target not in pending, f"Два решения студента в архиве: {sid}")
                raw = z.read(info)
                check(not target.exists() or target.read_bytes() == raw,
                      f"Файл уже есть с другим содержимым: {target}. Используйте новую дату.")
                pending[target] = raw
            check(pending, f"В {archive.name} нет .py")
        dest.mkdir(parents=True, exist_ok=True)
        for target, raw in pending.items():
            if not target.exists():
                with target.open("xb") as stream:
                    stream.write(raw)


def history():
    result = []
    for path in sorted(REPORT.glob("*/*/*/реестр.json")):
        result.extend(records(path))
    return sorted(result, key=lambda r: (r["дата"], r["запуск"], r["файл"]))


def key(row):
    return row["студент"].casefold(), row["задание"], row["код"]


def discover(day=None, task=None, regrade=False):
    previous = history()
    seen = {key(r) for r in previous}
    graded = {(key(r), r["условие"]) for r in previous}
    groups, skipped, changed = [], [], []
    days = [child(WORK, valid_day(day))] if day else sorted(WORK.iterdir())
    for folder in days:
        check(folder.is_dir(), f"Нужна папка даты: {folder}")
        child(WORK, valid_day(folder.name))
        for sub in sorted(folder.iterdir()):
            check(sub.is_dir() and sub.name in TASKS, f"Ожидается Задание_1, Задание_2 или Задание_3: {sub}")
            child(folder, sub.name)
            if task and sub.name != task:
                continue
            spec = ROOT / "Задания" / (sub.name + ".md")
            version = digest(spec)
            batch = []
            for path in sorted(sub.iterdir()):
                check(not path.is_dir(), f"Ожидаются .py прямо в {sub}")
                if path.suffix.lower() != ".py":
                    continue
                child(sub, path.name)
                check(path.stem.strip() == path.stem and path.stem, f"Некорректное имя {path}")
                r = dict(дата=folder.name, задание=sub.name, студент=path.stem,
                         файл=path.relative_to(WORK).as_posix(), код=digest(path), условие=version)
                pair = (key(r), version)
                if pair in graded:
                    skipped.append(r["файл"])
                elif key(r) in seen and not regrade:
                    changed.append(r["файл"])
                else:
                    batch.append(r)
                    graded.add(pair)
            if batch:
                groups.append(batch)
    return groups, skipped, changed


def prepare(group):
    run = datetime.now().strftime("%Y-%m-%d_%H-%M-%S-%f")
    first = group[0]
    folder = child(child(REPORT, first["дата"]), first["задание"]) / run
    folder.mkdir(parents=True)
    spec = ROOT / "Задания" / (first["задание"] + ".md")
    shutil.copyfile(spec, folder / "Условие.md")
    save(folder / "план.json", group)
    return folder.relative_to(ROOT).as_posix()


def records(path):
    try:
        rows = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as error:
        raise ValueError(f"{path.name}: {error}") from error
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError(f"{path.name}: нужен массив объектов")
    return rows


def field(row, key):
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Не заполнено поле «{key}» для {row.get('файл', 'темы')}")
    return value


def by_file(path, files, mentor=False):
    result = {}
    for row in records(path):
        name = field(row, "файл")
        if name not in files or name in result:
            raise ValueError(f"{path.name}: неизвестный или повторный файл {name}")
        if mentor:
            result[name] = [field(row, "совет"), field(row, "самопроверка")]
        else:
            score = row.get("оценка")
            if type(score) is not int or not 0 <= score <= 5:
                raise ValueError(f"{path.name}: для {name} нужна целая оценка от 0 до 5")
            result[name] = [score, field(row, "комментарий")]
    missing = set(files) - result.keys()
    if missing:
        raise ValueError(f"{path.name}: пропущены {', '.join(sorted(missing))}")
    return result


def collect(files, source):
    a, b, c = [by_file(source / f"{role}.json", files)
               for role in ("проверяющий", "рецензент", "арбитр")]
    data = {"grades": [[n, a[n][0], b[n][0], *c[n]] for n in files]}
    mentor = source / "наставник.json"
    topics = source / "методист.json"
    tips = by_file(mentor, files, mentor=True)
    data["mentor"] = [[n, *tips[n]] for n in files]
    data["topics"] = []
    for item in records(topics):
        names = item.get("файлы")
        if (not isinstance(names, list) or not names
                or not all(isinstance(n, str) and n in files for n in names)
                or len(names) != len(set(names))):
            raise ValueError("методист.json: проверьте список файлов по теме")
        data["topics"].append([field(item, "тема"), ", ".join(names),
                               field(item, "наблюдение"), field(item, "упражнение")])
    return data


def workbook(path, data):
    node = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node.exe"
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        out = Path(temp) / "book.xlsx"
        subprocess.run([node, ROOT / "excel.mjs", out], input=json.dumps(data).encode(), check=True)
        out.replace(path)


def summary():
    rows = history()
    if not rows:
        print("Пока нет проверенных работ.")
        return
    attempts, latest, students, scores, log = {}, {}, {}, {}, []
    for r in rows:
        student, task, code = key(r)
        pair = (student, task)
        students.setdefault(student, r["студент"])
        versions = attempts.setdefault(pair, {})
        attempt = versions.setdefault(code, len(versions) + 1)
        version = key(r)
        if version not in latest or r["запуск"] > latest[version]["запуск"]:
            latest[version] = r
        log.append([r["дата"], students[student], task, attempt, r["балл"],
                    r["тип"], r["файл"], r["запуск"]])
    for (student, task, _), record in latest.items():
        pair = (student, task)
        scores[pair] = max(record["балл"], scores.get(pair, 0))
    totals = [[students[s], *(scores.get((s, t)) for t in TASKS)] for s in sorted(students)]
    target = ROOT / "Сводная_ведомость.xlsx"
    workbook(target, dict(totals=totals, log=log))
    print(target)


def finish(source):
    folder = source.resolve()
    parts = folder.relative_to(REPORT).parts
    check(len(parts) == 3 and parts[1] in TASKS, "Выберите папку запуска из --prepare")
    marker = folder / "реестр.json"
    check(not marker.exists(), "Эта проверка уже завершена")
    group = records(folder / "план.json")
    check(group, "Пустой план")
    previous = history()
    seen = {key(r) for r in previous}
    graded = {(key(r), r["условие"]) for r in previous}
    files = []
    spec = ROOT / "Задания" / (parts[1] + ".md")
    check(digest(spec) == digest(folder / "Условие.md"), "Задание изменилось. Повторите подготовку.")
    for r in group:
        name = r["файл"]
        path = child(child(child(WORK, parts[0]), parts[1]), Path(name).name)
        check((r["дата"], r["задание"]) == parts[:2] and path.stem == r["студент"]
              and name == path.relative_to(WORK).as_posix() and digest(path) == r["код"]
              and digest(spec) == r["условие"], f"Изменились исходные данные: {name}")
        token = (key(r), r["условие"])
        check(token not in graded, f"Уже проверено: {name}")
        graded.add(token)
        files.append(name)
    data = collect(files, folder)
    data.update(day=parts[0], task=parts[1])
    for r, grade in zip(group, data["grades"]):
        r.update(балл=grade[3], запуск=parts[2],
                 тип="Переоценка" if key(r) in seen else "Сдача")
    daily = folder / "Оценки.xlsx"
    workbook(daily, data)
    temporary = folder / "реестр.tmp"
    temporary.write_text(json.dumps(group, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(marker)
    print(daily)
    summary()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--prepare", action="store_true", help="импортировать ZIP и создать планы")
    mode.add_argument("--finish", type=Path, help="собрать отчёт из пяти JSON")
    mode.add_argument("--summary", action="store_true", help="пересобрать ведомость по реестрам")
    parser.add_argument("--day", help="дата выгрузки ГГГГ-ММ-ДД")
    parser.add_argument("--task", choices=TASKS)
    parser.add_argument("--regrade", action="store_true", help="включить переоценку при изменении условия")
    args = parser.parse_args()
    if args.finish or args.summary:
        check(not (args.day or args.task or args.regrade), "Фильтры используются при выборе работ")
        return finish(args.finish) if args.finish else summary()
    for name in ("Выгрузки", "Работы", "Отчёты"):
        child(ROOT, name).mkdir(exist_ok=True)
    if args.prepare:
        if args.day:
            valid_day(args.day)
        import_zips()
    groups, skipped, changed = discover(args.day, args.task, args.regrade)
    plans = []
    for group in groups:
        item = {"работы": [r["файл"] for r in group]}
        if args.prepare:
            item["папка"] = prepare(group)
        plans.append(item)
    print(json.dumps(dict(партии=plans, повторы=skipped, изменено_задание=changed),
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except (ValueError, OSError, KeyError, BadZipFile, subprocess.CalledProcessError) as error:
        sys.exit(f"Ошибка: {error}")
