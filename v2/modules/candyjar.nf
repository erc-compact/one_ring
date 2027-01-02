// Packs all folds of the run, with their plots and scores, for viewing with CandyJar.
process candyjar {
    label 'small'
    cache 'deep'       // plan.json is written again by every run, so compare what is in it
    container { params.images.pulsarx }
    publishDir "${params.output_dir}", mode: 'copy', pattern: '*.tar.gz'

    input:
    path plan
    val keys
    path cands, stageAs: 'cands/?/*'
    path tables, stageAs: 'tables/?/*'
    path pngs, stageAs: 'plots/*'

    output:
    path '*.tar.gz'

    script:
    """
    cat > keys.txt <<'KEYS_END'
    ${keys.join('\n    ')}
    KEYS_END
    candyjar.py --plan ${plan} --keys keys.txt --metafile '${file(params.candyjar)}' --name candyjar
    """
}
