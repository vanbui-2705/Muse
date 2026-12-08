from __future__ import annotations

import json
import math
import os
import shutil
import struct
import subprocess
import sys
import threading
import time
import wave
import zlib
from io import BytesIO
from pathlib import Path
from typing import Any, Callable

from muse.domains.common import DomainError
from muse.domains.production import ManifestSubtitleCue, VideoManifestV1

# Global single-render concurrency gate per ARCHITECTURE_V4 §3.5
_RENDER_SEMAPHORE = threading.BoundedSemaphore(1)


def synthesize_fixture_png_1080x1920(scene_sequence: int) -> bytes:
    """Generates a valid 1080x1920 RGB PNG frame in pure Python stdlib (zero external image library needed)."""
    width, height = 1080, 1920
    palettes = [
        (24, 34, 68),
        (28, 56, 62),
        (52, 32, 72),
        (36, 48, 82),
        (22, 60, 52),
    ]
    r, g, b = palettes[(scene_sequence - 1) % len(palettes)]
    # Filter byte 0 (None) + 1080 * 3 RGB bytes per scanline
    row = b"\x00" + bytes([r, g, b]) * width
    # Add a subtle bright accent band in the center safe zone so motion/zoom is visually distinct
    accent = b"\x00" + bytes([min(r + 45, 255), min(g + 55, 255), min(b + 75, 255)]) * width
    raw_rows = bytearray()
    for y in range(height):
        if 760 <= y <= 1040:
            raw_rows.extend(accent)
        else:
            raw_rows.extend(row)

    compressed = zlib.compress(bytes(raw_rows), level=1)

    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", compressed) + _chunk(b"IEND", b"")


def synthesize_fixture_wav_speech(narration_text: str, *, sample_rate: int = 24_000) -> bytes:
    """Generates an audible, pleasant speech-paced WAV fixture proportional to Vietnamese word count."""
    words = max(len([w for w in narration_text.strip().split() if w]), 3)
    # Keep offline fixture brisk (~1.2s–3.5s per scene) while realistic and fast for automated tests
    duration_sec = max(1.2, min(4.0, round(words * 0.22, 2)))
    total_samples = int(sample_rate * duration_sec)
    freq = 220.0
    buf = BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        samples = bytearray(total_samples * 2)
        for i in range(total_samples):
            t = i / sample_rate
            # Gentle syllable-like envelope at 4 Hz so audio stream is clearly audible & non-silent
            env = 0.5 * (1.0 + math.sin(2.0 * math.pi * 4.0 * t))
            val = int(4500 * env * math.sin(2.0 * math.pi * freq * t))
            struct.pack_into("<h", samples, i * 2, val)
        wf.writeframes(bytes(samples))
    return buf.getvalue()


def _format_ass_time(ms: int) -> str:
    total_cs = max(0, round(ms / 10.0))
    cs = total_cs % 100
    total_s = total_cs // 100
    s = total_s % 60
    total_m = total_s // 60
    m = total_m % 60
    h = total_m // 60
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def escape_ass_text(text: str) -> str:
    """Escapes ASS override braces/backslashes so arbitrary text renders strictly as harmless glyphs."""
    return (
        text.replace("\\", " ")
        .replace("{", "(")
        .replace("}", ")")
        .replace("\r", " ")
        .replace("\n", " ")
        .strip()
    )


def write_shorts_ass_subtitles(
    cues: list[ManifestSubtitleCue],
    dest_path: Path,
    *,
    karaoke_highlight: bool = True,
) -> None:
    """Writes 1080x1920 safe-zone SubStation Alpha (.ass) captions with optional karaoke word highlight (wf-05 & SPEC_09)."""
    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "PlayResX: 1080\n"
        "PlayResY: 1920\n"
        "WrapStyle: 0\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: ShortsSafe,Arial,56,&H0000EAFF,&H00FFFFFF,&H00141414,&H80000000,"
        "-1,0,0,0,100,100,0,0,1,4,1,2,90,90,420,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines = [header]
    for cue in cues:
        start_str = _format_ass_time(cue.start_ms)
        end_str = _format_ass_time(cue.end_ms)
        safe_txt = escape_ass_text(cue.text)
        if karaoke_highlight:
            words = [w for w in safe_txt.split(" ") if w]
            total_cs = max(10, round((cue.end_ms - cue.start_ms) / 10.0))
            total_chars = max(1, sum(len(w) for w in words))
            tagged_parts: list[str] = []
            for w in words:
                w_cs = max(5, round(total_cs * (len(w) / total_chars)))
                tagged_parts.append(f"{{\\kf{w_cs}}}{w}")
            rendered_txt = " ".join(tagged_parts) if tagged_parts else safe_txt
        else:
            rendered_txt = safe_txt
        lines.append(f"Dialogue: 0,{start_str},{end_str},ShortsSafe,,0,0,0,,{rendered_txt}\n")
    dest_path.write_text("".join(lines), encoding="utf-8")


