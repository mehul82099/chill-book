# chill-book

Offline cold-chain temperature log for small food businesses. Record
thermometer readings for your fridges, freezers and display units, and see
exactly when a unit went out of range, for how long, and how far. The answer
to "was the chicken fridge warm last Tuesday, and from when to when" without
a spreadsheet.

Zero dependencies. Python 3.9+. Single file. Data lives in one JSON store
written with atomic replace.

## Why this exists

Razorpay's [Fix My Itch](https://razorpay.com/m/fix-my-itch/) list includes
the problem "How do consumers verify cold chain integrity?" (Food & Beverage,
itch score 70, entry re-verified live on the itch page on 2026-11-28). The
list is AI-curated from crowdsourced problems; inclusion is not proof of
market demand.

Consumer-facing verification needs sensors, QR codes and supply-chain data.
This repo is the much smaller shop-side piece: a free, offline log a small
kitchen, cloud kitchen, dairy or ice-cream seller can keep with manual
thermometer readings, so their own cold-chain records exist at all.

## Landscape (checked 2026-11-28)

A web search on 2026-11-28 for cold chain temperature monitoring for small
food businesses surfaced several commercial products: Innosk, FoodReady,
CoolerTemperatureLog, Chillverify, ChillSafe, Kelsius CoolCheck, and others.
Most are IoT sensor platforms or food-safety SaaS with subscriptions.
Monitoring as a product category is well covered; this repo makes no
uniqueness claim. It differs only in scope: free, offline, single file, no
hardware, no account, manual readings in and a breach report out.

## Install

```sh
curl -O https://raw.githubusercontent.com/mehul82099/chill-book/main/chill_book.py
python3 chill_book.py --help
```

No pip install, no dependencies. Python 3.9 or newer.

## Usage

The demo below was run verbatim. Register units with their allowed range,
then log readings (timestamps optional, default is now):

```console
$ python3 chill_book.py --db demo.json add-unit kitchen-fridge --min 0 --max 5
added unit U1 'kitchen-fridge' (allowed 0.0 to 5.0 C)
$ python3 chill_book.py --db demo.json add-unit ice-cream-freezer --min -25 --max -15
added unit U2 'ice-cream-freezer' (allowed -25.0 to -15.0 C)
$ python3 chill_book.py --db demo.json log kitchen-fridge 3.2 --at "2026-11-28 08:00"
logged T1: U1 'kitchen-fridge' 3.2 C at 2026-11-28T08:00:00 (in range)
$ python3 chill_book.py --db demo.json log kitchen-fridge 6.1 --at "2026-11-28 12:00"
logged T2: U1 'kitchen-fridge' 6.1 C at 2026-11-28T12:00:00 (OUT OF RANGE)
$ python3 chill_book.py --db demo.json log kitchen-fridge 7.4 --at "2026-11-28 14:00"
logged T3: U1 'kitchen-fridge' 7.4 C at 2026-11-28T14:00:00 (OUT OF RANGE)
$ python3 chill_book.py --db demo.json log kitchen-fridge 4.2 --at "2026-11-28 16:00"
logged T4: U1 'kitchen-fridge' 4.2 C at 2026-11-28T16:00:00 (in range)
$ python3 chill_book.py --db demo.json log ice-cream-freezer -19.5 --at "2026-11-28 08:00"
logged T5: U2 'ice-cream-freezer' -19.5 C at 2026-11-28T08:00:00 (in range)
$ python3 chill_book.py --db demo.json log ice-cream-freezer -12.0 --at "2026-11-28 15:00"
logged T6: U2 'ice-cream-freezer' -12.0 C at 2026-11-28T15:00:00 (OUT OF RANGE)
```

See where each unit stands and what breached:

```console
$ python3 chill_book.py --db demo.json status
U1 'kitchen-fridge': last 4.2 C at 2026-11-28T16:00:00 (in range), 4 reading(s)
U2 'ice-cream-freezer': last -12.0 C at 2026-11-28T15:00:00 (OUT OF RANGE), 2 reading(s)
$ python3 chill_book.py --db demo.json report
chill-book report
U1 'kitchen-fridge' (allowed 0.0 to 5.0 C): 4 reading(s), 1 breach excursion(s)
  breach 1: 2026-11-28T12:00:00 -> 2026-11-28T16:00:00 (240 min), 2 reading(s), min 6.1 C, max 7.4 C
U2 'ice-cream-freezer' (allowed -25.0 to -15.0 C): 2 reading(s), 1 breach excursion(s)
  breach 1: 2026-11-28T15:00:00 -> ongoing (last out-of-range 2026-11-28T15:00:00), 1 reading(s), min -12.0 C, max -12.0 C
total breach excursions: 2
```

Export every reading with its in-range flag for a spreadsheet or an
inspector:

```console
$ python3 chill_book.py --db demo.json export readings.csv
wrote readings.csv
```

## How breach detection works

Readings for a unit are sorted by timestamp (ties keep log order). A breach
excursion is a maximal run of consecutive out-of-range readings. The run ends
at the first later in-range reading, whose timestamp also gives the
resolution time and the excursion duration. The real drift could have
started or ended anywhere between samples, so with sparse readings this
duration is neither a proven upper nor a lower bound on the true
out-of-range window - log more often for tighter bounds. Without a later
in-range reading the excursion is reported as ongoing.

Limits are inclusive: a reading exactly at `--min` or `--max` is in range.

## Limits

- Manual readings only. No sensors, no alerts, no SMS: the log knows what you
  typed into it.
- Celsius only, one decimal place.
- Excursion times are bounded by your reading times, not by the real moment
  the unit drifted (see above).
- This is a record keeper, not food-safety, HACCP or FSSAI compliance
  software or advice.
- Durability is limited to the tested behavior: the JSON store is written by
  atomic replace, so a failed write does not truncate the previous store.
  Keep your own backups; nothing else is guaranteed.

## Tests

```sh
python3 -m unittest -v
```

32 tests cover unit and reading validation, inclusive range boundaries,
timestamp formats, lookup by unit id or name, bounded and ongoing excursion
detection, multiple excursions and multiple units, time-vs-insertion
ordering, status/report/export output, CSV export, persistence, corrupt and
wrong-version stores, and atomic-write behavior. CI runs the same suite on
Ubuntu and Windows with Python 3.9 and 3.13.

## License

MIT. Copyright (c) 2026 Mehul Jhabak. See [LICENSE](LICENSE).
