# Local embedding models

The small model is bundled and tracked by Git for immediate use. Base model
weights are stored with Git LFS; locally generated manifests are ignored by Git.

- Default model: BAAI/bge-small-zh-v1.5 (512 dimensions), bundled in `bge-small-zh-v1.5/`.
- Default manifest: `configs/rag/bge-small-zh-v1.5.json` (relative to the project root).
- Advanced model: BAAI/bge-base-zh-v1.5 (768 dimensions, CLS pooling, L2 normalization).
- ONNX download: https://huggingface.co/Xenova/bge-base-zh-v1.5/tree/71e50dc531959f9e04ebf190ea25b00261a0a186
- Original model: https://huggingface.co/BAAI/bge-base-zh-v1.5
- Adapter: FastEmbed 0.9.1, CPU ONNX Runtime.
- Original model license: MIT; see `FlagEmbedding-MIT-LICENSE`.
- Local assets: `bge-base-zh-v1.5/`, including `onnx/model.onnx` and tokenizer/config files.
- Local manifest: `bge-base-zh-v1.5.manifest.json`, generated after downloading.

See [setup instructions](../../docs/rag-model-setup.md) for download, cache
relocation, manifest generation and index rebuilding. An empty or unset
`RAG_EMBEDDING_MANIFEST` selects the bundled small manifest. To opt into base,
set `RAG_EMBEDDING_MANIFEST=data/models/bge-base-zh-v1.5.manifest.json` in
`.env` after downloading and generating its manifest. Downloads never happen
during retrieval. Stop the old API and run `bash start.sh rag` after switching
to build and publish the selected model's index.
