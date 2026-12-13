import json
import tempfile
import unittest
from pathlib import Path

from pipeline.common import read_segments
from pipeline.config import load_config
from pipeline.context import validate_language_code
from pipeline.paths import translated_text_key, translated_transcript
from pipeline.runner import _cache_is_valid, _fingerprint
from pipeline.s6_audio_mix import _format_srt_time, plan_segment_timing
from pipeline.s5_voice_clone import _reference_window
from run_dub import default_input_path


class TranscriptTests(unittest.TestCase):
    def test_reads_segments_and_recomputes_duration(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "transcript.json"
            path.write_text(
                json.dumps([{"start": 1.0, "end": 2.5, "duration": 99, "text": "Hi"}]),
                encoding="utf-8",
            )

            segments = read_segments(path)

        self.assertEqual(segments[0]["duration"], 1.5)
        self.assertEqual(segments[0]["id"], 1)

    def test_rejects_non_positive_segment_duration(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "transcript.json"
            path.write_text(
                json.dumps([{"start": 2, "end": 1, "text": "Invalid"}]),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "invalid time range"):
                read_segments(path)


class AudioTimingTests(unittest.TestCase):
    def test_respects_tempo_bounds_and_next_segment_start(self) -> None:
        segments = [
            {"id": 1, "start": 0.0, "end": 1.8, "duration": 1.8},
            {"id": 2, "start": 2.0, "end": 3.0, "duration": 1.0},
        ]

        plan = plan_segment_timing(segments, [2.07, 0.9], 4.0, 0.85, 1.15)

        self.assertAlmostEqual(plan[0]["slot"], 1.8)
        self.assertAlmostEqual(plan[0]["speed"], 1.15)
        self.assertAlmostEqual(plan[0]["adjusted_duration"], 1.8)
        self.assertAlmostEqual(plan[1]["speed"], 0.9)
        self.assertLessEqual(plan[0]["start"] + plan[0]["slot"], plan[1]["start"])

    def test_fails_when_clamped_tempo_cannot_fit_without_truncation(self) -> None:
        segments = [
            {"id": 1, "start": 0.0, "end": 1.0, "duration": 1.0},
            {"id": 2, "start": 1.0, "end": 2.0, "duration": 1.0},
        ]

        with self.assertRaisesRegex(ValueError, "Shorten its translation"):
            plan_segment_timing(segments, [2.0, 1.0], 2.0, 0.85, 1.15)

    def test_formats_srt_timestamp_with_milliseconds(self) -> None:
        self.assertEqual(_format_srt_time(61.234), "00:01:01,234")

    def test_voice_reference_text_matches_source_audio(self) -> None:
        start, end, text = _reference_window(
            [{"start": 1.0, "end": 6.0, "text": "Original English speech"}],
            8.0,
            5.0,
            10.0,
        )

        self.assertEqual((start, end), (0.0, 8.0))
        self.assertEqual(text, "Original English speech")


class ConfigAndCacheTests(unittest.TestCase):
    def test_resolves_config_paths_relative_to_config_file(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config_path = root / "config.yaml"
            config_path.write_text("workspace: work\nmodels: weights\n", encoding="utf-8")

            config = load_config(config_path)

        self.assertEqual(config["workspace_dir"], (root / "work").resolve())
        self.assertEqual(config["models_dir"], (root / "weights").resolve())

    def test_target_language_is_safe_for_output_paths(self) -> None:
        self.assertEqual(validate_language_code("zh-Hans"), "zh-Hans")
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(ValueError, "language code"):
                validate_language_code("../outside")
            self.assertEqual(
                translated_transcript(Path(temporary), "hi"),
                Path(temporary) / "04_translation" / "transcript_hi.json",
            )
        self.assertEqual(translated_text_key("bn"), "text_bn")

    def test_default_input_is_inside_workspace_input_directory(self) -> None:
        workspace = Path("/tmp/dubbing-workspace")
        self.assertEqual(
            default_input_path(workspace),
            workspace / "input" / "source.mp4",
        )

    def test_cache_checks_inputs_outputs_and_parameters(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.txt"
            output = root / "output.txt"
            manifest = root / "stage.json"
            source.write_text("source", encoding="utf-8")
            output.write_text("output", encoding="utf-8")
            from pipeline.common import sha256_file

            inputs = [{"path": str(source.resolve()), "sha256": sha256_file(source)}]
            parameters = _fingerprint({"model": "local"})
            manifest.write_text(
                json.dumps(
                    {
                        "inputs": inputs,
                        "parameters": parameters,
                        "outputs": [
                            {
                                "path": str(output.resolve()),
                                "sha256": sha256_file(output),
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )

            self.assertTrue(
                _cache_is_valid(manifest, inputs, parameters, [output])
            )
            source.write_text("changed source", encoding="utf-8")
            changed_inputs = [
                {"path": str(source.resolve()), "sha256": sha256_file(source)}
            ]
            self.assertFalse(
                _cache_is_valid(manifest, changed_inputs, parameters, [output])
            )
            self.assertFalse(
                _cache_is_valid(manifest, inputs, _fingerprint({"model": "changed"}), [output])
            )
            output.write_text("changed", encoding="utf-8")
            self.assertFalse(
                _cache_is_valid(manifest, inputs, parameters, [output])
            )


if __name__ == "__main__":
    unittest.main()