class FfprobeInspector:
    """Inspects media files safely via ffprobe argv without shell invocation."""

    def __init__(self, ffprobe_bin: str = "ffprobe", *, timeout_seconds: float = 20.0) -> None:
        self.ffprobe_bin = ffprobe_bin
        self.timeout_seconds = timeout_seconds

    def inspect(self, media_path: Path) -> dict[str, Any]:
        argv = [
            self.ffprobe_bin,
            "-v",
            "error",
            "-show_format",
            "-show_streams",
            "-of",
            "json",
            str(media_path),
        ]
        try:
            res = subprocess.run(
                argv,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=self.timeout_seconds,
                shell=False,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise DomainError("ffprobe_timeout", "ffprobe timed out inspecting media file.", retryable=True) from exc
        except OSError as exc:
            raise DomainError("ffprobe_unavailable", f"ffprobe binary error: {exc}", retryable=False) from exc

        if res.returncode != 0:
            raise DomainError("ffprobe_failed", f"ffprobe returned exit code {res.returncode}.", retryable=False)

        try:
            payload = json.loads(res.stdout)
        except ValueError as exc:
            raise DomainError("ffprobe_invalid_json", "ffprobe produced malformed JSON.", retryable=False) from exc

        streams = payload.get("streams") or []
        fmt = payload.get("format") or {}
        v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
        a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

        dur_sec_str = (
            fmt.get("duration")
            or (a_stream or {}).get("duration")
            or (v_stream or {}).get("duration")
            or "0"
        )
        duration_ms = max(1, round(float(dur_sec_str) * 1000))

        return {
            "duration_ms": duration_ms,
            "width": int(v_stream.get("width", 0)) if v_stream else 0,
            "height": int(v_stream.get("height", 0)) if v_stream else 0,
            "video_codec": str(v_stream.get("codec_name", "")) if v_stream else "",
            "audio_codec": str(a_stream.get("codec_name", "")) if a_stream else "",
            "has_video": v_stream is not None,
            "has_audio": a_stream is not None,
        }


def _kill_process_tree(proc: subprocess.Popen[Any]) -> None:
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            capture_output=True,
            shell=False,
            check=False,
        )
    else:
        proc.kill()
    try:
        proc.wait(timeout=3.0)
    except subprocess.TimeoutExpired:
        proc.kill()


