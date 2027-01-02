// Folds the selected candidates of one search with PulsarX.
process fold {
    tag "${job.key}"
    label 'fold'
    container { params.images[job.fold.image] }
    publishDir { job.fold_dir }, mode: 'copy', pattern: '*.{png,cands,csv}'
    publishDir { job.fold_dir }, mode: 'copy', pattern: '*.ar', enabled: params.keep_archives

    input:
    tuple val(job), path(fil), path(xml)

    output:
    // All optional: the selection can leave no candidate to fold.
    tuple val(job), path('*.ar'), path('*.png'), path('search_fold_merged.csv'), emit: folds, optional: true
    tuple val(job), path('*.cands'), emit: described, optional: true
    tuple env(output_dp), env(output_dp_id), env(publish_dir), env(fold_candidate_id), env(search_fold_merged), emit: record, optional: true
    path '*.{cands,csv}', emit: tables

    script:
    def settings = groovy.json.JsonOutput.toJson(job.fold)
    """
    cat > fold_settings.json <<'SETTINGS_END'
    ${settings}
    SETTINGS_END
    fold.py --candidates ${xml} --filterbank ${fil} --settings fold_settings.json --threads ${task.cpus} \\
            --beam_name '${job.beam_name}' --rootname ${job.key} --coherent_dm ${job.coherent_dm}

    output_dp=''; output_dp_id=''; fold_candidate_id=''; search_fold_merged=''
    publish_dir='${job.fold_dir}'
    if ls *.ar > /dev/null 2>&1; then
        archives=\$(ls -v *.ar)
        for archive in \$archives; do
            output_dp_id+=" \$(uuidgen)"
            fold_candidate_id+=" \$(uuidgen)"
        done
        python '${projectDir}/../scripts/merge_fold_candidates_for_kafka.py' -p pulsarx -f \$archives \\
            -x selected_candidates.csv -d \$output_dp_id -u \$fold_candidate_id -c *.cands
        search_fold_merged=search_fold_merged.csv
        output_dp="\$archives \$(ls -v *.png *.csv)"
        for other in \$(ls -v *.png *.csv); do output_dp_id+=" \$(uuidgen)"; done
        output_dp=\$(echo \$output_dp)
        if [ '${params.keep_archives}' != true ]; then       # the archives stay in the work directory
            publish_dir=\$(for file in \$output_dp; do case \$file in *.ar) echo \$PWD;; *) echo '${job.fold_dir}';; esac; done | xargs)
        fi
    fi
    """
}
