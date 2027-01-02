#!/usr/bin/env nextflow
nextflow.enable.dsl = 2

// One Ring v2:  beams -> clean -> search -> fold -> score
// Each search engine is one module that writes the same candidates.xml. Everything after the
// search reads only that file, so a new engine needs a new module and nothing else.

import groovy.json.JsonOutput
import groovy.json.JsonSlurper

include { plan       } from './modules/plan'
include { clean      } from './modules/clean'
include { peasoup    } from './modules/peasoup'
include { fold       } from './modules/fold'
include { heuristics; pics } from './modules/score'

workflow {
    if (params.database && !params.check) file("${params.output_dir}/database_events").mkdirs()      // Nextflow writes there at once
    // 1. Check the settings and work out every job before anything runs.
    plan(JsonOutput.toJson(params), file(params.output_dir).toAbsolutePath().toString())
    plan.out.summary.view { "\n${it.text}" }
    todo = plan.out.json.filter { !params.check }.map { new JsonSlurper().parse(it.toFile()) }

    // 2. Clean each beam: (beam, [input files]) -> (beam, filterbank)
    beams = todo.flatMap { p -> p.beams.collect { [it, it.files.collect { f -> file(f) }] } }
    branches = beams.branch { beam, files ->
        clean: beam.clean
        ready: true
    }
    clean(branches.clean)
    filterbanks = clean.out.filterbank.mix(branches.ready.map { beam, files -> [beam, files[0]] })

    // 3. Give each search job its filterbank: (job, filterbank)
    jobs = filterbanks
        .map { beam, fil -> [beam.key, beam, fil] }
        .combine(todo.flatMap { p -> p.jobs.collect { [it.beam_key, it] } }, by: 0)
        .map { key, beam, fil, job -> [beam + job, fil] }
        .branch { job, fil ->
            peasoup: job.engine == 'peasoup'
        }
    peasoup(jobs.peasoup)
    candidates = peasoup.out.candidates

    // 4. Fold what each search found: (job, filterbank, candidates.xml)
    found = candidates.filter { job, fil, xml, count -> job.fold && count.toInteger() > 0 }
    fold(found.map { job, fil, xml, count -> [job, fil, xml] })

    // 5. Score the folds.
    heuristics(fold.out.folds.filter { job, archives, pngs, table -> job.fold.heuristics })
    pics(fold.out.folds.filter { job, archives, pngs, table -> job.fold.pics })
}

// nf-live-tracking names its files by the second, so its last two writes could replace each other.
// Waiting here, before its final write, keeps them apart.
workflow.onComplete {
    if (params.database) sleep(1100)
}
