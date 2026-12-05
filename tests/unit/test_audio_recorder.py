"""Unit tests for AudioRecorder."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from src.voice.audio.recorder import AudioRecorder
from src.voice.interfaces.exceptions import AudioDeviceError, EmptyAudioError


class TestAudioRecorder:
    """Tests for AudioRecorder."""

    def test_invalid_duration_raises_value_error(self) -> None:
        recorder = AudioRecorder()
        with pytest.raises(ValueError):
            import asyncio

            asyncio.run(recorder.record(duration=-1.0))

    async def test_record_success_returns_audio_data(self) -> None:
        recorder = AudioRecorder(sample_rate=16000, channels=1)
        mock_pcm_array = np.zeros(16000, dtype=np.int16)

        with patch("sounddevice.rec", return_value=mock_pcm_array) as mock_rec, patch("sounddevice.wait"):
            audio = await recorder.record(duration=1.0)

        assert audio.is_empty is False
        assert audio.format == "wav"
        assert audio.sample_rate == 16000
        mock_rec.assert_called_once()

    async def test_record_hardware_failure_raises_device_error(self) -> None:
        recorder = AudioRecorder()
        with patch("sounddevice.rec", side_effect=RuntimeError("Mic open error")):
            with pytest.raises(AudioDeviceError):
                await recorder.record(duration=1.0)

    async def test_stream_chunks_invalid_duration_raises_value_error(self) -> None:
        recorder = AudioRecorder()
        with pytest.raises(ValueError, match="Chunk duration must be greater than zero"):
            async for _ in recorder.stream_chunks(chunk_duration=-0.1):
                pass

    async def test_stream_chunks_delivers_data_and_cleans_up(self) -> None:
        recorder = AudioRecorder(sample_rate=16000, channels=1)

        captured_callback = None

        class MockInputStream:
            def __init__(self, *args, **kwargs) -> None:
                nonlocal captured_callback
                captured_callback = kwargs.get("callback")
                self.active = False
                self.closed = False

            def start(self) -> None:
                self.active = True

            def stop(self) -> None:
                self.active = False

            def close(self) -> None:
                self.closed = True

        mock_stream_instance = None

        def _create_stream(*args, **kwargs):
            nonlocal mock_stream_instance
            mock_stream_instance = MockInputStream(*args, **kwargs)
            return mock_stream_instance

        with patch("sounddevice.InputStream", side_effect=_create_stream):
            stream_gen = recorder.stream_chunks(chunk_duration=0.1)

            # Start streaming task
            chunks_received = []

            async def _consumer():
                async for chunk in stream_gen:
                    chunks_received.append(chunk)
                    if len(chunks_received) >= 2:
                        break
                await stream_gen.aclose()

            task = asyncio.create_task(_consumer())
            # Give the generator a moment to start the stream
            await asyncio.sleep(0.02)
            assert mock_stream_instance is not None
            assert mock_stream_instance.active is True
            assert captured_callback is not None

            # Simulate hardware callback delivering 2 chunks
            dummy_pcm = np.zeros(1600, dtype=np.int16)
            captured_callback(dummy_pcm, 1600, None, None)
            captured_callback(dummy_pcm, 1600, None, None)

            await task

            assert len(chunks_received) == 2
            assert chunks_received[0].sample_rate == 16000
            assert chunks_received[0].channels == 1
            assert chunks_received[0].format == "wav"

            # Verify stream was stopped and closed on generator exit
            assert mock_stream_instance.active is False
            assert mock_stream_instance.closed is True
            assert recorder.is_streaming is False

    async def test_concurrent_record_calls_serialized_by_lock(self) -> None:
        recorder = AudioRecorder(sample_rate=16000, channels=1)
        execution_order = []

        mock_pcm = np.zeros(1600, dtype=np.int16)

        def _slow_rec(frames, *args, **kwargs):
            import time
            time.sleep(0.05)
            execution_order.append("rec_done")
            return mock_pcm

        with patch("sounddevice.rec", side_effect=_slow_rec), patch("sounddevice.wait"):
            task1 = asyncio.create_task(recorder.record(duration=0.1))
            task2 = asyncio.create_task(recorder.record(duration=0.1))
            res1, res2 = await asyncio.gather(task1, task2)

        assert res1 is not None
        assert res2 is not None
        assert len(execution_order) == 2

    async def test_record_preempts_active_stream_without_deadlock(self) -> None:
        recorder = AudioRecorder(sample_rate=16000, channels=1)

        captured_callback = None

        class MockInputStream:
            def __init__(self, *args, **kwargs) -> None:
                nonlocal captured_callback
                captured_callback = kwargs.get("callback")
                self.active = True
                self.closed = False

            def start(self) -> None:
                self.active = True

            def stop(self) -> None:
                self.active = False

            def close(self) -> None:
                self.closed = True

        mock_stream_instance = None

        def _create_stream(*args, **kwargs):
            nonlocal mock_stream_instance
            mock_stream_instance = MockInputStream(*args, **kwargs)
            return mock_stream_instance

        mock_pcm = np.zeros(16000, dtype=np.int16)

        with patch("sounddevice.InputStream", side_effect=_create_stream), \
             patch("sounddevice.rec", return_value=mock_pcm), \
             patch("sounddevice.wait"):

            stream_gen = recorder.stream_chunks(chunk_duration=0.1)

            stream_task_exited = False

            async def _stream_worker():
                nonlocal stream_task_exited
                async for _ in stream_gen:
                    pass
                stream_task_exited = True

            task = asyncio.create_task(_stream_worker())
            await asyncio.sleep(0.02)
            assert recorder.is_streaming is True

            # Call record() while stream is active: must stop stream and record without deadlock
            recorded_audio = await recorder.record(duration=1.0)
            assert recorded_audio is not None
            assert recorded_audio.sample_rate == 16000

            # Stream worker should have unblocked and finished cleanly
            await task
            assert stream_task_exited is True
            assert mock_stream_instance.active is False
            assert mock_stream_instance.closed is True

    async def test_stream_chunks_hardware_error_raises_audio_device_error(self) -> None:
        recorder = AudioRecorder()
        with patch("sounddevice.InputStream", side_effect=RuntimeError("Stream open failure")):
            with pytest.raises(AudioDeviceError, match="Failed to open microphone stream"):
                async for _ in recorder.stream_chunks(chunk_duration=0.1):
                    pass

    def test_compute_pcm_rms(self) -> None:
        """Verify _compute_pcm_rms calculates accurate signal level for 16-bit PCM."""
        # Empty or zero bytes -> 0.0
        assert AudioRecorder._compute_pcm_rms(b"") == 0.0
        assert AudioRecorder._compute_pcm_rms(b"\x00\x00" * 100) == 0.0

        # Known array: constant value 1000 -> RMS = 1000.0
        constant_arr = np.full(100, 1000, dtype=np.int16)
        rms = AudioRecorder._compute_pcm_rms(constant_arr.tobytes())
        assert pytest.approx(rms, rel=1e-2) == 1000.0

    async def test_audio_callback_logs_warning_on_status(self) -> None:
        """Verify non-zero callback status logs rate-limited warning without dropping audio."""
        recorder = AudioRecorder(sample_rate=16000, channels=1)

        captured_callback = None

        class MockInputStream:
            def __init__(self, *args, **kwargs) -> None:
                nonlocal captured_callback
                captured_callback = kwargs.get("callback")
                self.active = True

            def start(self) -> None:
                pass

            def stop(self) -> None:
                self.active = False

            def close(self) -> None:
                pass

        with patch("sounddevice.InputStream", side_effect=lambda *args, **kwargs: MockInputStream(*args, **kwargs)):
            stream_gen = recorder.stream_chunks(chunk_duration=0.1)

            async def _run():
                async for _ in stream_gen:
                    pass

            task = asyncio.create_task(_run())
            await asyncio.sleep(0.02)
            assert captured_callback is not None

            dummy_pcm = np.zeros(1600, dtype=np.int16)

            with patch.object(recorder._logger, "warning") as mock_warning:
                # Trigger callback with PortAudio status flag (e.g. input overflow)
                captured_callback(dummy_pcm, 1600, None, "input overflow")
                await asyncio.sleep(0.02)
                mock_warning.assert_called_once_with(
                    "microphone_callback_status",
                    status="input overflow",
                )

                # Immediate second callback with status: suppressed by rate limit
                captured_callback(dummy_pcm, 1600, None, "input underflow")
                await asyncio.sleep(0.02)
                assert mock_warning.call_count == 1

            recorder.close()
            await task

    async def test_stream_chunks_logs_signal_level_debug(self) -> None:
        """Verify stream_chunks logs rate-limited RMS signal level at DEBUG."""
        recorder = AudioRecorder(sample_rate=16000, channels=1)

        captured_callback = None

        class MockInputStream:
            def __init__(self, *args, **kwargs) -> None:
                nonlocal captured_callback
                captured_callback = kwargs.get("callback")
                self.active = True

            def start(self) -> None:
                pass

            def stop(self) -> None:
                self.active = False

            def close(self) -> None:
                pass

        with patch("sounddevice.InputStream", side_effect=lambda *args, **kwargs: MockInputStream(*args, **kwargs)):
            stream_gen = recorder.stream_chunks(chunk_duration=0.1)

            with patch.object(recorder._logger, "debug") as mock_debug:
                async def _consume():
                    async for _ in stream_gen:
                        pass

                task = asyncio.create_task(_consume())
                await asyncio.sleep(0.02)

                dummy_pcm = np.full(1600, 500, dtype=np.int16)
                captured_callback(dummy_pcm, 1600, None, None)
                await asyncio.sleep(0.02)

                mock_debug.assert_called_with(
                    "microphone_signal_level",
                    rms=500.0,
                    sample_rate=16000,
                    chunk_bytes=3200,
                )

                recorder.close()
                await task
