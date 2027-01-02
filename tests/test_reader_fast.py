"""No service, device or model. Exercise the real queue with synthetic PCM."""
import base64
from contextlib import ExitStack, redirect_stdout
import ctypes
import io
import json
import os
import threading
import time
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from examples import codex_voice
from studio import audio, client, reader_output, reader_stream, reading, renders, server, service
from studio.settings import RATE, StudioError

TEXT = "只有备份完成后才继续。"
BLOCK = b"\x00\x10" * (reader_stream.PREBUFFER // 2)


class FastReaderTests(TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.app = service.Studio.__new__(service.Studio)
        self.app.reader = reading.Reader()
        self.app.preset_source = "bundled"
        self.app.profile = "mlx"
        library = Mock()
        library.get.return_value = SimpleNamespace(temporary=False, name="demo")
        with patch("studio.renders.threading.Thread.start"):
            self.worker = self.app.renders = renders.Renders(
                True, library, Mock(), SimpleNamespace(folder=None))
        self.engine = Mock(current=None)
        self.app.archive = self.worker.archive
        self.app.archive.read.side_effect = StudioError("not archived")
        self.engine.stream.side_effect = lambda *_, **__: (part for part in (BLOCK, BLOCK))
        self.load = stack.enter_context(patch.object(renders, "create_speech", return_value=self.engine))
        self.rpc = stack.enter_context(patch.object(client, "request", side_effect=self.app.act))
        self.output = Mock(started=False)
        self.output.queued.return_value = 0
        self.open_device = stack.enter_context(patch.object(reader_stream, "open_output", return_value=self.output))
        self.play = stack.enter_context(patch.object(codex_voice, "play_checked"))
        self.log = stack.enter_context(redirect_stdout(io.StringIO()))
        self.scope = codex_voice.scope_for("test")
        self.turn = 0

    def action(self, op, **fields):
        return self.app.act("reading", dict(op=op, **fields))

    def authorize(self, **flags):
        reply = self.action("open", scope=self.scope, **flags)
        self.owner = reply["owner"]
        return reply

    def offer(self, session="test"):
        self.turn += 1
        event = dict(cwd=os.getcwd(), hook_event_name="Stop", stop_hook_active=False,
                     session_id=session, turn_id=str(self.turn), last_assistant_message="朗读：" + TEXT)
        codex_voice.forward(io.BytesIO(json.dumps(event).encode()))
        return self.app.reader.job

    def work(self):
        # Drain queued items synchronously. Stop at the next idle wait.
        queue = self.worker.pending
        get = queue.get

        def next_item(timeout):
            if queue.empty():
                raise StopIteration
            return get(timeout=timeout)

        with patch.object(queue, "get", next_item), self.assertRaises(StopIteration):
            self.worker._worker()

    def complete(self):
        job = self.offer()
        self.work()
        self.assertEqual(job.state, "done")
        self.assertEqual(codex_voice.current(self.owner)["job"], job.id)
        self.action("done", owner=self.owner, id=job.id)
        self.worker._collect()

    def assert_private(self, job):
        self.assertNotIn(job.id, self.worker.jobs)
        for route in ("job", "cancel"):
            with self.assertRaises(StudioError):
                self.app.act(route, {"id": job.id})
        for route in ("audio", "stream"):
            handler = Mock(path=f"/api/{route}/{job.id}")
            handler.server.studio = self.app
            with self.assertRaises(StudioError):
                server.Handler.fetch(handler)
            handler.send_data.assert_not_called()
            handler.stream.assert_not_called()

    def assert_discarded(self, job):
        self.assert_private(job)
        self.assertTrue(job.cancel.is_set())
        self.assertFalse(job.audio or job.preview_audio or job.text or job.result or job.error)
        for original in (False, True):
            self.assertEqual(self.action("chunk", owner=self.owner, id=job.id,
                                         offset=0, original=original), {})

    def test_private_until_done_ordinary_replay_and_cancel_still_work(self):
        self.authorize(stream=True)
        job = self.offer()
        self.assert_private(job)
        self.assertFalse(job.cancel.is_set())
        self.assertTrue(codex_voice.current(self.owner)["cold"])
        web = self.worker.submit(dict(voice="kimi", text="网页试听。", temporary=True))
        self.work()
        self.assert_private(job)
        self.assertEqual(self.app.sound(web.id), audio.wav(BLOCK * 2))
        for owner, key in [("other", job.id), (self.owner, web.id)]:
            self.assertFalse(self.action("chunk", owner=owner, id=key, offset=0, original=True))
        self.action("done", owner=self.owner, id=web.id)
        self.assertTrue(reader_stream.read_chunk(self.owner, job.id, 0, original=True)[0])
        self.action("done", owner=self.owner, id=job.id)
        self.assert_discarded(job)
        self.engine.current = "kimi"
        self.offer()
        self.assertFalse(codex_voice.current(self.owner)["cold"])
        self.action("close", owner=self.owner)
        self.assertEqual(self.app.act("job", dict(id=web.id))["result"]["text"], web.text)
        self.assertEqual(self.app.sound(web.id), audio.wav(BLOCK * 2))
        self.app.act("cancel", dict(id=web.id))
        self.assertTrue(web.cancel.is_set())

    def test_original_requires_checks_and_never_uses_cuda_preview(self):
        self.worker.device = "cuda"
        with patch.object(self.app, "cuda_preview", return_value=True):
            self.authorize(stream=True)
        job = self.offer()
        preview = b"\x00\x08" * (RATE // 6)

        def generate(text, voice, seed, cancel, emit, *, language="Chinese"):
            emit(preview)
            self.assert_private(job)
            self.assertEqual(reader_stream.read_chunk(self.owner, job.id, 0)[0], preview)
            self.assertFalse(self.action("chunk", owner=self.owner, id=job.id, offset=0, original=True))
            return BLOCK * 2, True

        self.engine.preview.available = True
        self.engine.preview.stream.side_effect = generate
        self.work()
        with patch.object(time, "sleep"):
            reader_stream.play_checked(self.owner, job.id, job.result["duration"])
        self.assertEqual(b"".join(call.args[0] for call in self.output.write.call_args_list), BLOCK * 2)
        self.action("close", owner=self.owner)
        self.assert_discarded(job)

    def test_completed_job_expires_without_poll_and_releases_private_engine(self):
        for reason in ("heartbeat", "job", "lease"):
            with self.subTest(reason=reason):
                self.authorize(resident=True)
                job = self.offer()
                self.work()
                self.assertTrue(job.result and job.audio)
                reader = self.app.reader
                if reason == "heartbeat":
                    reader.pulse -= reading.HEARTBEAT
                elif reason == "job":
                    job.created -= reading.JOB_LIMIT
                else:
                    reader.deadline -= reading.TTL
                reader.expire()
                self.assertIsNone(reader.owner)
                self.assert_discarded(job)
                self.worker._collect()
                self.assertIsNone(self.worker.engine)

    def test_failed_synthesis_and_dictation_purge_without_poll(self):
        def broken(*_, **__):
            yield BLOCK
            raise StudioError(TEXT)

        for reason in ("asr", "warning", "synthesis"):
            with self.subTest(reason=reason):
                self.authorize()
                job = self.offer()
                self.worker.recognition = Mock(folder=reason == "asr")
                self.worker.recognition.hear.return_value = TEXT.replace("备份", "备分")
                if reason == "synthesis":
                    self.engine.stream.side_effect = broken
                warnings = ["warning"] if reason == "warning" else []
                with patch.object(audio, "quality", return_value=warnings):
                    self.work()
                self.assertIsNone(self.app.reader.owner)
                self.assert_discarded(job)
                self.assertIsNone(self.worker.engine)

    def test_revoke_while_trimming_or_checking_then_reopen(self):
        for stage in ("trim_start", "quality"):
            with self.subTest(stage=stage):
                self.authorize()
                job = self.offer()
                entered = threading.Event()
                resume = threading.Event()
                real = getattr(audio, stage)

                def pause(*args):
                    entered.set()
                    if not resume.wait(timeout=3):
                        raise RuntimeError("timed out waiting for revocation")
                    return real(*args)

                with patch.object(audio, stage, pause):
                    thread = threading.Thread(target=self.work, daemon=True)
                    thread.start()
                    try:
                        self.assertTrue(entered.wait(timeout=3))
                        self.action("close", owner=self.owner)
                        self.assert_discarded(job)
                        self.authorize()
                        next_job = self.offer()
                    finally:
                        resume.set()
                        thread.join(timeout=3)
                self.assertFalse(thread.is_alive())
                self.assertTrue(job.done.is_set())
                self.assert_discarded(job)
                self.assertEqual(codex_voice.current(self.owner)["job"], next_job.id)
                self.action("close", owner=self.owner)
                self.assert_discarded(next_job)

    def test_revoke_during_dictation_with_an_exported_sample_view(self):
        self.worker.recognition = Mock(folder=True)
        self.authorize(stream=True)
        job = self.offer()
        cleared = []

        def hear(pcm, *, temporary):
            with memoryview(pcm):
                self.action("close", owner=self.owner)
                cleared.append(temporary and not job.audio and not job.text)
            return TEXT

        self.worker.recognition.hear.side_effect = hear
        self.work()
        self.assertEqual(cleared, [True])
        self.assert_discarded(job)
        self.assertIsNone(self.worker.engine)

    def test_default_loads_on_demand_and_retires_each_private_engine(self):
        self.authorize()
        self.assertTrue(self.worker.pending.empty())
        self.complete()
        self.assertIsNone(self.worker.engine)
        self.complete()
        self.assertIsNone(self.worker.engine)
        self.assertEqual(self.load.call_count, 2)
        self.worker.archive.save.assert_not_called()

    def test_resident_preloads_reuses_and_releases(self):
        self.assertEqual(self.authorize(resident=True)["resident"], "owned")
        self.work()
        self.assertIs(self.worker.engine, self.engine)
        self.engine.stream.assert_not_called()
        self.complete()
        self.complete()
        self.load.assert_called_once()
        self.action("close", owner=self.owner)
        self.worker._collect()
        self.assertIsNone(self.worker.engine)

    def test_preexisting_and_web_takeover_survive_close(self):
        self.worker.engine = self.engine
        self.assertEqual(self.authorize(resident=True)["resident"], "shared")
        self.complete()
        self.action("close", owner=self.owner)
        self.worker._collect()
        self.assertIs(self.worker.engine, self.engine)
        self.worker.engine = None
        self.authorize(resident=True)
        self.work()
        self.complete()
        self.worker.submit(dict(voice="kimi", text="网页试听。", temporary=True))
        self.action("close", owner=self.owner)
        self.work()
        self.assertIs(self.worker.engine, self.engine)

    def test_heartbeat_expiry_and_close_during_warmup(self):
        self.authorize(resident=True)
        self.action("close", owner=self.owner)
        self.work()
        self.load.assert_not_called()
        self.authorize(resident=True)
        self.work()
        self.app.reader.pulse -= reading.HEARTBEAT
        self.app.reader.expire()
        self.worker._collect()
        self.assertIsNone(self.worker.engine)

    def test_stream_is_owner_and_job_bound_and_stop_revokes(self):
        self.assertEqual(self.authorize(stream=True)["mode"], "mlx")
        self.assertIsNone(self.offer("elsewhere"))
        job = self.offer()
        job.state = "generating"
        job.audio.extend(BLOCK)
        for owner, key, offset in [("wrong", job.id, 0), (self.owner, "other", 0),
                                   (self.owner, job.id, -1), (self.owner, job.id, 1)]:
            self.assertEqual(self.action("chunk", owner=owner, id=key, offset=offset), {})
        data, complete, eof = reader_stream.read_chunk(self.owner, job.id, 0)
        self.assertEqual(data, BLOCK)
        self.assertFalse(complete or eof)
        self.action("close", owner=self.owner)
        with self.assertRaises(RuntimeError):
            reader_stream.read_chunk(self.owner, job.id, 0)
        self.assertTrue(job.cancel.is_set())

    def test_reader_only_dictation_does_not_pin_or_clear_a_shared_decoder(self):
        recognition = service.Recognition("synthetic")
        sdk = Mock()
        load = sdk.OfflineRecognizer.from_sense_voice
        load.return_value.create_stream.return_value.result.text = TEXT
        with patch.dict("sys.modules", sherpa_onnx=sdk):
            self.assertEqual(recognition.hear(BLOCK * 2, temporary=True), TEXT)
            self.assertIsNone(recognition.decoder)
            self.assertEqual(recognition.hear(BLOCK * 2), TEXT)
            self.assertEqual(recognition.hear(BLOCK * 2, temporary=True), TEXT)
            self.assertIs(recognition.decoder, load.return_value)
            self.assertEqual(load.call_count, 2)

    def test_asr_cpu_and_cuda_capability(self):
        self.worker.recognition.folder = "synthetic"
        self.assertEqual(self.authorize(stream=True)["reason"], "dictation")
        job = self.offer()
        job.audio.extend(BLOCK)
        self.assertFalse(self.action("chunk", owner=self.owner, id=job.id, offset=0))
        self.action("close", owner=self.owner)
        self.worker.recognition.folder = None
        for device in ("cpu", "cuda"):
            self.worker.device = device
            self.assertEqual(self.authorize(stream=True)["mode"], "full")
            self.action("close", owner=self.owner)
        with patch.object(self.app, "cuda_preview", return_value=True):
            self.assertEqual(self.authorize(stream=True)["mode"], "cuda")
        self.worker.engine = self.engine
        self.engine.preview.available = True
        job = self.offer()
        job.audio.extend(BLOCK)
        job.preview_audio.extend(b"\x00\x08" * 12)
        self.assertEqual(reader_stream.read_chunk(self.owner, job.id, 0)[0], bytes(job.preview_audio))
        self.engine.preview.available = False
        self.assertIsNone(reader_stream.read_chunk(self.owner, job.id, 0))

    def test_stream_failure_before_start_falls_back_to_same_job_once(self):
        self.open_device.side_effect = OSError()
        ticks = 0

        def tick(_):
            nonlocal ticks
            ticks += 1
            if ticks == 1:
                self.offer().audio.extend(BLOCK)
            elif ticks == 2:
                self.work()
            else:
                raise KeyboardInterrupt

        with patch.object(time, "sleep", tick), self.assertRaises(KeyboardInterrupt):
            codex_voice.listen(self.scope, stream=True)
        self.play.assert_called_once()
        self.assertEqual(self.play.call_args.args[-1], 0.48)
        self.assertEqual(self.turn, 1)
        self.assertFalse(self.worker.jobs)

    def test_successful_foreground_stream_uses_one_render_no_wav(self):
        ticks = 0

        def tick(_):
            nonlocal ticks
            ticks += 1
            if ticks == 1:
                self.offer().audio.extend(BLOCK * 2)
            elif ticks == 2:
                self.output.write.assert_called_once_with(BLOCK * 2)
                self.work()
            elif self.app.reader.job is None:
                raise KeyboardInterrupt
            elif ticks > 10:
                self.fail("stream did not complete")

        with patch.object(time, "sleep", tick), self.assertRaises(KeyboardInterrupt):
            codex_voice.listen(self.scope, stream=True, resident=True)
        self.play.assert_not_called()
        self.assertFalse(self.worker.jobs)
        delivered = b"".join(call.args[0] for call in self.output.write.call_args_list)
        self.assertEqual(delivered, BLOCK * 4)
        self.output.close.assert_called_once_with(True)
        self.worker._collect()
        self.assertIsNone(self.worker.engine)

    def test_warning_after_start_aborts_without_replay(self):
        def tick(_):
            if not self.app.reader.job:
                self.offer().audio.extend(BLOCK * 2)
            elif self.output.write.called:
                job = self.app.reader.job
                job.state = "done"
                job.result = dict(warnings=["warning"])
            else:
                self.fail("expected early audio")

        with patch.object(time, "sleep", tick), self.assertRaises(RuntimeError):
            codex_voice.listen(self.scope, stream=True, resident=True)
        self.play.assert_not_called()
        self.output.write.assert_called_once_with(BLOCK * 2)
        self.output.close.assert_called_once_with(False)
        self.assertIsNone(self.app.reader.owner)


class PlaybackChecks(TestCase):
    def test_windows_continuous_pcm_has_no_gaps_or_overlong_queue(self):
        # Model a driver which keeps a header in-flight until its entire payload plays.
        data = bytes(range(240)) * 400
        for delay_ms in (1, 5, 13):
            clock = 0
            end = None
            active = []
            received = bytearray()
            api = Mock()
            api.waveOutOpen.return_value = 0
            api.waveOutPrepareHeader.return_value = 0
            api.waveOutUnprepareHeader.return_value = 0

            def write(handle, ref, size):
                nonlocal end
                header = ref._obj
                self.assertLessEqual(header.length, RATE * 2 * 40 // 1000)
                if end is None:
                    end = clock
                self.assertLessEqual(clock, end, "gap between headers")
                end += header.length // 48
                self.assertLessEqual(end - clock, 160)
                active.append((end, header))
                received.extend(ctypes.string_at(header.data, header.length))
                return 0

            def chunk(owner, key, offset):
                nonlocal clock
                clock += delay_ms
                while active and active[0][0] <= clock:
                    active.pop(0)[1].flags |= 1
                block = data[offset:offset + reading.CHUNK_BYTES]
                done = offset + len(block) == len(data)
                return block, done, done

            def sleep(seconds):
                nonlocal clock
                clock += round(seconds * 1000)
                self.assertLess(clock, 2500)

            api.waveOutWrite.side_effect = write
            with self.subTest(delay=delay_ms), \
                    patch.object(ctypes, "WinDLL", create=True, return_value=api), \
                    patch.object(reader_stream, "open_output", reader_output.WindowsOutput), \
                    patch.object(reader_stream, "read_chunk", chunk), patch.object(time, "sleep", sleep):
                self.assertTrue(reader_stream.stream_turn("owner", "key"))
                self.assertEqual(received, data)
                self.assertEqual(api.waveOutUnprepareHeader.call_count, 50)
                api.waveOutClose.assert_called_once()
                api.waveOutReset.assert_not_called()

    def test_mac_underfill_pads_silence_and_device_fault_stops(self):
        fake = Mock()
        device = fake.RawOutputStream.return_value
        device.active = False
        with patch.dict("sys.modules", sounddevice=fake):
            output = reader_output.MacOutput()
        output.write(b"\x12\x34")
        device.active = True
        block = bytearray(8)
        callback = fake.RawOutputStream.call_args.kwargs["callback"]
        callback(block, 4, None, SimpleNamespace(output_underflow=False))
        self.assertEqual(block, b"\x12\x34" + bytes(6))
        self.assertEqual(output.queued(), 0)
        callback(block, 4, None, SimpleNamespace(output_underflow=True))
        with self.assertRaises(OSError):
            output.queued()
        output.close(False)
        device.abort.assert_called_once()
        device.close.assert_called_once()

    def test_starvation_rebuffers_without_repeating_or_dropping_pcm(self):
        output = Mock()
        output.queued.return_value = 0
        small = bytes(100)
        packets = [(BLOCK, False, False), (b"", False, False), (small, False, False),
                   (b"", False, False), (BLOCK, False, False), (b"", True, True), (b"", True, True)]
        with patch.object(reader_stream, "open_output", return_value=output), \
                patch.object(reader_stream, "read_chunk", side_effect=packets), \
                patch.object(time, "sleep"), redirect_stdout(io.StringIO()) as logs:
            self.assertTrue(reader_stream.stream_turn("owner", "key"))
        self.assertIn("缓冲", logs.getvalue())
        self.assertEqual(b"".join(call.args[0] for call in output.write.call_args_list), BLOCK + small + BLOCK)
        output.close.assert_called_once_with(True)

    def test_interrupt_or_driver_failure_after_submission_never_falls_back(self):
        for failure in (KeyboardInterrupt, OSError):
            output = Mock(started=True)
            output.queued.side_effect = failure()
            with patch.object(reader_stream, "open_output", return_value=output), \
                    patch.object(reader_stream, "read_chunk", return_value=(BLOCK, False, False)), \
                    patch.object(time, "sleep"), self.assertRaises(failure):
                reader_stream.stream_turn("owner", "key")
            output.close.assert_called_once_with(False)
            output.write.assert_called_once()

    def test_malformed_chunk_is_not_an_audio_fallback(self):
        for fields in [dict(offset=2), dict(pcm=base64.b64encode(b"x")), dict(id="wrong"),
                       dict(active=False), dict(eof=True)]:
            reply = dict(active=True, pcm="", offset=0, id="key", complete=False, eof=False)
            with patch.object(client, "request", return_value={**reply, **fields}), \
                    self.assertRaises((RuntimeError, ValueError)):
                reader_stream.read_chunk("owner", "key", 0)
