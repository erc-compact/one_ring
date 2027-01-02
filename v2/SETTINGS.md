# One Ring v2: Settings

Every setting you can use in the YAML file, with its default. You only need to write the ones you want to change. The [Setup Guide](SETUP.md) explains how they fit together, and [examples/](examples) has complete files:

* [quick_look.yaml](examples/quick_look.yaml): the shortest useful search
* [globular_cluster.yaml](examples/globular_cluster.yaml): tied-array beams, with the database
* [injection.yaml](examples/injection.yaml): synthetic pulsars
* [jerk_search.yaml](examples/jerk_search.yaml): acceleration and jerk searches with PRESTO
* [slow_pulsars.yaml](examples/slow_pulsars.yaml): riptide
* [compact_acceleration.yaml](examples/compact_acceleration.yaml) and [compact_template_bank.yaml](examples/compact_template_bank.yaml): the settings of COMPACT's production searches

---

## Table of Contents

* [The Run](#the-run)
* [Every Search](#every-search)
* [peasoup](#peasoup)
* [presto](#presto)
* [riptide](#riptide)
* [Folding](#folding)
* [Injection](#injection)

---

## The Run

| Setting | Default | Meaning |
|---|---|---|
| `beams` | required | A filterbank path or pattern, a list of them, or a CSV file ([example](examples/beams.csv)) |
| `dm_plan` | required | Rows of `start`, `end` (included) and `step`, with an optional `coherent_dm`. Each row is a separate job |
| `searches` | required | One block per search |
| `output_dir` | `results` | Where results go |
| `clean` | on | Settings for filtool, see below. `clean: false` searches the files as they are |
| `fold` | on | See [Folding](#folding). `fold: false` stops after the search |
| `inject` | off | See [Injection](#injection) |
| `telescope` | `meerkat` | Passed to filtool and PulsarX |
| `database`, `database_env` | `false` | Record the run in the database, with the login in this file |
| `project`, `pipeline_name` | `COMPACT`, `one_ring_v2` | Names used in the database |
| `keep_filterbank` | `false` | Write the cleaned filterbanks to `filterbanks` in the results instead of the work directory |
| `keep_archives` | `false` | Also copy the `.ar` files to the results |
| `candyjar` | none | The `apsuse.meta` file of the observation. Packs all folds, with plots and PICS scores, for CandyJar |
| `images` | from the profile | Use another container image, for example `images: {pulsarx: /path/to/pulsarx.sif}`. Template bank candidates are folded with `pulsarx_bank` instead |
| `mounts` | none | Extra directories the containers must see (Docker only). The directory you start from is always visible. Docker can't mount a directory with a colon in its path |

### clean

| Setting | Default | Meaning |
|---|---|---|
| `rfi_filter` | `kadaneF 8 4 zdot` | filtool's `-z`. Bad channels can follow, for example `kadaneF 8 4 zdot zap 949.875 954.125` |
| `time_decimation_factor`, `freq_decimation_factor` | 1, 1 | Average this many samples or channels |
| `nbits`, `mean`, `std` | 8, 128, 6 | Scaling of the output |
| `extra_args` | none | Other filtool options |

---

## Every Search

| Setting | Default | Meaning |
|---|---|---|
| `name` | required | Your name for the search; used in directory names |
| `engine` | required | `peasoup`, `presto` or `riptide` |
| `segments` | `[1]` | `2` searches both halves, and `[1, 2, 4]` the full length, both halves and all quarters. `{name: start, start_sample: 0, nsamples: 1000000}` is one exact piece, and `{nsamples: 8388608, overlap: 0.5}` gives overlapping pieces of one length. These are called `chunk1of7` and so on, unless you add a `name`. Samples are counted after cleaning |
| `fold` | | Changes any fold setting for this search only; `fold: false` skips folding |

---

## peasoup

Acceleration or template bank search on GPUs. Set `acc_start` and `acc_end`, or `keplerian_template_bank`.

| Setting | Default | Meaning |
|---|---|---|
| `acc_start`, `acc_end` | none | Accelerations to search, in m/s² |
| `keplerian_template_bank` | none | File with an orbital template bank, or a pattern such as `bank_ck*.txt` to search each part as its own job |
| `min_snr` | 8 | Detection threshold |
| `nharmonics` | 4 | Number of harmonic sums: 4 adds up to 16 harmonics |
| `total_cands_limit` | 1000 | Keep at most this many candidates per job |
| `min_freq`, `max_freq` | 0.1, 1100 | Spin frequencies to search, in Hz |
| `fft_size` | next power of 2 | Length of the FFT. Shorter data are padded |
| `accel_tol`, `acc_pulse_width`, `dm_pulse_width` | peasoup's own | Control the steps in acceleration |
| `ram_limit_gb` | 45 | Memory peasoup may use |
| `ngpus` | 1 | GPUs per job |
| `birdie_list`, `chan_mask` | none | Frequencies and channels to ignore |
| `extra_args` | none | Other peasoup options |

---

## presto

Fourier-domain acceleration and jerk search with PRESTO on CPUs. `gpu: true` uses [PrestoZL](https://github.com/zhejianglab/PrestoZL), its GPU version, with the same settings and results.

| Setting | Default | Meaning |
|---|---|---|
| `gpu` | `false` | Search with PrestoZL on a GPU |
| `acc_max` | none | Search -`acc_max` to +`acc_max`, in m/s². Needs `max_freq` |
| `jerk_max` | none | Also search -`jerk_max` to +`jerk_max`, in m/s³. Needs `max_freq` |
| `zmax` | 200 | Instead of `acc_max`: the largest drift, in Fourier bins |
| `wmax` | none | Instead of `jerk_max`: the largest change of the drift, in bins |
| `numharm` | 8 | Harmonics summed: 1, 2, 4, 8, 16 or 32 |
| `min_sigma` | 4 | Detection threshold |
| `min_freq` | 1 | Lowest spin frequency in Hz |
| `max_freq` | none | Highest frequency in Hz, harmonics included: 1000 covers two harmonics of a 500 Hz pulsar. Lowering it makes jerk searches much faster |
| `remove_harmonics` | `true` | Drop signals whose frequency is a simple ratio of a stronger one |
| `downsample`, `nsub`, `mask` | 1, auto, none | For `prepsubband`. `mask` is an rfifind mask |
| `rednoise`, `zaplist` | `false`, none | Whiten the spectrum with `rednoise`; frequencies to ignore |
| `processes` | auto | DMs searched at once: one per CPU, or 1 on a GPU |
| `batch_size` | 1 | PrestoZL's `-batchsize` |
| `total_cands_limit`, `extra_args` | 1000, none | As for peasoup; `extra_args` go to `accelsearch` |

### Accelerations and Fourier bins

PRESTO works in Fourier bins. An acceleration *a* moves a harmonic at frequency *f* by z = *a f T*² / *c* bins in a segment of length *T*, and a jerk *j* gives w = *j f T*³ / *c*. v2 converts `acc_max` and `jerk_max` for each segment at `max_freq`, so the full range is covered at every frequency. `one_ring check` shows the values.

PRESTO stops at z = 1200 and w = 4000. If a search needs more, v2 stops before any job starts and tells you the largest range that fits. Large ranges are slow.

### Notes

* `remove_harmonics` can also drop a real pulsar whose frequency is close to a simple ratio of a brighter one's. Set it to `false` when a field has bright known pulsars, as many globular clusters do.
* In `candidates.xml`, `snr` holds PRESTO's sigma.
* The end of each segment is trimmed by up to about 1%, to a length that is quick to transform.

---

## riptide

Fast folding search with [riptide](https://github.com/v-morello/riptide), for slow pulsars with narrow pulses.

| Setting | Default | Meaning |
|---|---|---|
| `period_min`, `period_max` | 0.5, 20 | Periods to search, in s. `period_max` is lowered to 1/8 of the segment if it is longer |
| `min_snr` | 7 | Detection threshold |
| `median_width` | 5 | Running median in s that removes slow baseline changes. Keep it well above the pulse width |
| `ranges` | auto | Replaces `period_min` and `period_max` with rows of `period_min`, `period_max`, `bins_min` and `bins_max` |
| `downsample` | auto | As much as the phase bins allow |
| `remove_harmonics` | `true` | Drop signals related to a stronger one, with the same risk as for presto |
| `plots` | `false` | Also save riptide's own plot of every candidate |
| `mask`, `nsub`, `total_cands_limit` | none, auto, 1000 | As for presto |

The time series of all DMs are written to the work directory at once. They take 4 bytes per sample and DM, after downsampling.

---

## Folding

These go in the `fold` block of the run, for all searches, or of one search.

| Setting | Default | Meaning |
|---|---|---|
| `min_snr` | 8.5; presto 6; riptide 8 | Fold candidates at or above this search S/N |
| `select` | none | Replaces `min_snr` with ranges, for example `{period: [0.001, 0.02], snr: [8, 1000], max_candidates: 50}`. A candidate is folded if any line accepts it. `max_candidates` limits that line. You can use any value in `candidates.xml`, such as `dm`, `acc` or `nh` |
| `max_candidates` | 100 | Fold at most this many per job, strongest first |
| `avoid` | none | A CSV file of periods not to fold, with the columns `period_ms`, `period_tolerance_ms`, `dm` and `dm_tolerance` |
| `remove_duplicates` | `false` | Fold a signal that was found many times only once, see below |
| `period_tolerance`, `dm_tolerance` | 1e-8 s, 100 | For `remove_duplicates` |
| `template` | `auto` | Fold template. `auto` picks the MeerKAT L-band or UHF one |
| `heuristics` | `true` | Write the alpha, beta, gamma and delta scores |
| `pics`, `pics_models` | `false`, none | Also score with PICS, using the models in this directory |
| `nbin_plan` | `-b 32 --nbinplan 0.01 64` | Phase bins: 32, and 64 for periods above 0.01 s |
| `nsubband`, `subint_length` | 64, auto | Subbands, and the length of a subintegration in s. `auto` is 1/64 of the segment |
| `algorithm`, `clfd_q_value`, `rfi_filter`, `extra_args` | `render`, 2, none, none | Passed to PulsarX |

### remove_duplicates

This is v1's candidate picker. It compares all candidates of one beam, search and segment, across all DM rows and coherent DMs, and makes the same choice as CandyPicker with v1's settings. The strongest candidate is kept, and weaker ones with the same period or a multiple of it are left out.

* A signal found only twice is folded twice, as in v1.
* Two files next to `candidates.xml`, ending in `_picked.xml` and `_rejected.xml`, show the result.

---

## Injection

These go in the `inject` block. `inception` itself, the path to your copy of INCEPTION, is a setting of the run.

| Setting | Default | Meaning |
|---|---|---|
| `pulsars` | | The pulsars to add, with INCEPTION's own parameter names |
| `common` | none | Parameters shared by all of them. `DM_const: historical` and `DM_smear: exact` are always set unless you change them |
| `plan` | | An INCEPTION plan file, instead of `pulsars` and `common` |
| `copies` | 1 | Make this many injected versions of each beam, each with its own random numbers |
| `seed` | 1 | Change it to draw new random numbers |
| `originals` | `false` | Also search the beams without injected pulsars |
| `noise` | none | `[mean, std]` replaces the data with Gaussian noise first |
| `ephem` | `builtin` | Solar system ephemeris |

### injections_found.csv

* Injected beams are named `<beam>_inj1`, `<beam>_inj2` and so on. In the database they have their own type, `INJECTED`, so their candidates can't be mistaken for real ones.
* The table gives the spin period and acceleration that each segment should show, orbit included. For a template bank search it gives the pulsar's own period.
* A pulsar outside every `dm_plan` row is not listed. Neither is one injected from a PINT ephemeris.
