if [[ $# -gt 1 ]]; then
    printf '%s\n' '[ERROR] Expected at most one mode: reindex or rag.' >&2
    exit 2
fi

case "${1:-reindex}" in
    reindex)
        search_mode=reindex
        export RAG_ENABLED=0
        ;;
    rag)
        search_mode=rag
        export RAG_ENABLED=1
        ;;
    -h|--help)
        printf '%s\n' 'Usage: bash start.sh [reindex|rag]' \
            '  reindex (default): update documents and start keyword search.' \
            '  rag: update documents/vectors and start semantic search.' \
            'Index only: bash scripts/reindex.sh [reindex|rag]'
        exit 0
        ;;
    *)
        printf '%s\n' '[ERROR] Unknown mode. Use reindex (default) or rag.' >&2
        exit 2
        ;;
esac
