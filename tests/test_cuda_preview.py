"""Preview is per request. Synthetic PCM exercises both paths without a GPU or SDK."""
import os
import threading
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, Mock, patch

import numpy as np

from studio import audio, cuda_preview, engine, renders, server, service, torch_engine
from studio.settings import RATE, StudioError


class PreviewChecks(TestCase):
    def setUp(self):
        self.app = service.Studio.__new__(service.Studio)
        self.app.profile = "cuda-06"
        self.app.preset_source = "missing"
        self.app.library = Mock()
        self.app.library.listing.return_value = []
        self.app.library.get.return_value = SimpleNamespace(temporary=False, name="test")
        self.app.archive = Mock()
        self.app.archive.read.side_effect = StudioError("missing")
        self.app.recognition = SimpleNamespace(folder=None)
        with patch.object(threading.Thread, "start"):
            self.worker = self.app.renders = renders.Renders(
                True, self.app.library, self.app.archive, self.app.recognition, "cuda")
        self.body = dict(voice="saved", text="短句。", temporary=True, stream_preview=True)
        self.original = b"\x00\x10" * (RATE // 4)
        self.partial = b"\x00\x08" * (RATE // 5)
        self.worker.engine = Mock()
        self.worker.engine.preview.available = True
        self.worker.engine.stream.side_effect = lambda *_, language: (data for data in [self.original])

        def preview(text, voice, seed, cancel, emit, *, language):
            emit(self.partial)
            return self.original, True

        self.worker.engine.preview.stream.side_effect = preview

    def submit(self, **options):
        job = self.worker.submit({**self.body, **options})
        self.assertIs(self.worker.pending.get_nowait(), job)
        self.worker.pending.task_done()
        return job

    @patch.object(torch_engine, "WINDOWS", True)
    @patch.object(service, "WINDOWS", True)
    def test_default_capability_and_environment_switches(self):
        self.worker.engine = None
        keys = ("VOICE_CUDA_GRAPH", "VOICE_MAIN_GRAPH", "VOICE_CUDA_PREVIEW")
        with patch.dict(os.environ):
            for key in keys:
                os.environ.pop(key, None)
            self.assertTrue(self.app.status()["cuda_preview"])
            self.assertEqual(self.app.status()["delivery"], "segment")
            for key in keys:
                with patch.dict(os.environ, {key: "0"}):
                    self.assertFalse(self.app.status()["cuda_preview"])
            for profile in ("cpu-06", "cuda-17", "mlx"):
                self.app.profile = profile
                self.assertFalse(self.app.status()["cuda_preview"])

    @patch("studio.renders.shutil.which", return_value="ffmpeg")
    def test_only_saved_normal_speed_temporary_cuda_can_opt_in(self, _):
        self.assertIsNotNone(self.submit().preview_audio)
        del self.body["stream_preview"]
        self.assertIsNone(self.submit().preview_audio)
        self.body["stream_preview"] = True
        batch = dict(key="a" * 32, index=0, length=1, gap_ms=0, source="test")
        for values in (dict(temporary=False), dict(speed=1.1), dict(voice="draft-test"),
                       dict(batch=batch), dict(stream_preview="true"), dict(stream_preview=1)):
            with self.subTest(values=values):
                self.assertIsNone(self.submit(**values).preview_audio)
        for device in ("cpu", "mlx"):
            self.worker.device = device
            self.assertIsNone(self.submit().preview_audio)

    def test_stream_pcm_never_replaces_download_or_transcription(self):
        job = self.submit(text="开头。\n结尾。")
        self.worker.recognition = Mock(folder=True)
        self.worker.recognition.hear.return_value = job.text
        self.worker._render(job)
        gap = bytes(RATE * 2 * 180 // 1000)
        expected = self.original + gap + self.original
        self.assertEqual(job.playback, self.partial + gap + self.partial)
        self.assertEqual(self.app.sound(job.id), audio.wav(expected))
        self.worker.recognition.hear.assert_called_once_with(expected)
        self.assertEqual(job.result["delivery"], "stream")
        self.assertAlmostEqual(job.result["duration"], len(expected) / 2 / RATE)
        self.app.archive.save.assert_not_called()
        self.worker.remove_voice(job.voice)
        self.assertTrue(job.cancel.is_set())
        self.assertFalse(job.playback or job.audio)
        with self.assertRaises(StudioError):
            self.app.sound(job.id)

    @patch("studio.renders.shutil.disk_usage", return_value=SimpleNamespace(free=100_000_000))
    def test_export_always_uses_complete_waveform(self, _):
        job = self.submit(temporary=False)
        self.worker._render(job)
        self.assertEqual(job.result["delivery"], "segment")
        self.assertEqual(job.audio, self.original)
        self.app.archive.save.assert_called_once_with(job.result, self.original)
        self.worker.engine.preview.stream.assert_not_called()

    def test_unavailable_preview_falls_back_to_complete_audio(self):
        self.worker.engine.preview.available = False
        job = self.submit()
        self.worker._render(job)
        self.assertEqual(job.result["delivery"], "segment")
        self.assertEqual(job.playback, self.original)
        self.assertEqual(self.app.sound(job.id), audio.wav(self.original))

    def test_cancelled_job_cannot_publish_a_chunk(self):
        job = self.submit()

        def interrupt(text, voice, seed, cancel, emit, *, language):
            cancel.set()
            emit(self.partial)

        self.worker.engine.preview.stream.side_effect = interrupt
        with self.assertRaises(InterruptedError):
            self.worker._render(job)
        self.assertFalse(job.playback or job.audio)
        self.app.archive.save.assert_not_called()

    def test_graph_failure_removes_capability(self):
        engine = self.worker.engine
        engine.cuda_graph = engine.main_graph = "active"
        preview = cuda_preview.Preview(engine)
        self.assertTrue(preview.available)
        engine.cuda_graph = "fallback"
        self.assertFalse(preview.available)
        engine.cuda_graph, engine.main_graph = "active", "fallback"
        self.assertFalse(preview.available)

    def test_browser_abort_does_not_write_an_error_to_a_closed_socket(self):
        handler = Mock()
        handler.fetch.side_effect = ConnectionAbortedError(10053, "aborted")
        server.Handler.process(handler, "GET")
        handler.send_data.assert_not_called()
        handler.server.slots.release.assert_called_once()

    def test_cpu_and_mlx_do_not_initialize_cuda_adapters(self):
        sdk = Mock()
        sdk.from_pretrained.return_value = SimpleNamespace()
        with patch.object(torch_engine, "runtime", return_value=(Mock(), sdk, "float32")) as runtime:
            with patch.object(engine, "Speech") as mlx:
                self.assertIs(engine.create_speech("folder", "mlx"), mlx.return_value)
                runtime.assert_not_called()
            cpu = engine.create_speech("folder", "cpu")
            self.assertEqual((cpu.cuda_graph, cpu.main_graph, cpu.preview), ("off", "off", None))

    def test_short_japanese_reference_starts_before_completion(self):
        model = self.worker.engine
        model.main_graph = model.cuda_graph = "active"
        model._prompt = [SimpleNamespace(ref_code=np.zeros((44, 16)))]
        register = model.model.model.talker.register_forward_hook
        preview = cuda_preview.Preview(model)
        model.torch.inference_mode.return_value = MagicMock()
        preview.short_window = Mock()
        output = []
        frame = b"\x00\x10" * cuda_preview.Window.samples
        preview.short_window.decode.side_effect = lambda codes, n: frame * n

        def stream(*_, language):
            self.assertEqual(language, "Japanese")
            callback = register.call_args.args[0]
            for _ in range(18):
                callback(None, (), SimpleNamespace(hidden_states=(object(),)))
            self.assertEqual(output, [frame * 12, frame * 2, frame * 4])
            yield frame * 23

        model.stream.side_effect = stream
        result = preview.stream("おかえり。", None, 13, None, output.append, language="Japanese")
        self.assertEqual(result, (frame * 23, True))
        self.assertEqual(b"".join(output), frame * 23)
        self.assertIsNone(preview.window)
        preview.short_window.codes.zero_.assert_called_once()
        register.return_value.remove.assert_called_once()

    def test_decoder_failure_keeps_the_full_tail_and_removes_hook(self):
        model = self.worker.engine
        model.main_graph = model.cuda_graph = "active"
        model._prompt = [SimpleNamespace(ref_code=np.zeros((90, 16)))]
        register = model.model.model.talker.register_forward_hook
        prefix = b"\x00\x08" * (12 * cuda_preview.Window.samples)
        complete = b"\x00\x10" * (24 * cuda_preview.Window.samples)

        def stream(*_, language):
            callback = register.call_args.args[0]
            for _ in range(16):
                callback(None, (), SimpleNamespace(hidden_states=(object(),)))
            yield complete

        model.stream.side_effect = stream
        preview = cuda_preview.Preview(model)
        preview.window = Mock()
        preview.window.decode.side_effect = [prefix, ValueError("decoder")]
        output = []
        with self.assertLogs(level="WARNING"):
            result = preview.stream("test", None, 0, None, output.append)
        self.assertEqual(result, (complete, True))
        self.assertEqual(output, [prefix, complete[len(prefix):]])
        self.assertFalse(preview.available)
        register.return_value.remove.assert_called_once()
