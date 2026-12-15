"""Convert one trusted, locally generated LangChain FAISS cache to NPZ."""

import argparse
import os
import pickle
from pathlib import Path
from tempfile import NamedTemporaryFile


class MigrationError(Exception):
    pass


class LegacyCacheUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        from langchain_community.docstore.in_memory import InMemoryDocstore
        from langchain_core.documents import Document

        allowed = {
            ("langchain_community.docstore.in_memory", "InMemoryDocstore"): InMemoryDocstore,
            ("langchain_core.documents.base", "Document"): Document,
        }
        try:
            return allowed[module, name]
        except KeyError:
            raise pickle.UnpicklingError("Unexpected class in legacy cache") from None


def _read_legacy_documents(pickle_path, count):
    from langchain_community.docstore.in_memory import InMemoryDocstore
    from langchain_core.documents import Document

    with pickle_path.open("rb") as source:
        docstore, mapping = LegacyCacheUnpickler(source).load()
        if source.read(1):
            raise MigrationError("Unexpected trailing bytes in the legacy pickle.")
    if (type(docstore) is not InMemoryDocstore or type(mapping) is not dict
            or any(type(row) is not int for row in mapping)
            or mapping.keys() != set(range(count))):
        raise MigrationError("Legacy document mapping differs from the FAISS index rows.")

    ids = [mapping[row] for row in range(count)]
    if (any(type(doc_id) is not str for doc_id in ids)
            or len(set(ids)) != count or docstore._dict.keys() != set(ids)):
        raise MigrationError("Legacy document IDs and docstore entries do not match.")
    docs = [docstore.search(doc_id) for doc_id in ids]
    if any(type(doc) is not Document for doc in docs):
        raise MigrationError("Legacy docstore contains an unsupported document type.")
    return docs, ids


def _verify_model(embeddings, docs, vectors):
    import numpy as np

    # The legacy format carries no model name. Compare evenly spaced documents
    # and allow small floating-point differences between devices and batches.
    sample = np.linspace(0, len(docs) - 1, num=min(5, len(docs)), dtype=int)
    encoded = np.asarray(embeddings.embed_documents([docs[row].page_content for row in sample]))
    if encoded.shape != vectors[sample].shape or not np.isfinite(encoded).all():
        raise MigrationError("Configured embedding model has incompatible vector dimensions or values.")
    if np.any(np.linalg.norm(encoded - vectors[sample], axis=1) > 0.002):
        raise MigrationError("Configured model did not reproduce the sampled legacy embeddings.")
    return len(sample)


def _migrate(engine, cache_dir, source_model):
    import faiss
    import numpy as np

    destination = cache_dir / engine.CACHE_FILENAME
    if os.path.lexists(destination):
        raise MigrationError("The NPZ cache already exists. Migration never overwrites it.")
    if engine.EMBEDDING_BACKEND != "local" or source_model != engine.LOCAL_EMBEDDING_MODEL:
        raise MigrationError("The declared source model must match the configured local model.")

    # Python handles Unicode paths on Windows where faiss.read_index may fail.
    index_bytes = (cache_dir / "index.faiss").read_bytes()
    index = faiss.deserialize_index(np.frombuffer(index_bytes, dtype=np.uint8))
    if type(index) is not faiss.IndexFlatL2 or index.metric_type != faiss.METRIC_L2 or not index.ntotal:
        raise MigrationError("Expected a nonempty flat L2 index from the legacy application.")
    vectors = index.reconstruct_n(0, index.ntotal)
    if vectors.dtype != np.float32 or not np.isfinite(vectors).all():
        raise MigrationError("Legacy index contains invalid vectors.")
    docs, ids = _read_legacy_documents(cache_dir / "index.pkl", index.ntotal)
    sampled = _verify_model(engine._get_embeddings(), docs, vectors)

    with NamedTemporaryFile(dir=cache_dir, suffix=".npz", delete=False) as temp:
        staged = Path(temp.name)
    try:
        engine._write_vector_cache(staged, docs, vectors, docstore_ids=ids)
        restored = engine._load_vector_cache(staged)
        restored_vectors = restored.index.reconstruct_n(0, restored.index.ntotal)
        if restored_vectors.shape != vectors.shape or restored_vectors.tobytes() != vectors.tobytes():
            raise MigrationError("NPZ verification failed to preserve every vector exactly.")
        if restored.index_to_docstore_id != dict(enumerate(ids)) or any(
            restored.docstore.search(doc_id) != doc
            for doc_id, doc in zip(ids, docs)
        ):
            raise MigrationError("NPZ verification failed to preserve every document and ID.")
        # Publish the verified file atomically and fail if another writer won.
        os.link(staged, destination)
    finally:
        staged.unlink(missing_ok=True)
    return index.ntotal, index.d, sampled


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Pickle can execute code when loaded. Approve only files you generated and trust.",
    )
    parser.add_argument("--source-model", required=True, help="Local model used to build the legacy cache.")
    parser.add_argument("--approve-legacy-pickle", action="store_true",
                        help="Explicitly approve deserializing this trusted local pickle.")
    args = parser.parse_args(argv)
    if not args.approve_legacy_pickle:
        parser.error("Explicit approval is required before reading index.pkl. See --help.")

    # Set offline mode before importing the model stack. Migration never calls db.
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    try:
        import perfume_engine as engine

        count, dimensions, sampled = _migrate(engine, engine.CACHE_DIR, args.source_model)
    except MigrationError as error:
        parser.exit(1, f"Migration failed. {error}\n")
    except Exception as error:
        # Validation and model exceptions may include private inputs.
        parser.exit(1, f"Migration failed ({type(error).__name__}). Check local files and dependencies.\n")
    print(f"Verified {count} documents and {dimensions}-dimensional vectors in catalog-v1.npz. "
          f"The offline model reproduced {sampled} sampled embeddings.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
