import os
import pickle
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock, patch

import dotenv
import psycopg2
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

with patch.object(dotenv, "load_dotenv", return_value=False):
    import db
    import perfume_engine as engine


class SyntheticEmbeddings(Embeddings):
    def embed_documents(self, texts):
        return [self.embed_query(text) for text in texts]

    def embed_query(self, text):
        return [1.0, 0.0] if "vanilla" in text.lower() else [0.0, 1.0]


def perfume(pid, notes, price=4_000_000, volume=50):
    return Document(
        page_content=notes,
        metadata={"id": pid, "name": f"Synthetic perfume {pid}", "price": price,
                  "volume": volume, "notes": notes},
    )


class OfflineTest(unittest.TestCase):
    def setUp(self):
        for target in ("socket.socket.connect", "socket.socket.connect_ex",
                       "socket.getaddrinfo", "psycopg2.connect"):
            blocker = patch(target, side_effect=AssertionError("External access is blocked in tests"))
            blocked = blocker.start()
            self.addCleanup(blocker.stop)
            self.addCleanup(blocked.assert_not_called)
        note_catalog = patch.object(engine, "_note_catalog_cache", [])
        note_catalog.start()
        self.addCleanup(note_catalog.stop)


class RecommendationTests(OfflineTest):
    def test_budget_and_expansion(self):
        text = "وانیل برای پاییز تا ۸٫۵ میلیون تومان"
        self.assertEqual(engine.parse_budget_millions(text), 8_500_000)
        self.assertEqual(engine.strip_budget_phrases(text), "وانیل برای پاییز")
        self.assertIn("vanilla", engine.expand_scent_query(text).lower())
        self.assertEqual(engine.parse_budget_millions("بودجه ٨٬٥٠٠٬٠٠٠ تومان"), 8_500_000)
        self.assertIsNone(engine.parse_budget_millions("بطری ۵۰ میلی لیتر"))

    def test_catalog_prefers_largest_retail_volume_then_lowest_price(self):
        def sku(price, volume):
            return (1, "Sample", "", "", price, volume, "sample")

        rows = [sku(0, 200), sku(10, 10), sku(90, 50), sku(80, 50), sku(120, 100),
                sku(110, 100)]
        self.assertEqual(engine._dedupe_best_sku(rows), [sku(110, 100)])

    def test_budget_recommendations_rank_notes_and_fill_missing_slots(self):
        hits = [(perfume(1, "citrus"), 0.01), (perfume(2, "base:vanilla"), 0.8),
                (perfume(3, "base:vanilla", price=10_000_000), 0.0),
                (perfume(4, "base:vanilla", volume=10), 0.0)]
        store = Mock()
        store.similarity_search_with_score.return_value = hits
        fallback = [(2, "Already ranked", 4_000_000, 50, "duplicate"),
                    (5, "Budget match", 3_000_000, 50, "budget-match")]
        with patch.object(engine, "get_vector_store", return_value=store), \
                patch.object(db, "get_perfumes", return_value=fallback) as get_perfumes:
            budget, results = engine.recommend_items("وانیل تا ۵ میلیون", budget=9_000_000, limit=3)
        self.assertEqual(budget, 5_000_000)
        self.assertEqual([item["id"] for item in results], [2, 1, 5])
        get_perfumes.assert_called_once_with(5_000_000, limit=9, min_ratio=0.0)

    def test_scent_lookup_prefers_requested_notes(self):
        store = Mock()
        store.similarity_search_with_score.return_value = [
            (perfume(1, "citrus"), 0.0), (perfume(2, "base:vanilla"), 0.8),
        ]
        with patch.object(engine, "get_vector_store", return_value=store):
            results = engine.find_by_scent_description("وانیل", limit=1)
        self.assertEqual(results[0]["id"], 2)

    def test_reference_lookup_uses_overlap_and_excludes_reference(self):
        seed = perfume(1, "base:vanilla | top:rose")
        shared = perfume(2, "base:vanilla")
        unrelated = perfume(3, "base:citrus")
        store = Mock()
        store.similarity_search_with_score.return_value = [(seed, 0.0), (shared, 0.3), (unrelated, 0.2)]
        with patch.object(engine, "get_vector_store", return_value=store), \
                patch.object(engine, "_doc_by_id_cache", {1: seed}), \
                patch.object(db, "fetch_scent_profiles", return_value={}):
            reference, results = engine.find_similar_items(1, limit=2)
        self.assertEqual(reference["id"], 1)
        self.assertEqual([item["id"] for item in results], [2, 3])
        self.assertEqual(results[0]["note_hits"], ["vanilla"])


