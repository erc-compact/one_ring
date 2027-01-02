// Scores for ranking the folds. Both reuse the v1 scripts unchanged.
process heuristics {
    tag "${job.key}"
    label 'score'
    container { params.images.pulsarx }
    publishDir { job.fold_dir }, mode: 'copy', pattern: 'search_postfold_heuristics_merged.csv'

    input:
    tuple val(job), path(archives), path(pngs), path(table)

    output:
    tuple val(job), path('search_postfold_heuristics_merged.csv')
    tuple env(output_dp), env(output_dp_id), env(publish_dir), emit: record

    script:
    """
    mkdir -p shortlist
    python '${projectDir}/../scripts/calculate_alpha_beta_gamma_dmffdot.py' -i ${table} --num_workers ${task.cpus} \\
        --threshold 0.0 --create_shortlist_csv -g -s '${job.fold_dir}' -p shortlist
    output_dp=search_postfold_heuristics_merged.csv
    output_dp_id=\$(uuidgen)
    publish_dir='${job.fold_dir}'
    """
}

process pics {
    tag "${job.key}"
    label 'score'
    container { params.images.pics }
    publishDir { job.fold_dir }, mode: 'copy', pattern: 'search_fold_pics_merged.csv'

    input:
    tuple val(job), path(archives), path(pngs), path(table)

    output:
    tuple val(job), path('search_fold_pics_merged.csv'), emit: scores
    tuple env(output_dp), env(output_dp_id), env(publish_dir), emit: record

    script:
    """
    export HOME=\$PWD      # theano writes to the home directory, which may be read-only
    mkdir -p shortlist
    python '${projectDir}/../scripts/pics_classifier_multiple_models.py' -i \$PWD -m '${job.fold.pics_models}' \\
        -f ${table} -g --create_shortlist_csv -s '${job.fold_dir}' -p shortlist
    output_dp=search_fold_pics_merged.csv
    output_dp_id=\$(uuidgen)
    publish_dir='${job.fold_dir}'
    """
}
