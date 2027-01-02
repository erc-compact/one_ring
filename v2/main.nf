#!/usr/bin/env nextflow
nextflow.enable.dsl = 2

// One Ring v2:  beams -> (inject) -> clean -> search -> fold -> score
// Each search engine is one module that writes the same candidates.xml. Everything after the
// search reads only that file, so a new engine needs a new module and nothing else.

import groovy.json.JsonOutput
import groovy.json.JsonSlurper

include { plan       } from './modules/plan'
include { inject; recover  } from './modules/inject'
include { clean      } from './modules/clean'
include { peasoup    } from './modules/peasoup'
include { presto; prestozl } from './modules/presto'
include { dedisperse; riptide } from './modules/riptide'
include { pick       } from './modules/pick'
include { fold       } from './modules/fold'
include { candyjar   } from './modules/candyjar'
include { heuristics; pics } from './modules/score'

workflow {
    if (!params.check) file(params.database ? "${params.output_dir}/database_events" : params.output_dir).mkdirs()
    // 1. Check the settings and work out every job before anything runs.
    plan(JsonOutput.toJson(params), file(params.output_dir).toAbsolutePath().toString())
    plan.out.summary.view { "\n${it.text}" }
    todo = plan.out.json.filter { !params.check }.map { new JsonSlurper().parse(it.toFile()) }

    // 2. Add synthetic pulsars where asked: (beam, [input files]) -> (beam, filterbank)
    raw = todo.flatMap { p -> p.beams.collect { [it, it.files.collect { f -> file(f) }] } }
        .branch { beam, files ->
            inject: beam.inject
            ready: true
        }
    inject(raw.inject)
    beams = raw.ready.mix(inject.out.filterbank.map { beam, fil -> [beam, [fil]] })

    // 3. Clean each beam: (beam, [input files]) -> (beam, filterbank)
    branches = beams.branch { beam, files ->
        clean: beam.clean
        ready: true
    }
    clean(branches.clean)
    filterbanks = clean.out.filterbank.mix(branches.ready.map { beam, files -> [beam, files[0]] })

    // 4. Give each search job its filterbank: (job, filterbank)
    jobs = filterbanks
        .map { beam, fil -> [beam.key, beam, fil] }
        .combine(todo.flatMap { p -> p.jobs.collect { [it.beam_key, it] } }, by: 0)
        .map { key, beam, fil, job -> [beam + job, fil] }
        .branch { job, fil ->
            peasoup:  job.engine == 'peasoup'
            prestozl: job.engine == 'presto' && job.search.gpu
            presto:   job.engine == 'presto'
            riptide:  job.engine == 'riptide'
        }
    peasoup(jobs.peasoup)
    presto(jobs.presto)
    prestozl(jobs.prestozl)
    riptide(dedisperse(jobs.riptide))
    candidates = peasoup.out.candidates
        .mix(presto.out.candidates, prestozl.out.candidates, riptide.out.candidates)

    // 5. Leave out repeats, where asked, then fold what each search found: (job, filterbank, candidates.xml)
    found = candidates.filter { job, fil, xml, count -> job.fold }.branch { job, fil, xml, count ->
        repeats: job.fold.remove_duplicates
        ready: true
    }
    pick(found.repeats
        .map { job, fil, xml, count -> [groupKey(job.group, job.group_size), [job, xml]] }
        .groupTuple()
        .map { group, members ->
            def sorted = members.sort { it[0].key }      // the same order in every run, for -resume
            [sorted[0][0], sorted.collect { it[0] }, sorted.collect { it[1] }]
        })
    picked = pick.out.picked
        .flatMap { jobs, xmls, counts ->
            def files = [xmls].flatten().collectEntries { [it.name, it] }
            [jobs, counts.tokenize()].transpose().collect { job, count -> [job.key, files["${job.key}_picked.xml".toString()], count] }
        }
        .join(found.repeats.map { job, fil, xml, count -> [job.key, job, fil] })
        .map { key, xml, count, job, fil -> [job, fil, xml, count] }
    fold(found.ready.mix(picked)
        .filter { job, fil, xml, count -> count.toInteger() > 0 }
        .map { job, fil, xml, count -> [job, fil, xml] })

    // 6. Score the folds.
    heuristics(fold.out.folds.filter { job, archives, pngs, table -> job.fold.heuristics })
    pics(fold.out.folds.filter { job, archives, pngs, table -> job.fold.pics })

    // 7. Pack everything for CandyJar, with the PICS scores where there are any.
    if (params.candyjar) {
        tables = fold.out.folds.filter { job, archives, pngs, table -> !job.fold.pics }.map { job, archives, pngs, table -> [job.key, table] }
            .mix(pics.out.scores.map { job, table -> [job.key, table] })
        packed = fold.out.described.map { job, cands -> [job.key, cands] }
            .join(tables).join(fold.out.folds.map { job, archives, pngs, table -> [job.key, pngs] })
            .toSortedList { a, b -> a[0] <=> b[0] }.filter { it }
            .multiMap { rows ->
                keys: rows.collect { it[0] }
                cands: rows.collect { it[1] }
                tables: rows.collect { it[2] }
                pngs: rows.collectMany { [it[3]].flatten() }
            }
        candyjar(plan.out.json, packed.keys, packed.cands, packed.tables, packed.pngs)
    }

    // 8. List which injected pulsars each search found.
    truth = inject.out.truth.map { beam, json -> [beam.key, json] }
    recover(candidates.map { job, fil, xml, count -> [job.beam_key, job, xml] }.combine(truth, by: 0)
        .map { key, job, xml, json -> [job, xml, json] })
    recover.out.table.collectFile(name: 'injections_found.csv', storeDir: params.output_dir, keepHeader: true, sort: true)
}

// nf-live-tracking names its files by the second, so its last two writes could replace each other.
// Waiting here, before its final write, keeps them apart.
workflow.onComplete {
    if (params.database) sleep(1100)
}
