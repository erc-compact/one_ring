# Notes for agents working on One Ring v2

Read [README.md](README.md) first. [SETUP.md](SETUP.md) shows how to run a search, and [SETTINGS.md](SETTINGS.md) lists every
setting. This file holds what you need to change the code safely. Keep all four up to date (see [Documentation](#documentation)).

## Limits

- v2 lives entirely in this directory. Do not change v1, which is everything else in the repository: COMPACT uses it for
  production. v2 does call some v1 files (`scripts/`, `include/fold_templates`, `include/avro_schema`).
- Never test against COMPACT's production checkout, database, Kafka or watchdog. Use `database: false`, or a test database
  made from `tests/schema.sql`, or the private services in `tests/kafka`.
- `database/upgrade.sql` changes the database. Do not run it on a production database unless its owner asks for that.
- Submitting to a cluster uses shared time. Try `one_ring check` and a small local run first.

## Where things are

Steps: plan -> (inject) -> clean -> search -> (pick) -> fold -> score -> (candyjar), and recover for injections.

Engines: peasoup, PRESTO, riptide.

| File | What it does |
|---|---|
| `one_ring` | Starts Nextflow with the right configuration |
| `main.nf` | Connects the steps. Each step is a process in `modules/` |
| `bin/plan.py` | All settings, their defaults and checks. Writes `plan.json`, the list of beams and jobs |
| `bin/candidates.py` | Reads and writes `candidates.xml`, the file that every engine makes |
| `bin/dedisperse.py`, `bin/presto_search.py` | Dedisperse with PRESTO, run its searches and convert the results |
| `bin/riptide_search.py` | Searches the dedispersed time series with riptide |
| `bin/inject.py`, `bin/recover.py` | Add synthetic pulsars with INCEPTION, and report which were found |
| `bin/pick.py` | Leaves out repeated detections before folding |
| `bin/fold.py` | Selects candidates and folds them with PulsarX |
| `bin/candyjar.py` | Packs the folds for CandyJar |
| `bin/records.py` | Looks up and creates database rows when a run starts |
| `bin/database_watchdog.py` | Turns v2's event files into v1's Kafka messages. It subclasses v1's watchdog |
| `conf/` | One file per place to run: images, resources, scheduler |

## Check a change

```bash
python3 -m unittest discover v2/tests                     # seconds, needs only numpy
v2/tests/check_examples.sh                                # under a minute, 'check' on every file in examples/
v2/tests/search_test.sh                                   # 1-2 minutes, needs Docker: finds and folds two fake pulsars
v2/one_ring check my_search.yaml -profile docker          # lists the jobs, runs nothing
```

GitHub runs the first three on pull requests (`.github/workflows/`). Keep the first two free of containers, and all of them short.
An example that names a new kind of file needs a line in `check_examples.sh` that replaces it. Nothing on GitHub runs peasoup,
because it needs a GPU: after a change to it, run a short search on a machine that has one.

For a full run, make data with `tests/make_filterbank.py` and run it with `-profile docker`. Then run it again with
`-resume`: only `plan` should repeat. If you touched anything that goes to the database, run with `database: true` and a test
database, then `tests/watchdog_without_kafka.py`, or `tests/kafka/start.sh` for the whole path.

## Rules that are easy to break

- **Settings:** add them to the tables at the top of `bin/plan.py`. One that `main.nf` or a module reads as `params.<name>`
  also needs its default in `nextflow.config`. An unknown or impossible value must stop the run before any job
  starts, with a message that says what to write instead.
- **Scripts in `bin/`** run inside the image of their step, and most images have few packages. Use only Python's standard
  library, unless the script already imports more.
- **Candidates:** later steps read only `candidates.xml`. Accelerations are positive away from us. Period and acceleration
  refer to `segment_pepoch`; the notes in the README say where that is for each engine. A mistake here gives blurred folds, not an error.
- **File names:** PulsarX cuts long names, so `bin/fold.py` folds under a short name and renames afterwards.
- **PulsarX images:** template bank candidates are folded with `images.pulsarx_bank`, everything else with `images.pulsarx`.
  Older PulsarX images only approximate the orbit: a 2.5-hour orbit lost a third of its S/N, without any error. Check a new image with
  a fake binary pulsar before you change either.
- **Colons:** result directories contain start times such as `21:34:17`, and containers cannot mount such paths.
- **Results for the database:** a process reports them through `output_dp`, `output_dp_id` and `publish_dir`, in
  matching order.
- **Resume:** inputs must be the same, and in the same order, in every run. Sort anything collected from several jobs.
- **Empty results:** a search or fold that finds nothing is a success and must be recorded as one.
- **Picker:** `bin/pick.py` must choose exactly what v1's CandyPicker chooses, including that a signal found
  only twice is kept twice.
- **Users in Docker:** the containers run as the person who started the run, who is not in the image's list of users. `conf/docker.config`
  adds them, because PRESTO crashes without it. Test as a normal user: as root, nothing of this shows.

## Add an engine

1. List its settings in `ENGINES`, any checks in `COMPLETE`, and a short description in `RANGES`, in `bin/plan.py`.
2. Add `modules/<engine>.nf` with the same inputs and outputs as `modules/peasoup.nf`.
3. Add its branch in `main.nf`, and its name in `bin/database_watchdog.py`.
4. Give it a section in `SETTINGS.md` and a line in step 6 of `SETUP.md`.

## Documentation

Every change updates the documentation in the same commit:

- `README.md` is the overview: features, requirements, results, notes and the To Do list. Remove an item there when it is done.
- `SETUP.md` is the step-by-step guide. Every command in it must work as written.
- `SETTINGS.md` lists every setting, with its default from `bin/plan.py`.
- `AGENTS.md` is for changing the code: new files, and rules that are not obvious from the code.
- Add or update a file in `examples/` when a feature needs more than one setting.
- Write the first three for people, in the style they have now: short numbered steps, a command first and then what it does,
  one line per paragraph, and **Important** for what can go wrong.
