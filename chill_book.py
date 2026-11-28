#!/usr/bin/env python3
"""chill-book: offline cold-chain temperature log for small food businesses.

Record thermometer readings for fridges, freezers and display units, and see
exactly when a unit went out of range, for how long, and how far.

Zero-dependency. Python 3.9+. Single JSON store written with atomic replace.

Data model
----------
unit:    id, name (unique), min_temp, max_temp (Celsius, inclusive limits)
reading: id, unit id, at (ISO 8601 timestamp), temp (Celsius)

A breach excursion is a maximal run of consecutive out-of-range readings for
one unit. It is bounded when a later in-range reading exists, otherwise it is
reported as ongoing.
"""

import argparse
import csv
import datetime
import json
import os
import sys
import tempfile
from decimal import Decimal, InvalidOperation

DB_VERSION = 1


class ChillError(Exception):
    """User-facing error: printed with exit code 2."""


def parse_temp(value, field):
    try:
        temp = Decimal(str(value).strip())
    except (InvalidOperation, AttributeError):
        raise ChillError("invalid %s temperature %r" % (field, value))
    return temp.quantize(Decimal("0.1"))


def parse_timestamp(value):
    text = value.strip()
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S",
                "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(text, fmt).replace(microsecond=0)
        except ValueError:
            continue
    raise ChillError(
        "invalid timestamp %r (want YYYY-MM-DD HH:MM or ISO 8601)" % value)


def now_local():
    return datetime.datetime.now().replace(microsecond=0)


def empty_db():
    return {
        "version": DB_VERSION,
        "units": [],
        "readings": [],
        "counters": {"unit": 0, "reading": 0},
    }


def load_db(path):
    if not os.path.exists(path):
        return empty_db()
    with open(path, "r", encoding="utf-8") as handle:
        try:
            data = json.load(handle)
        except json.JSONDecodeError as exc:
            raise ChillError("store %s is not valid JSON: %s" % (path, exc))
    if data.get("version") != DB_VERSION:
        raise ChillError("store %s has unsupported version %r" % (path, data.get("version")))
    return data


