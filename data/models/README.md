# Bundled default embedding model

`bge-small-zh-v1.5/` contains the default CPU ONNX embedding model, stored
directly in Git. No Git LFS client or separate model download is needed.

- Model: BAAI/bge-small-zh-v1.5 (512 dimensions).
- ONNX source: https://huggingface.co/Qdrant/bge-small-zh-v1.5
- Pinned revision: `46fbe35fd4374a00fee7de77dfddaeb6dd6a2c59`.
- Adapter: FastEmbed 0.9.1.
- License: MIT; see `FlagEmbedding-MIT-LICENSE` (upstream FlagEmbedding).
- Inventory and SHA256: `../../configs/rag/bge-small-zh-v1.5.json`.

The eight runtime assets total 95,332,230 bytes. They retain their original
bytes. The upstream repository's `.gitattributes` is excluded because its LFS
filters are not runtime assets. The project attributes preserve the bundled
bytes on checkout across operating systems. Excluding this metadata file
changes the manifest key; an existing RAG index is rebuilt on the next RAG
startup. Historical manifests and their original model directories stay valid.

The manifest's relative `directory` is resolved from the project root, so the
same checkout works at a different path without running `relocate`. An empty
or unset `RAG_EMBEDDING_MANIFEST` selects this manifest. A nonempty value
selects a custom manifest instead. Keep custom models and generated manifests
outside this tracked model directory; they remain ignored by Git.
