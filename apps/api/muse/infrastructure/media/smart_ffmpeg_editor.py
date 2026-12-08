from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

from muse.domains.common import DomainError
from muse.domains.production import ManifestSubtitleCue
from muse.domains.smart_editor import ReframeLayoutMode, solve_non_silent_intervals
from muse.infrastructure.media.ffmpeg_tools import FfprobeInspector, write_shorts_ass_subtitles

_SILENCE_START_RE = re.compile(r"silence_start:\s*([0-9.]+)")
_SILENCE_END_RE = re.compile(r"silence_end:\s*([0-9.]+)")


def synthesize_fixture_horizontal_16x9_mp4_with_pause(
    work_dir: Path,
    *,
    ffmpeg_bin: str = "ffmpeg",
) -> bytes:
    """Creates a real 1280x720 (16:9) MP4 test clip containing 1.5s speech + 1.2s dead silence + 1.5s speech (4.2s total)."""
    work_dir.mkdir(parents=True, exist_ok=True)
    out = work_dir / "fixture_16x9_pause.mp4"
    # Audio: 440Hz tone during [0..1.5s] and [2.7..4.2s], completely silent during [1.5..2.7s]!
    af_expr = "volume='if(between(t,1.5,2.7),0,0.4)':eval=frame"
    cmd = [
        ffmpeg_bin,
        "-y",
        "-f",
        "lavfi",
        "-i",
        "testsrc=size=1280x720:rate=30:duration=4.2",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:sample_rate=48000:duration=4.2",
        "-af",
        af_expr,
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        str(out),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=30.0, shell=False, check=False)
    if res.returncode != 0 or not out.exists():
        raise RuntimeError(f"Failed to synthesize 16:9 fixture MP4: {res.stderr[-300:]}")
    return out.read_bytes()