def save_db(path, data):
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp_path = tempfile.mkstemp(prefix=".chill-book-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(tmp_path, path)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def next_id(data, kind):
    data["counters"][kind] += 1
    prefix = {"unit": "U", "reading": "T"}[kind]
    return "%s%d" % (prefix, data["counters"][kind])


def find_unit(data, name_or_id):
    for unit in data["units"]:
        if unit["id"] == name_or_id or unit["name"] == name_or_id:
            return unit
    raise ChillError("unknown unit %r" % name_or_id)


def unit_readings(data, unit_id):
    rows = [r for r in data["readings"] if r["unit_id"] == unit_id]
    rows.sort(key=lambda r: (r["at"], int(r["id"][1:])))
    return rows


def in_range(unit, temp):
    return Decimal(unit["min_temp"]) <= Decimal(temp) <= Decimal(unit["max_temp"])


def excursions(unit, readings):
    """Split one unit's sorted readings into out-of-range runs."""
    result = []
    current = None
    for reading in readings:
        if not in_range(unit, reading["temp"]):
            if current is None:
                current = []
            current.append(reading)
        else:
            if current is not None:
                result.append((current, reading))
                current = None
    if current is not None:
        result.append((current, None))
    return result


def describe_excursion(run, closer, seq):
    temps = [Decimal(r["temp"]) for r in run]
    start = run[0]["at"]
    last = run[-1]["at"]
    if closer is not None:
        end = closer["at"]
        start_dt = datetime.datetime.fromisoformat(start)
        end_dt = datetime.datetime.fromisoformat(end)
        minutes = int((end_dt - start_dt).total_seconds() // 60)
        state = "%s -> %s (%d min)" % (start, end, minutes)
    else:
        state = "%s -> ongoing (last out-of-range %s)" % (start, last)
    return {
        "seq": seq,
        "state": state,
        "readings": len(run),
        "min": str(min(temps)),
        "max": str(max(temps)),
    }


def cmd_add_unit(args):
    data = load_db(args.db)
    min_temp = parse_temp(args.min, "min")
    max_temp = parse_temp(args.max, "max")
    if min_temp >= max_temp:
        raise ChillError("min temperature must be below max temperature")
    if any(u["name"] == args.name for u in data["units"]):
        raise ChillError("a unit named %r already exists" % args.name)
    unit_id = next_id(data, "unit")
    data["units"].append({
        "id": unit_id,
        "name": args.name,
        "min_temp": str(min_temp),
        "max_temp": str(max_temp),
    })
    save_db(args.db, data)
    print("added unit %s %r (allowed %.1f to %.1f C)"
          % (unit_id, args.name, min_temp, max_temp))


def cmd_log(args):
    data = load_db(args.db)
    unit = find_unit(data, args.unit)
    temp = parse_temp(args.temp, "reading")
    at = parse_timestamp(args.at).isoformat() if args.at else now_local().isoformat()
    reading_id = next_id(data, "reading")
    data["readings"].append({
        "id": reading_id,
        "unit_id": unit["id"],
        "at": at,
        "temp": str(temp),
    })
    save_db(args.db, data)
    flag = "in range" if in_range(unit, str(temp)) else "OUT OF RANGE"
    print("logged %s: %s %r %.1f C at %s (%s)"
          % (reading_id, unit["id"], unit["name"], temp, at, flag))


def cmd_status(args):
    data = load_db(args.db)
    if not data["units"]:
        print("no units yet")
        return
    for unit in data["units"]:
        rows = unit_readings(data, unit["id"])
        if not rows:
            print("%s %r: no readings (allowed %.1f to %.1f C)"
                  % (unit["id"], unit["name"],
                     Decimal(unit["min_temp"]), Decimal(unit["max_temp"])))
            continue
        last = rows[-1]
        state = "in range" if in_range(unit, last["temp"]) else "OUT OF RANGE"
        print("%s %r: last %.1f C at %s (%s), %d reading(s)"
              % (unit["id"], unit["name"], Decimal(last["temp"]),
                 last["at"], state, len(rows)))


def cmd_report(args):
    data = load_db(args.db)
    print("chill-book report")
    total = 0
    for unit in data["units"]:
        rows = unit_readings(data, unit["id"])
        runs = excursions(unit, rows)
        total += len(runs)
        print("%s %r (allowed %.1f to %.1f C): %d reading(s), %d breach excursion(s)"
              % (unit["id"], unit["name"], Decimal(unit["min_temp"]),
                 Decimal(unit["max_temp"]), len(rows), len(runs)))
        for seq, (run, closer) in enumerate(runs, start=1):
            info = describe_excursion(run, closer, seq)
            print("  breach %d: %s, %d reading(s), min %.1f C, max %.1f C"
                  % (info["seq"], info["state"], info["readings"],
                     Decimal(info["min"]), Decimal(info["max"])))
    if not data["units"]:
        print("no units yet")
    else:
        print("total breach excursions: %d" % total)


def cmd_export(args):
    data = load_db(args.db)
    units_by_id = {u["id"]: u for u in data["units"]}
    with open(args.out, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["unit_id", "unit_name", "at", "temp_c", "in_range"])
        for reading in sorted(data["readings"],
                              key=lambda r: (r["at"], int(r["id"][1:]))):
            unit = units_by_id.get(reading["unit_id"])
            writer.writerow([
                reading["unit_id"],
                unit["name"] if unit else "",
                reading["at"],
                reading["temp"],
                "yes" if unit and in_range(unit, reading["temp"]) else "no",
            ])
    print("wrote %s" % args.out)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="chill-book",
        description="Offline cold-chain temperature log (zero-dependency).")
    parser.add_argument("--db", default="chill-book.json",
                        help="path to the JSON store (default: chill-book.json)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("add-unit", help="register a fridge/freezer/display unit")
    p.add_argument("name", help="unique unit name, e.g. kitchen-fridge")
    p.add_argument("--min", required=True, help="minimum allowed temperature in C")
    p.add_argument("--max", required=True, help="maximum allowed temperature in C")
    p.set_defaults(func=cmd_add_unit)

    p = sub.add_parser("log", help="log a temperature reading")
    p.add_argument("unit", help="unit id or name")
    p.add_argument("temp", help="temperature in C")
    p.add_argument("--at", help="reading time (YYYY-MM-DD HH:MM or ISO 8601); default now")
    p.set_defaults(func=cmd_log)

    p = sub.add_parser("status", help="last reading and range state per unit")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("report", help="breach excursions per unit")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("export", help="write all readings to a CSV")
    p.add_argument("out", help="output CSV path")
    p.set_defaults(func=cmd_export)

    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        args.func(args)
    except ChillError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