class CacheTests(OfflineTest):
    def test_build_index_from_catalog_rows_and_profiles(self):
        rows = [(1, "Synthetic perfume", "Short text", "Description", 100, 50, "synthetic")]
        profiles = {1: {"notes_blob": "base:vanilla", "accords_blob": "sweet"}}
        with patch.object(db, "fetch_perfume_docs", return_value=rows), \
                patch.object(db, "fetch_scent_profiles", return_value=profiles), \
                patch.object(engine, "_get_embeddings", return_value=SyntheticEmbeddings()), \
                patch.object(engine, "USE_LOCAL_CACHE", False):
            store = engine._build_vector_store()
        doc = store.similarity_search("vanilla", k=1)[0]
        self.assertIn("base:vanilla", doc.page_content)
        self.assertEqual(doc.metadata["accords"], "sweet")
        self.assertEqual(doc.metadata["price"], 100)

    def test_vector_cache_round_trip(self):
        from langchain_community.vectorstores import FAISS

        docs = [perfume(1, "citrus"), perfume(2, "base:vanilla")]
        embeddings = SyntheticEmbeddings()
        store = FAISS.from_documents(docs, embeddings)
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(engine, "CACHE_DIR", Path(tmp)), \
                patch.object(engine, "_get_embeddings", return_value=embeddings):
            engine._save_vector_cache(store, docs)
            path = Path(tmp) / engine.CACHE_FILENAME
            restored = engine._load_vector_cache(path)
            self.assertEqual(restored.similarity_search("vanilla", k=1)[0].metadata, docs[1].metadata)
            with patch.object(engine, "LOCAL_EMBEDDING_MODEL", "another-model"):
                with self.assertRaises(ValueError):
                    engine._load_vector_cache(path)

    def test_corrupt_cache_rebuilds_without_opening_legacy_pickle(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(engine, "CACHE_DIR", Path(tmp)), \
                patch.object(engine, "_vector_store", None), \
                patch.object(engine, "USE_LOCAL_CACHE", True), \
                patch.object(engine, "REBUILD_VECTORS", False), \
                patch.object(engine, "_build_vector_store") as build:
            (Path(tmp) / engine.CACHE_FILENAME).write_text("invalid cache", encoding="utf-8")
            legacy = Path(tmp) / "index.pkl"
            legacy.write_text("legacy file", encoding="utf-8")
            self.assertIs(engine.get_vector_store(), build.return_value)
            self.assertIs(engine.get_vector_store(), build.return_value)
            self.assertTrue(legacy.is_file())
            build.assert_called_once_with()


class LegacyCacheMigrationTests(OfflineTest):
    def test_requires_approval_before_migration(self):
        import migrate_faiss_cache as migration

        with patch.object(migration, "_migrate") as migrate, \
                patch("sys.stderr"), self.assertRaises(SystemExit) as result:
            migration.main(["--source-model", engine.LOCAL_EMBEDDING_MODEL])
        self.assertEqual(result.exception.code, 2)
        migrate.assert_not_called()

    def test_rejects_an_unexpected_pickle_global(self):
        from io import BytesIO

        from migrate_faiss_cache import LegacyCacheUnpickler

        with self.assertRaises(pickle.UnpicklingError):
            LegacyCacheUnpickler(BytesIO(pickle.dumps(complex(1, 2)))).load()

    def test_preserves_legacy_docs_vectors_and_ids(self):
        import faiss
        import numpy as np
        from langchain_community.docstore.in_memory import InMemoryDocstore
        from langchain_community.vectorstores import FAISS

        import migrate_faiss_cache as migration

        embeddings = SyntheticEmbeddings()
        docs = [Document(id="original", page_content="vanilla", metadata={"nested": ["رایحه", 1]}),
                Document(page_content="citrus", metadata={"price": 123.5})]
        ids = ["second", "first"]
        store = FAISS.from_documents(docs, embeddings, ids=ids)
        store.docstore = InMemoryDocstore(dict(zip(ids, docs)))
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(engine, "EMBEDDING_BACKEND", "local"), \
                patch.object(engine, "_get_embeddings", return_value=embeddings):
            folder = Path(tmp)
            faiss_file = folder / "index.faiss"
            pickle_file = folder / "index.pkl"
            faiss_file.write_bytes(faiss.serialize_index(store.index).tobytes())
            pickle_file.write_bytes(pickle.dumps((store.docstore, store.index_to_docstore_id)))
            original = (faiss_file.read_bytes(), pickle_file.read_bytes())

            with patch.object(embeddings, "embed_documents", return_value=[[0.0, 0.0]] * 2):
                with self.assertRaisesRegex(migration.MigrationError, "sampled legacy embeddings"):
                    migration._migrate(engine, folder, engine.LOCAL_EMBEDDING_MODEL)
            self.assertFalse((folder / engine.CACHE_FILENAME).exists())
            self.assertEqual(migration._migrate(engine, folder, engine.LOCAL_EMBEDDING_MODEL), (2, 2, 2))
            restored = engine._load_vector_cache(folder / engine.CACHE_FILENAME)
            self.assertEqual(restored.index_to_docstore_id, {0: "second", 1: "first"})
            self.assertEqual([restored.docstore.search(doc_id) for doc_id in ids], docs)
            np.testing.assert_array_equal(restored.index.reconstruct_n(), store.index.reconstruct_n())
            self.assertEqual((faiss_file.read_bytes(), pickle_file.read_bytes()), original)
            with patch.object(migration, "_read_legacy_documents") as read:
                with self.assertRaisesRegex(migration.MigrationError, "already exists"):
                    migration._migrate(engine, folder, engine.LOCAL_EMBEDDING_MODEL)
                read.assert_not_called()


class DatabaseTests(OfflineTest):
    def test_table_is_composed_as_schema_and_table_identifiers(self):
        with patch.dict(os.environ, {"DB_TABLE": "demo.perfume"}):
            self.assertEqual(db._perfume_table().strings, ("demo", "perfume"))

    def test_retry_does_not_duplicate_notes_from_partial_query(self):
        first = Mock()
        first.execute.side_effect = [None, psycopg2.OperationalError("synthetic disconnect")]
        first.fetchall.return_value = [(1, "Vanilla", "base")]
        second = Mock()
        second.fetchall.side_effect = [[(1, "Vanilla", "base")], [(1, "Sweet", 20)]]
        cursors = iter((first, second))

        @contextmanager
        def open_cursor():
            yield next(cursors)

        with patch.object(db, "db_cursor", side_effect=open_cursor):
            result = db.fetch_scent_profiles([1])
        self.assertEqual(result[1]["notes"], ["base:Vanilla"])
        self.assertEqual(result[1]["accords"], ["Sweet"])


class StreamlitTests(OfflineTest):
    def test_guided_chat_preserves_high_budget_preset(self):
        self._check_chat_budget("بیشتر از ۴۰ میلیون", 80_000_000)

    def test_guided_chat_preserves_free_text_decimal_budget(self):
        self._check_chat_budget("۲٫۵", 2_500_000, free_text=True)

    def _check_chat_budget(self, budget_choice, expected, free_text=False):
        from streamlit.testing.v1 import AppTest

        app_path = Path(__file__).resolve().parents[1] / "app.py"
        with patch.object(dotenv, "load_dotenv", return_value=False), \
                patch.object(engine, "get_vector_store", return_value=Mock()), \
                patch.object(engine, "recommend_items", return_value=(expected, [])) as recommend:
            app = AppTest.from_file(str(app_path)).run()
            app.button(key="toggle_win_chat_open").click().run()
            for step in range(4):
                app.button(key=f"chat_opt_{step}_0").click().run()
            if free_text:
                app.text_input(key="chat_free_4").set_value(budget_choice)
                app.button(key="chat_free_send_4").click().run()
            else:
                next(button for button in app.button if button.label == budget_choice).click().run()
            self.assertEqual(len(app.exception), 0)
            self.assertEqual(app.session_state["chat_step"], 5)
            # Start from the completed answers so AppTest drops the prior text widget.
            next_screen = AppTest.from_file(str(app_path))
            next_screen.session_state["chat_answers"] = dict(app.session_state["chat_answers"])
            next_screen.session_state["chat_step"] = app.session_state["chat_step"]
            next_screen.session_state["win_chat_open"] = True
            app = next_screen.run()
            app.button(key="go_chat_recommend").click().run()
        self.assertEqual(len(app.exception), 0)
        query = recommend.call_args.args[0]
        self.assertIsNone(engine.parse_budget_millions(query))
        self.assertEqual(recommend.call_args.kwargs["budget"], expected)


if __name__ == "__main__":
    unittest.main()