class SmartFfmpegEditor:
    """Zero-token deterministic FFmpeg video editor: sub-clipping, silence jump-cuts, 16:9->9:16 blur/split, Karaoke ASS & -14 LUFS."""

    def __init__(
        self,
        *,
        ffmpeg_bin: str = "ffmpeg",
        ffprobe: FfprobeInspector | None = None,
        timeout_seconds: float = 240.0,
    ) -> None:
        self.ffmpeg_bin = ffmpeg_bin
        self.ffprobe = ffprobe or FfprobeInspector()
        self.timeout_seconds = timeout_seconds

    def detect_silences_ms(
        self,
        input_path: Path,
        *,
        noise_db: int = -35,
        min_silence_sec: float = 0.35,
    ) -> list[tuple[int, int]]:
        safe_db = max(-60, min(int(noise_db), -15))
        safe_dur = max(0.15, min(float(min_silence_sec), 5.0))
        cmd = [
            self.ffmpeg_bin,
            "-hide_banner",
            "-i",
            str(input_path),
            "-af",
            f"silencedetect=noise={safe_db}dB:d={safe_dur:.2f}",
            "-f",
            "null",
            "-",
        ]
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=self.timeout_seconds,
            shell=False,
            check=False,
        )
        log_txt = f"{res.stdout}\n{res.stderr}"
        starts = [round(float(m.group(1)) * 1000) for m in _SILENCE_START_RE.finditer(log_txt)]
        ends = [round(float(m.group(1)) * 1000) for m in _SILENCE_END_RE.finditer(log_txt)]
        pairs: list[tuple[int, int]] = []
        for idx, s_ms in enumerate(starts):
            if idx < len(ends) and ends[idx] > s_ms:
                pairs.append((s_ms, ends[idx]))
        return pairs

    def render_smart_short(
        self,
        *,
        primary_path: Path,
        work_dir: Path,
        layout_mode: ReframeLayoutMode = "blur_canvas_16x9",
        secondary_broll_path: Path | None = None,
        clip_start_ms: int | None = None,
        clip_end_ms: int | None = None,
        trim_silence: bool = True,
        silence_noise_db: int = -35,
        min_silence_sec: float = 0.35,
        normalize_lufs: bool = True,
        subtitle_cues: list[ManifestSubtitleCue] | None = None,
    ) -> tuple[bytes, dict[str, int]]:
        """Executes deterministic FFmpeg cutting, silence jump-cutting, 9:16 layout, Karaoke ASS & -14 LUFS mastering."""
        if work_dir.exists():
            shutil.rmtree(work_dir, ignore_errors=True)
        work_dir.mkdir(parents=True, exist_ok=True)

        try:
            current_video = primary_path

            # Step 1: Optional sub-clipping from a long source video
            if clip_start_ms is not None or clip_end_ms is not None:
                s_sec = max(0.0, (clip_start_ms or 0) / 1000.0)
                sliced_path = work_dir / "step1_sliced.mp4"
                slice_cmd = [self.ffmpeg_bin, "-y", "-ss", f"{s_sec:.3f}"]
                if clip_end_ms is not None and clip_end_ms > (clip_start_ms or 0):
                    dur_sec = (clip_end_ms - (clip_start_ms or 0)) / 1000.0
                    slice_cmd.extend(["-t", f"{dur_sec:.3f}"])
                slice_cmd.extend(
                    [
                        "-i",
                        str(current_video),
                        "-c:v",
                        "libx264",
                        "-preset",
                        "ultrafast",
                        "-pix_fmt",
                        "yuv420p",
                        "-c:a",
                        "aac",
                        str(sliced_path),
                    ]
                )
                self._run_checked(slice_cmd, "smart_edit_slice")
                current_video = sliced_path

            probe_before = self.ffprobe.inspect(current_video)
            before_ms = int(probe_before.get("duration_ms") or 0)
            has_audio = bool(probe_before.get("audio_codec"))
            silences_cut_count = 0

            # Step 2: Optional Jump-Cut Silence Removal (0 AI tokens)
            if trim_silence and has_audio and before_ms > 1000:
                silences = self.detect_silences_ms(
                    current_video,
                    noise_db=silence_noise_db,
                    min_silence_sec=min_silence_sec,
                )
                intervals = solve_non_silent_intervals(
                    total_duration_ms=before_ms,
                    silence_ranges_ms=silences,
                )
                if len(intervals) > 1 or (len(intervals) == 1 and (intervals[0][1] - intervals[0][0]) < before_ms - 250):
                    silences_cut_count = len(silences)
                    seg_files: list[Path] = []
                    for idx, (st_ms, en_ms) in enumerate(intervals):
                        seg_p = work_dir / f"jc_seg_{idx:03d}.mp4"
                        seg_dur = max(0.15, (en_ms - st_ms) / 1000.0)
                        self._run_checked(
                            [
                                self.ffmpeg_bin,
                                "-y",
                                "-ss",
                                f"{st_ms / 1000.0:.3f}",
                                "-t",
                                f"{seg_dur:.3f}",
                                "-i",
                                str(current_video),
                                "-c:v",
                                "libx264",
                                "-preset",
                                "ultrafast",
                                "-pix_fmt",
                                "yuv420p",
                                "-r",
                                "30",
                                "-c:a",
                                "aac",
                                "-ar",
                                "48000",
                                "-ac",
                                "2",
                                str(seg_p),
                            ],
                            "smart_edit_jumpcut_seg",
                        )
                        seg_files.append(seg_p)

                    concat_txt = work_dir / "jc_concat.txt"
                    concat_txt.write_text(
                        "\n".join(f"file '{p.name}'" for p in seg_files) + "\n",
                        encoding="utf-8",
                    )
                    jc_out = work_dir / "step2_jumpcut.mp4"
                    self._run_checked(
                        [
                            self.ffmpeg_bin,
                            "-y",
                            "-f",
                            "concat",
                            "-safe",
                            "0",
                            "-i",
                            str(concat_txt),
                            "-c",
                            "copy",
                            str(jc_out),
                        ],
                        "smart_edit_jumpcut_concat",
                    )
                    current_video = jc_out

            # Ensure an audible stereo track exists if source video was silent B-roll
            probe_mid = self.ffprobe.inspect(current_video)
            mid_dur_sec = max(1.0, int(probe_mid.get("duration_ms") or 2000) / 1000.0)
            mid_has_audio = bool(probe_mid.get("audio_codec"))

            # Step 3: 1080x1920 Reframing (blur_canvas_16x9 | split_top_bottom | center_crop) + Karaoke ASS + -14 LUFS
            ass_filter_suffix = ""
            if subtitle_cues:
                ass_path = work_dir / "smart_captions.ass"
                write_shorts_ass_subtitles(subtitle_cues, ass_path, karaoke_highlight=True)
                ass_filter_suffix = ",subtitles=filename=smart_captions.ass"

            final_out = work_dir / "final_smart_short.mp4"
            cmd: list[str] = [self.ffmpeg_bin, "-y", "-i", str(current_video.resolve())]

            if layout_mode == "split_top_bottom" and secondary_broll_path is not None:
                is_img_sec = secondary_broll_path.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
                if is_img_sec:
                    cmd.extend(["-loop", "1", "-t", f"{mid_dur_sec:.3f}", "-i", str(secondary_broll_path.resolve())])
                else:
                    cmd.extend(["-stream_loop", "-1", "-t", f"{mid_dur_sec:.3f}", "-i", str(secondary_broll_path.resolve())])
                v_chain = (
                    "[0:v]scale=1080:960:force_original_aspect_ratio=increase,crop=1080:960,setsar=1[top];"
                    "[1:v]scale=1080:960:force_original_aspect_ratio=increase,crop=1080:960,setsar=1[bot];"
                    f"[top][bot]vstack=inputs=2,fps=30,format=yuv420p{ass_filter_suffix}[vout]"
                )
            elif layout_mode == "blur_canvas_16x9":
                v_chain = (
                    "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=20:4,setsar=1[bg];"
                    "[0:v]scale=1080:-2,setsar=1[fg];"
                    f"[bg][fg]overlay=(W-w)/2:(H-h)/2,fps=30,format=yuv420p{ass_filter_suffix}[vout]"
                )
            else:
                v_chain = (
                    f"[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30,format=yuv420p{ass_filter_suffix}[vout]"
                )

            if not mid_has_audio:
                cmd.extend(["-f", "lavfi", "-t", f"{mid_dur_sec:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"])
                audio_in_idx = 2 if (layout_mode == "split_top_bottom" and secondary_broll_path is not None) else 1
                a_chain = f"[{audio_in_idx}:a]aresample=48000[aout]"
            elif normalize_lufs:
                a_chain = "[0:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]"
            else:
                a_chain = "[0:a]aresample=48000[aout]"

            cmd.extend(
                [
                    "-filter_complex",
                    f"{v_chain};{a_chain}",
                    "-map",
                    "[vout]",
                    "-map",
                    "[aout]",
                    "-t",
                    f"{mid_dur_sec:.3f}",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "23",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "192k",
                    "-movflags",
                    "+faststart",
                    str(final_out.resolve()),
                ]
            )
            self._run_checked(cmd, "smart_edit_final_compose", cwd=work_dir)
            after_probe = self.ffprobe.inspect(final_out)
            stats = {
                "input_duration_ms": before_ms,
                "output_duration_ms": int(after_probe.get("duration_ms") or 0),
                "silences_removed_count": silences_cut_count,
            }
            return final_out.read_bytes(), stats
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    def _run_checked(self, cmd: list[str], stage: str, cwd: Path | None = None) -> None:
        safe_env = {
            "PATH": os.environ.get("PATH", ""),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
            "TEMP": os.environ.get("TEMP", ""),
            "TMP": os.environ.get("TMP", ""),
        }
        res = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            env=safe_env,
            capture_output=True,
            text=True,
            timeout=self.timeout_seconds,
            shell=False,
            check=False,
        )
        if res.returncode != 0:
            tail = (res.stderr or "")[-400:]
            raise DomainError("ffmpeg_smart_edit_failed", f"FFmpeg failed at {stage}: {tail}", retryable=False)
