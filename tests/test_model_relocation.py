from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from app.rag.assets import inventory
from app.rag.models import ModelSpec, load_spec


class ModelRelocationTests(unittest.TestCase):
    def test_manifest_records_prefixes_and_rejects_invalid_token_policy(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            model = root / "model"
            model.mkdir()
            (model / "tokenizer_config.json").write_text('{"model_max_length":512}', encoding="utf-8")
            (model / "weights.onnx").write_bytes(b"fixture-weights")
            output = root / "manifest.json"
            command = [sys.executable, "-m", "app.rag", "manifest", "--directory", str(model),
                       "--name", "fixture", "--revision", "test", "--library-version", "test",
                       "--dimension", "768", "--chunk-signature", "test-chunks",
                       "--query-prefix", "query: ", "--passage-prefix", "passage: ", "--output"]

            result = subprocess.run([*command, str(output)], capture_output=True, text=True, timeout=30)

            self.assertEqual(result.returncode, 0, result.stderr)
            spec = load_spec(output)
            self.assertEqual((spec.dimension, spec.query_prefix, spec.passage_prefix),
                             (768, "query: ", "passage: "))
            self.assertEqual(spec.files, inventory(model))
            saved = output.read_bytes()
            duplicate = subprocess.run([*command, str(output)], capture_output=True, text=True, timeout=30)
            self.assertNotEqual(duplicate.returncode, 0)
            self.assertEqual(output.read_bytes(), saved)
            (model / "tokenizer_config.json").write_text('{"model_max_length":128}', encoding="utf-8")
            invalid = root / "invalid.json"
            rejected = subprocess.run([*command, str(invalid)], capture_output=True, text=True, timeout=30)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("model_token_policy_mismatch", rejected.stderr)
            self.assertFalse(invalid.exists())

    def test_relocation_keeps_identity_checks_assets_and_protects_existing_output(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            original = root / "original"
            original.mkdir()
            (original / "tokenizer_config.json").write_text('{"model_max_length":512}', encoding="utf-8")
            (original / "weights.onnx").write_bytes(b"fixture-weights")
            spec = ModelSpec(name="fixture", revision="fixture", library_version="fixture",
                             directory=str(original), files=inventory(original), dimension=2,
                             chunk_signature="fixture")
            manifest = root / "source.json"
            manifest.write_text(spec.model_dump_json(), encoding="utf-8")
            relocated = root / "moved model"
            shutil.copytree(original, relocated)
            output = root / "embedding.json"
            command = [sys.executable, "-m", "app.rag", "relocate", "--manifest", str(manifest),
                       "--directory", str(relocated), "--output", str(output)]

            result = subprocess.run(command, capture_output=True, text=True, timeout=30)

            self.assertEqual(result.returncode, 0, result.stderr)
            rebound = load_spec(output)
            self.assertEqual(rebound.key, spec.key)
            self.assertEqual(rebound.directory, str(relocated.resolve()))
            saved = output.read_bytes()
            duplicate = subprocess.run(command, capture_output=True, text=True, timeout=30)
            self.assertNotEqual(duplicate.returncode, 0)
            self.assertEqual(output.read_bytes(), saved)
            unsafe = subprocess.run(command[:-1] + [str(relocated / "manifest.json")],
                                    capture_output=True, text=True, timeout=30)
            self.assertIn("manifest_must_be_outside_model_directory", unsafe.stderr)
            for mutation in ("modified", "missing"):
                with self.subTest(mutation=mutation):
                    weights = relocated / "weights.onnx"
                    if mutation == "modified":
                        weights.write_bytes(b"corrupted-weights")
                    else:
                        weights.unlink()
                    rejected_output = root / f"{mutation}.json"
                    rejected = subprocess.run(command[:-1] + [str(rejected_output)],
                                              capture_output=True, text=True, timeout=30)
                    self.assertNotEqual(rejected.returncode, 0)
                    self.assertIn("model_files_mismatch", rejected.stderr)
                    self.assertFalse(rejected_output.exists())
