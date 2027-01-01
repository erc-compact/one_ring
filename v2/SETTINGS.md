# One Ring v2: Settings

Every setting you can use in the YAML file, with its default. You only need to write the ones you want to change. The [Setup Guide](SETUP.md) explains how they fit together, and [examples/](examples) has complete files:

* [quick_look.yaml](examples/quick_look.yaml): the shortest useful search
* [globular_cluster.yaml](examples/globular_cluster.yaml): tied-array beams, with the database
* [injection.yaml](examples/injection.yaml): synthetic pulsars

---

## Table of Contents

* [The Run](#the-run)
* [Every Search](#every-search)
* [peasoup](#peasoup)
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
| `keep_filterbank`, `keep_archives` | `false` | Also copy the cleaned filterbanks, or the `.ar` files, to the results |
| `images` | from the profile | Use another container image, for example `images: {pulsarx: /path/to/pulsarx.sif}` |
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
| `engine` | required | `peasoup` |
| `segments` | `[1]` | `2` searches both halves, and `[1, 2, 4]` the full length, both halves and all quarters. `{name: start, start_sample: 0, nsamples: 1000000}` is one exact piece. Samples are counted after cleaning |
| `fold` | | Changes any fold setting for this search only; `fold: false` skips folding |

---

## peasoup

Acceleration or template bank search on GPUs. Set `acc_start` and `acc_end`, or `keplerian_template_bank`.

| Setting | Default | Meaning |
|---|---|---|
| `acc_start`, `acc_end` | none | Accelerations to search, in m/s² |
| `keplerian_template_bank` | none | File with an orbital template bank |
| `min_snr` | 8 | Detection threshold |
| `nharmonics` | 4 | Number of harmonic sums: 4 adds up to 16 harmonics |
| `total_cands_limit` | 1000 | Keep at most this many candidates per job |
| `min_freq`, `max_freq` | 0.1, 1100 | Spin frequencies to search, in Hz |
| `fft_size` | next power of 2 | Length of the FFT. Shorter data are padded |
| `accel_tol`, `acc_pulse_width`, `dm_pulse_width` | peasoup's own | Control the steps in acceleration |
| `ram_limit_gb` | 45 | Memory peasoup may use |
| `birdie_list`, `chan_mask` | none | Frequencies and channels to ignore |
| `extra_args` | none | Other peasoup options |

---

## Folding

These go in the `fold` block of the run, for all searches, or of one search.

| Setting | Default | Meaning |
|---|---|---|
| `min_snr` | 8.5 | Fold candidates at or above this search S/N |
| `select` | none | Replaces `min_snr` with ranges, for example `{period: [0.001, 0.02], snr: [8, 1000]}`. A candidate is folded if any line accepts it. You can use any value in `candidates.xml`, such as `dm`, `acc` or `nh` |
| `max_candidates` | 100 | Fold at most this many per job, strongest first |
| `template` | `auto` | Fold template. `auto` picks the MeerKAT L-band or UHF one |
| `heuristics` | `true` | Write the alpha, beta, gamma and delta scores |
| `pics`, `pics_models` | `false`, none | Also score with PICS, using the models in this directory |
| `nbin_plan` | `-b 32 --nbinplan 0.01 64` | Phase bins: 32, and 64 for periods above 0.01 s |
| `nsubband`, `subint_length` | 64, auto | Subbands, and the length of a subintegration in s. `auto` is 1/64 of the segment |
| `algorithm`, `clfd_q_value`, `rfi_filter`, `extra_args` | `render`, 2, none, none | Passed to PulsarX |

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
