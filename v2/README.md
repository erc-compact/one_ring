# One Ring v2: Pulsar Searches from One YAML File

**One Ring v2** is a Nextflow pipeline for pulsar searches. It cleans filterbanks, searches them, folds the candidates and scores the folds. You describe the whole search in one YAML file, and the same file runs on a laptop with Docker or on an HPC cluster with Apptainer. The database is optional.

> v1, in the parent directory, is the version that COMPACT uses in production. v2 does not change any of its files, and you can use both from the same checkout. v2 does call some of v1's scripts, so keep the whole repository together.

---

## Table of Contents

* [Key Features](#key-features)
* [Quick Start](#quick-start)
* [Architecture Overview](#architecture-overview)
* [Requirements](#requirements)
* [Results](#results)
* [Repository Layout](#repository-layout)
* [Notes](#notes)
* [To Do](#to-do)
* [Contact](#contact)
* [Setup Guide](SETUP.md): a complete search, step by step
* [Settings](SETTINGS.md): every setting and its default
* [Notes for changing the code](AGENTS.md), for people and AI agents

---

## Key Features

* One YAML file per search. Every setting is checked before the first job starts, and `one_ring check` shows all jobs without running them.
* Acceleration ([Johnston & Kulkarni 1991](https://ui.adsabs.harvard.edu/abs/1991ApJ...368..504J/abstract)) and template bank searches ([Knispel 2011](https://ui.adsabs.harvard.edu/abs/2011PhDT.......293K/abstract), [Balakrishnan et al. 2022](https://ui.adsabs.harvard.edu/abs/2022MNRAS.511.1265B/abstract)) with peasoup.
* Acceleration ([Ransom et al. 2002](https://arxiv.org/abs/astro-ph/0204349)) and jerk searches ([Andersen & Ransom 2018](https://arxiv.org/abs/1807.07900)) with PRESTO, on CPUs, or on GPUs with PrestoZL.
* Fast folding searches for slow pulsars with riptide ([Morello et al. 2020](https://arxiv.org/abs/2004.03701)).
* Injection of synthetic pulsars with [INCEPTION](https://github.com/erc-compact/inception), and a table of which ones each search found.
* Folding with PulsarX, and scoring with PICS ([Zhu et al. 2014](https://arxiv.org/abs/1309.0776)) and v1's post-folding heuristics.
* Everything that COMPACT's searches use in v1: candidate picker, periods not to fold, overlapping segments and CandyJar packages.
* Runs with or without the One Ring database.
* All search tools run in containers.
* Safe resume support using `-resume`.

---

## Quick Start

Write a file called `my_search.yaml`:

```yaml
beams: data/*.fil
dm_plan:
  - {start: 0, end: 100, step: 0.1}
searches:
  - {name: acc50, engine: peasoup, acc_start: -50, acc_end: 50}
```

Look at the jobs first. This runs nothing:

```bash
/path/to/one_ring/v2/one_ring check my_search.yaml -profile docker
```

Then run them:

```bash
/path/to/one_ring/v2/one_ring run my_search.yaml -profile docker
```

Use `-profile contra` on the Contra cluster. The [Setup Guide](SETUP.md) goes through a complete search.

---

## Architecture Overview

```plaintext
beams -> (inject) -> clean -> search -> (pick) -> fold -> score -> (candyjar)
```

`plan` reads your YAML file and the headers of the filterbanks, checks everything, and writes the full list of beams and jobs to `plan.json`. Nextflow then runs the jobs. Steps in brackets only run when you ask for them.

Every search engine writes the same `candidates.xml`, in peasoup's layout. Folding, scoring and the database read only that file, so they work in the same way for every engine.

With `database: true`, each task also writes a JSON event through the [`nf-live-tracking`](https://github.com/vishnubk/nf-live-tracking) plugin. A watchdog sends these to Kafka, which writes them to the database, as in v1. The run does not wait for any of this, so it continues if Kafka is down, and you can start the watchdog later.

---

## Requirements

**1. Nextflow 23.04 or later**

* Needs Java. See the [installation instructions](https://www.nextflow.io/docs/latest/getstarted.html)

**2. Docker or Apptainer**

* Docker for a single computer, Apptainer on a cluster

**3. An NVIDIA GPU**

* For peasoup and PrestoZL. Everything else runs on CPUs

**4. Only with the database**

* The [`nf-live-tracking`](https://github.com/vishnubk/nf-live-tracking) plugin, Kafka, and MariaDB or MySQL. See [v1's setup guide](../SETUP.md)

---

## Results

```plaintext
results/
├── plan.json                          # Every beam and job, with all settings filled in
├── filterbanks/                       # With keep_filterbank: the cleaned data
├── candyjar.tar.gz                    # With candyjar: all folds, to view in CandyJar
├── injections_found.csv               # With inject: which synthetic pulsars each search found
└── <target>/<start time>/<beam>/
    ├── search/<search>_<segment>/dm_<start>_<end>/
    │   └── candidates.xml             # What the search found
    └── fold/<search>_<segment>/dm_<start>_<end>/
        ├── *.png                      # Fold plots
        ├── search_fold_merged.csv     # Search and fold values of every candidate
        └── search_*_merged.csv        # The same with the scores
```

`<segment>` is `full` for the whole observation and, for example, `1of4` for the first quarter.

---

## Repository Layout

```plaintext
v2/
├── one_ring            # The command you run
├── main.nf             # Main Nextflow pipeline
├── modules/            # Definition of each step in main.nf
├── bin/                # Python scripts that run inside the containers
├── conf/               # One config per cluster or machine (e.g. contra.config)
├── examples/           # YAML files to start from
├── database/           # Database changes that v2 needs
├── docker/             # Images to build yourself
└── tests/              # Unit tests and a test database
```

---

## Notes

* Accelerations are positive away from us.
* Periods are as measured at the telescope. The data are not barycentred.
* In `candidates.xml`, period, acceleration and jerk refer to `segment_pepoch`. This is the middle of the segment, or for peasoup the middle of its FFT, which is later when `fft_size` is longer than the segment.
* Template bank candidates are the exception. Their `segment_pepoch` is the start of the segment, and `period` is the pulsar's own period. The orbit is in `pb` (days), `a1` (light seconds), `t0` (MJD) and `omega` (degrees).
* v2's default settings are lighter than COMPACT's: they keep and fold fewer candidates. For a COMPACT search, start from `examples/compact_acceleration.yaml` or `examples/compact_template_bank.yaml`, which hold the settings of v1's production searches.
* To run the unit tests: `python3 -m unittest discover v2/tests`
* To check every file in `examples/`, without running a search: `v2/tests/check_examples.sh`
* To search and fold two fake pulsars with PRESTO, riptide and PulsarX: `v2/tests/search_test.sh`. It needs Docker and the riptide image, but no GPU
* GitHub runs all three on every pull request that changes v2. peasoup needs a GPU, so test it on Contra before a release.

---

## To Do

* Add profiles for Hercules, OzSTAR and Ngarrgu

---

## Contact

For bug reports, feature requests, or questions, please open an [issue](https://github.com/erc-compact/one_ring/issues) or reach out directly.