class SafeFfmpegRenderer:
    """Renders validated VideoManifestV1 into 1080x1920 MP4 using controlled argv templates (shell=False)."""

    def __init__(
        self,
        ffmpeg_bin: str = "ffmpeg",
        *,
        timeout_seconds: float = 300.0,
    ) -> None:
        self.ffmpeg_bin = ffmpeg_bin
        self.timeout_seconds = timeout_seconds

    def render_manifest(
        self,
        *,
        manifest: VideoManifestV1,
        visual_paths: list[Path],
        audio_paths: list[Path],
        bgm_path: Path | None = None,
        karaoke_highlight: bool = True,
        job_tmp_dir: Path,
        should_cancel: Callable[[], bool] | None = None,
    ) -> bytes:
        """Stages inputs in job_tmp_dir, executes controlled FFmpeg argv under 1-render lock, returns MP4 bytes."""
        acquired = _RENDER_SEMAPHORE.acquire(timeout=self.timeout_seconds)
        if not acquired:
            raise DomainError("render_busy", "Timed out waiting for single-render concurrency lock.", retryable=True)

        job_tmp_dir.mkdir(parents=True, exist_ok=True)
        try:
            captions_path = job_tmp_dir / "captions.ass"
            write_shorts_ass_subtitles(
                manifest.subtitle_cues,
                captions_path,
                karaoke_highlight=karaoke_highlight,
            )

            # Stage scene inputs with clean numeric filenames inside job_tmp_dir
            concat_video_lines: list[str] = []
            concat_audio_lines: list[str] = []

            for idx, (sc, v_src, a_src) in enumerate(zip(manifest.scenes, visual_paths, audio_paths), start=1):
                if should_cancel and should_cancel():
                    raise DomainError("job_cancelled", "Render cancelled before scene synthesis.", retryable=False)

                scene_mp4 = job_tmp_dir / f"scene_{idx:02d}.mp4"
                dur_sec = f"{sc.duration_ms / 1000.0:.3f}"
                fps = int(manifest.output_spec.fps)
                frames = max(1, round((sc.duration_ms / 1000.0) * fps))
                is_still_image = v_src.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")

                if is_still_image and sc.motion_preset in ("slow_zoom_in", "slow_zoom_out"):
                    z_expr = (
                        "min(zoom+0.0014,1.12)"
                        if sc.motion_preset == "slow_zoom_in"
                        else "if(eq(on,1),1.12,max(1.0,zoom-0.0014))"
                    )
                    vf_expr = (
                        "scale=1080:1920:force_original_aspect_ratio=decrease,"
                        "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=black,"
                        f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps={fps},"
                        "setsar=1,format=yuv420p"
                    )
                    scene_argv = [
                        self.ffmpeg_bin,
                        "-y",
                        "-i",
                        str(v_src),
                        "-vf",
                        vf_expr,
                        "-frames:v",
                        str(frames),
                        "-t",
                        dur_sec,
                        "-c:v",
                        "libx264",
                        "-preset",
                        "ultrafast",
                        "-pix_fmt",
                        "yuv420p",
                        "-an",
                        str(scene_mp4),
                    ]
                else:
                    vf_expr = (
                        "scale=1080:1920:force_original_aspect_ratio=decrease,"
                        "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,format=yuv420p"
                    )
                    input_flags = ["-loop", "1", "-t", dur_sec] if is_still_image else ["-t", dur_sec]
                    scene_argv = [
                        self.ffmpeg_bin,
                        "-y",
                        *input_flags,
                        "-i",
                        str(v_src),
                        "-vf",
                        vf_expr,
                        "-r",
                        str(fps),
                        "-c:v",
                        "libx264",
                        "-preset",
                        "ultrafast",
                        "-pix_fmt",
                        "yuv420p",
                        "-an",
                        str(scene_mp4),
                    ]
                self._run_bounded(scene_argv, cwd=job_tmp_dir, should_cancel=should_cancel)
                concat_video_lines.append(f"file 'scene_{idx:02d}.mp4'\n")

                # Normalize each scene audio to consistent 48kHz stereo WAV for glitch-free concat
                norm_wav = job_tmp_dir / f"audio_{idx:02d}.wav"
                audio_argv = [
                    self.ffmpeg_bin,
                    "-y",
                    "-i",
                    str(a_src),
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    str(norm_wav),
                ]
                self._run_bounded(audio_argv, cwd=job_tmp_dir, should_cancel=should_cancel)
                concat_audio_lines.append(f"file 'audio_{idx:02d}.wav'\n")

            v_list = job_tmp_dir / "v_concat.txt"
            a_list = job_tmp_dir / "a_concat.txt"
            v_list.write_text("".join(concat_video_lines), encoding="utf-8")
            a_list.write_text("".join(concat_audio_lines), encoding="utf-8")

            audio_input_args = ["-f", "concat", "-safe", "0", "-i", "a_concat.txt"]
            if bgm_path is not None and manifest.bgm_cue is not None:
                # Concatenate voiceover scenes first, then mix looped licensed BGM underneath with normalize=0
                vo_wav = job_tmp_dir / "vo_full.wav"
                self._run_bounded(
                    [
                        self.ffmpeg_bin,
                        "-y",
                        "-f",
                        "concat",
                        "-safe",
                        "0",
                        "-i",
                        "a_concat.txt",
                        "-c:a",
                        "pcm_s16le",
                        "vo_full.wav",
                    ],
                    cwd=job_tmp_dir,
                    should_cancel=should_cancel,
                )
                vol = float(manifest.bgm_cue.volume_ratio)
                filter_expr = (
                    f"[0:a]volume=1.0[vo];"
                    f"[1:a]volume={vol:.3f}[bgm];"
                    f"[vo][bgm]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[aout]"
                )
                self._run_bounded(
                    [
                        self.ffmpeg_bin,
                        "-y",
                        "-i",
                        "vo_full.wav",
                        "-stream_loop",
                        "-1",
                        "-i",
                        str(bgm_path),
                        "-filter_complex",
                        filter_expr,
                        "-map",
                        "[aout]",
                        "-ar",
                        "48000",
                        "-ac",
                        "2",
                        "mixed_audio.wav",
                    ],
                    cwd=job_tmp_dir,
                    should_cancel=should_cancel,
                )
                audio_input_args = ["-i", "mixed_audio.wav"]

            out_mp4 = job_tmp_dir / "final_output.mp4"
            final_argv = [
                self.ffmpeg_bin,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                "v_concat.txt",
                *audio_input_args,
                "-vf",
                "ass=captions.ass",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "22",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "160k",
                "-ar",
                "48000",
                "-movflags",
                "+faststart",
                "final_output.mp4",
            ]
            self._run_bounded(final_argv, cwd=job_tmp_dir, should_cancel=should_cancel)

            if not out_mp4.exists() or out_mp4.stat().st_size == 0:
                raise DomainError("ffmpeg_empty_output", "FFmpeg finished without producing MP4 output.", retryable=False)
            return out_mp4.read_bytes()
        finally:
            shutil.rmtree(job_tmp_dir, ignore_errors=True)
            _RENDER_SEMAPHORE.release()

    def _run_bounded(
        self,
        argv: list[str],
        *,
        cwd: Path,
        should_cancel: Callable[[], bool] | None,
    ) -> None:
        deadline = time.monotonic() + self.timeout_seconds
        try:
            proc = subprocess.Popen(
                argv,
                cwd=str(cwd),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                shell=False,
            )
        except OSError as exc:
            raise DomainError("ffmpeg_unavailable", f"FFmpeg binary execution failed: {exc}", retryable=False) from exc

        stderr_chunks: list[str] = []
        # Drain stderr on a daemon helper thread so pipes never deadlock
        def _drain_stderr() -> None:
            if proc.stderr:
                stderr_chunks.append(proc.stderr.read())

        reader = threading.Thread(target=_drain_stderr, daemon=True)
        reader.start()

        try:
            while proc.poll() is None:
                if should_cancel and should_cancel():
                    _kill_process_tree(proc)
                    raise DomainError("job_cancelled", "FFmpeg subprocess terminated due to job cancellation.", retryable=False)
                if time.monotonic() > deadline:
                    _kill_process_tree(proc)
                    raise DomainError("ffmpeg_timeout", "FFmpeg subprocess exceeded render timeout.", retryable=True)
                time.sleep(0.05)
        finally:
            if proc.poll() is None:
                _kill_process_tree(proc)
            reader.join(timeout=1.0)

        if proc.returncode != 0:
            err_tail = ("".join(stderr_chunks))[-400:]
            raise DomainError("ffmpeg_render_failed", f"FFmpeg exited with code {proc.returncode}: {err_tail}", retryable=False)

    def extract_thumbnail_png(self, *, mp4_path: Path, work_dir: Path) -> bytes:
        """Extracts a crisp 1080x1920 PNG cover frame from rendered Shorts MP4 (SPEC_09)."""
        work_dir.mkdir(parents=True, exist_ok=True)
        out_png = work_dir / f"thumb_{os.getpid()}.png"
        try:
            argv = [
                self.ffmpeg_bin,
                "-y",
                "-ss",
                "0.20",
                "-i",
                str(mp4_path),
                "-frames:v",
                "1",
                "-vf",
                "scale=1080:1920",
                str(out_png),
            ]
            self._run_bounded(argv, cwd=work_dir, should_cancel=None)
            if not out_png.exists() or out_png.stat().st_size == 0:
                return synthesize_fixture_png_1080x1920(1)
            return out_png.read_bytes()
        finally:
            out_png.unlink(missing_ok=True)
