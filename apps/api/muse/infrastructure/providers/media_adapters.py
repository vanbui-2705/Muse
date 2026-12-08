from __future__ import annotations

import base64
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Literal, Protocol

import httpx

from muse.domains.common import ProviderCallError, new_id
from muse.infrastructure.media.ffmpeg_tools import synthesize_fixture_png_1080x1920, synthesize_fixture_wav_speech
from muse.infrastructure.providers.llm_adapters import UsageMetric
from muse.infrastructure.secrets.secret_store import SecretStoreService

ImageBackendKind = Literal["fake", "meta", "openai", "gemini"]
TtsBackendKind = Literal["fake", "windows_sapi", "google_cloud_tts", "openai_tts"]


class MediaSynthesisPort(Protocol):
    def generate_scene_image(
        self,
        *,
        scene_sequence: int,
        prompt: str,
        model_id: str = "muse-image-1.0",
    ) -> tuple[bytes, str, UsageMetric]: ...

    def synthesize_scene_tts(
        self,
        *,
        scene_sequence: int,
        spoken_text: str,
        language: str = "vi",
    ) -> tuple[bytes, str, UsageMetric]: ...


class FakeMediaSynthesisAdapter:
    """Offline deterministic 1080x1920 PNG + 24kHz WAV synthesizer (zero network/paid API)."""

    def __init__(self, *, simulated_image_cost_minor: int = 1, simulated_tts_cost_minor: int = 0) -> None:
        self.simulated_image_cost_minor = simulated_image_cost_minor
        self.simulated_tts_cost_minor = simulated_tts_cost_minor

    def generate_scene_image(
        self,
        *,
        scene_sequence: int,
        prompt: str,
        model_id: str = "muse-image-1.0",
    ) -> tuple[bytes, str, UsageMetric]:
        png_bytes = synthesize_fixture_png_1080x1920(scene_sequence)
        metric = UsageMetric(
            provider_call_id=new_id("imgcall"),
            provider="fake",
            model=f"fake-{model_id}",
            input_tokens=len(prompt.split()),
            output_tokens=0,
            estimated_cost_minor=self.simulated_image_cost_minor,
        )
        return png_bytes, "image/png", metric

    def synthesize_scene_tts(
        self,
        *,
        scene_sequence: int,
        spoken_text: str,
        language: str = "vi",
    ) -> tuple[bytes, str, UsageMetric]:
        wav_bytes = synthesize_fixture_wav_speech(spoken_text)
        metric = UsageMetric(
            provider_call_id=new_id("ttscall"),
            provider="fake",
            model=f"fake-tts-{language}",
            input_tokens=len(spoken_text),
            output_tokens=0,
            estimated_cost_minor=self.simulated_tts_cost_minor,
        )
        return wav_bytes, "audio/wav", metric


class GoogleCloudTtsAdapter:
    """Official Google Cloud Text-to-Speech REST v1 adapter (vi-VN-Neural2-D / vi-VN-Wavenet-C -> 24kHz LINEAR16 WAV)."""

    def __init__(
        self,
        secret_store: SecretStoreService,
        *,
        voice_name: str = "vi-VN-Neural2-D",
        endpoint: str = "https://texttospeech.googleapis.com/v1/text:synthesize",
        timeout_seconds: float = 30.0,
        http_transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._secrets = secret_store
        self.voice_name = voice_name
        self.endpoint = endpoint
        self.timeout_seconds = timeout_seconds
        self.transport = http_transport

    def synthesize(self, *, spoken_text: str, language: str = "vi") -> tuple[bytes, str, UsageMetric]:
        api_key = self._secrets.get_secret("tts")
        if not api_key:
            raise ProviderCallError("auth", "TTS credential ('tts') is required for Google Cloud Text-to-Speech.")

        lang_code = "vi-VN" if language.lower().startswith("vi") else language
        try:
            with httpx.Client(timeout=self.timeout_seconds, transport=self.transport) as client:
                resp = client.post(
                    self.endpoint,
                    headers={"X-Goog-Api-Key": api_key, "Content-Type": "application/json"},
                    json={
                        "input": {"text": spoken_text},
                        "voice": {"languageCode": lang_code, "name": self.voice_name},
                        "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": 24000},
                    },
                )
        except httpx.TimeoutException as exc:
            raise ProviderCallError("timeout", "Google Cloud TTS request timed out.") from exc
        except httpx.RequestError as exc:
            raise ProviderCallError("unavailable", f"Google Cloud TTS network error: {type(exc).__name__}") from exc

        if resp.status_code in (401, 403):
            raise ProviderCallError("auth", f"Google Cloud TTS rejected credentials (HTTP {resp.status_code}).")
        if resp.status_code == 429:
            raise ProviderCallError("rate_limited", "Google Cloud TTS rate limited (HTTP 429).")
        if resp.status_code >= 500:
            raise ProviderCallError("unavailable", f"Google Cloud TTS server error (HTTP {resp.status_code}).")
        if resp.status_code >= 400:
            raise ProviderCallError("invalid_output", f"Google Cloud TTS bad request (HTTP {resp.status_code}).")

        try:
            audio_b64 = resp.json()["audioContent"]
            wav_bytes = base64.b64decode(audio_b64)
        except Exception as exc:
            raise ProviderCallError("invalid_output", "Google Cloud TTS response missing audioContent.") from exc

        if not wav_bytes.startswith(b"RIFF"):
            raise ProviderCallError("invalid_output", "Google Cloud TTS did not return a valid RIFF WAV stream.")

        char_count = len(spoken_text)
        # Neural2 ~$16 / 1M chars -> ~1.6 minor units per 1,000 chars; minimum 1 minor unit when billed
        est_minor = max(1, round((char_count / 1_000_000) * 1600))
        metric = UsageMetric(
            provider_call_id=new_id("gtts"),
            provider="tts",
            model=self.voice_name,
            input_tokens=char_count,
            output_tokens=0,
            estimated_cost_minor=est_minor,
        )
        return wav_bytes, "audio/wav", metric


class OpenAiCompatibleTtsAdapter:
    """Official OpenAI-compatible /v1/audio/speech WAV TTS adapter."""

    def __init__(
        self,
        secret_store: SecretStoreService,
        *,
        base_url: str = "https://api.openai.com/v1",
        model_id: str = "tts-1",
        voice_name: str = "alloy",
        timeout_seconds: float = 30.0,
        http_transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._secrets = secret_store
        self.base_url = base_url.rstrip("/")
        self.model_id = model_id
        self.voice_name = voice_name
        self.timeout_seconds = timeout_seconds
        self.transport = http_transport

    def synthesize(self, *, spoken_text: str) -> tuple[bytes, str, UsageMetric]:
        api_key = self._secrets.get_secret("tts")
        if not api_key:
            raise ProviderCallError("auth", "TTS credential ('tts') is required for OpenAI-compatible TTS.")

        try:
            with httpx.Client(timeout=self.timeout_seconds, transport=self.transport) as client:
                resp = client.post(
                    f"{self.base_url}/audio/speech",
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json={
                        "model": self.model_id,
                        "voice": self.voice_name,
                        "input": spoken_text,
                        "response_format": "wav",
                    },
                )
        except httpx.TimeoutException as exc:
            raise ProviderCallError("timeout", "OpenAI TTS request timed out.") from exc
        except httpx.RequestError as exc:
            raise ProviderCallError("unavailable", f"OpenAI TTS network error: {type(exc).__name__}") from exc

        if resp.status_code in (401, 403):
            raise ProviderCallError("auth", f"OpenAI TTS rejected credentials (HTTP {resp.status_code}).")
        if resp.status_code == 429:
            raise ProviderCallError("rate_limited", "OpenAI TTS rate limited (HTTP 429).")
        if resp.status_code >= 500:
            raise ProviderCallError("unavailable", f"OpenAI TTS server error (HTTP {resp.status_code}).")
        if resp.status_code >= 400:
            raise ProviderCallError("invalid_output", f"OpenAI TTS bad request (HTTP {resp.status_code}).")

        wav_bytes = resp.content
        if not wav_bytes.startswith(b"RIFF"):
            raise ProviderCallError("invalid_output", "OpenAI TTS did not return a valid RIFF WAV stream.")

        char_count = len(spoken_text)
        est_minor = max(1, round((char_count / 1_000_000) * 1500))
        metric = UsageMetric(
            provider_call_id=new_id("oai_tts"),
            provider="tts",
            model=self.model_id,
            input_tokens=char_count,
            output_tokens=0,
            estimated_cost_minor=est_minor,
        )
        return wav_bytes, "audio/wav", metric


class WindowsSapiTtsAdapter:
    """Offline Windows SAPI5 (.NET System.Speech) local speech synthesizer (0 USD, shell=False, staged UTF-8 file)."""

    def synthesize(self, *, spoken_text: str) -> tuple[bytes, str, UsageMetric]:
        if sys.platform != "win32":
            wav_bytes = synthesize_fixture_wav_speech(spoken_text)
        else:
            with tempfile.TemporaryDirectory(prefix="muse_sapi_") as tmp:
                in_txt = Path(tmp) / "input.txt"
                out_wav = Path(tmp) / "output.wav"
                in_txt.write_text(spoken_text, encoding="utf-8")
                ps_script = (
                    "Add-Type -AssemblyName System.Speech; "
                    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                    "$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(24000, "
                    "[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, "
                    "[System.Speech.AudioFormat.AudioChannel]::Mono); "
                    "$txt = [System.IO.File]::ReadAllText($args[0], [System.Text.Encoding]::UTF8); "
                    "$s.SetOutputToWaveFile($args[1], $fmt); "
                    "$s.Speak($txt); "
                    "$s.Dispose();"
                )
                res = subprocess.run(
                    [
                        "powershell.exe",
                        "-NoProfile",
                        "-NonInteractive",
                        "-Command",
                        ps_script,
                        str(in_txt),
                        str(out_wav),
                    ],
                    capture_output=True,
                    timeout=25.0,
                    shell=False,
                    check=False,
                )
                if res.returncode != 0 or not out_wav.exists() or out_wav.stat().st_size == 0:
                    wav_bytes = synthesize_fixture_wav_speech(spoken_text)
                else:
                    wav_bytes = out_wav.read_bytes()

        metric = UsageMetric(
            provider_call_id=new_id("sapi_tts"),
            provider="local_sapi",
            model="windows-sapi5",
            input_tokens=len(spoken_text),
            output_tokens=0,
            estimated_cost_minor=0,
        )
        return wav_bytes, "audio/wav", metric


def _detect_valid_image_mime(img_bytes: bytes) -> str:
    """Verifies PNG or JPEG magic bytes before trusting provider output (SPEC_12 / AC-S12-01)."""
    if img_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if img_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    raise ProviderCallError("invalid_output", "Image provider payload lacked valid PNG/JPEG magic bytes.")


class OpenAiCompatibleImageAdapter:
    """Official OpenAI DALL-E / Google Gemini Imagen OpenAI-compatible /images/generations adapter (SPEC_12)."""

    def __init__(
        self,
        secret_store: SecretStoreService,
        *,
        base_url: str = "https://api.openai.com/v1",
        provider_label: Literal["openai", "gemini"] = "openai",
        default_model: str = "gpt-image-1",
        timeout_seconds: float = 45.0,
        http_transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._secrets = secret_store
        self.base_url = base_url.rstrip("/")
        self.provider_label = provider_label
        self.default_model = default_model
        self.timeout_seconds = timeout_seconds
        self.transport = http_transport

    def generate(self, *, prompt: str, model_id: str | None = None) -> tuple[bytes, str, UsageMetric]:
        api_key = self._secrets.get_secret("meta")
        if not api_key:
            raise ProviderCallError("auth", f"{self.provider_label} image generation credential is not configured.")

        chosen_model = (
            self.default_model
            if not model_id or model_id.startswith("muse-image")
            else model_id
        )
        try:
            with httpx.Client(timeout=self.timeout_seconds, transport=self.transport) as client:
                resp = client.post(
                    f"{self.base_url}/images/generations",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": chosen_model,
                        "prompt": prompt,
                        "size": "1024x1792",
                        "response_format": "b64_json",
                        "n": 1,
                    },
                )
        except httpx.TimeoutException as exc:
            raise ProviderCallError("timeout", f"{self.provider_label} image generation timed out.") from exc
        except httpx.RequestError as exc:
            raise ProviderCallError("unavailable", f"{self.provider_label} image network error: {type(exc).__name__}") from exc

        if resp.status_code in (401, 403):
            raise ProviderCallError("auth", f"{self.provider_label} image API rejected credentials (HTTP {resp.status_code}).")
        if resp.status_code == 429:
            raise ProviderCallError("rate_limited", f"{self.provider_label} image API rate limited (HTTP 429).")
        if resp.status_code >= 500:
            raise ProviderCallError("unavailable", f"{self.provider_label} image API server error (HTTP {resp.status_code}).")
        if resp.status_code >= 400:
            raise ProviderCallError("invalid_output", f"{self.provider_label} image API bad request (HTTP {resp.status_code}).")

        try:
            b64_str = resp.json()["data"][0]["b64_json"]
            img_bytes = base64.b64decode(b64_str)
        except Exception as exc:
            raise ProviderCallError("invalid_output", f"{self.provider_label} image API missing valid b64_json.") from exc

        mime = _detect_valid_image_mime(img_bytes)
        metric = UsageMetric(
            provider_call_id=new_id("imgcall"),
            provider=self.provider_label,
            model=chosen_model,
            input_tokens=len(prompt.split()),
            output_tokens=1,
            estimated_cost_minor=4,
        )
        return img_bytes, mime, metric


class MetaImageAndConfigurableTtsAdapter:
    """Combines configurable Image backend (fake | meta | openai | gemini) and TTS backend (fake | windows_sapi | google_cloud_tts | openai_tts)."""

    def __init__(
        self,
        secret_store: SecretStoreService,
        *,
        image_backend: ImageBackendKind = "fake",
        tts_backend: TtsBackendKind = "fake",
        meta_base_url: str = "https://api.meta.ai/v1",
        openai_image_base_url: str = "https://api.openai.com/v1",
        gemini_image_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai",
        tts_voice_name: str = "vi-VN-Neural2-D",
        openai_tts_base_url: str = "https://api.openai.com/v1",
        runtime_getter: object | None = None,
        timeout_seconds: float = 45.0,
        http_transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._secrets = secret_store
        self._default_image_backend: ImageBackendKind = image_backend
        self._default_tts_backend: TtsBackendKind = tts_backend
        self._default_tts_voice = tts_voice_name
        self._runtime_getter = runtime_getter
        self._base_url = meta_base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._transport = http_transport
        self._fake = FakeMediaSynthesisAdapter()
        self._openai_img = OpenAiCompatibleImageAdapter(
            secret_store,
            base_url=openai_image_base_url,
            provider_label="openai",
            default_model="gpt-image-1",
            timeout_seconds=timeout_seconds,
            http_transport=http_transport,
        )
        self._gemini_img = OpenAiCompatibleImageAdapter(
            secret_store,
            base_url=gemini_image_base_url,
            provider_label="gemini",
            default_model="imagen-3.0-generate-002",
            timeout_seconds=timeout_seconds,
            http_transport=http_transport,
        )
        self._google_tts = GoogleCloudTtsAdapter(
            secret_store,
            voice_name=tts_voice_name,
            timeout_seconds=timeout_seconds,
            http_transport=http_transport,
        )
        self._openai_tts = OpenAiCompatibleTtsAdapter(
            secret_store,
            base_url=openai_tts_base_url,
            timeout_seconds=timeout_seconds,
            http_transport=http_transport,
        )
        self._sapi_tts = WindowsSapiTtsAdapter()

    @property
    def image_backend(self) -> ImageBackendKind:
        if callable(self._runtime_getter):
            rt = self._runtime_getter()
            return rt.get("image_backend") or self._default_image_backend
        return self._default_image_backend

    @property
    def tts_backend(self) -> TtsBackendKind:
        if callable(self._runtime_getter):
            rt = self._runtime_getter()
            return rt.get("tts_backend") or self._default_tts_backend
        return self._default_tts_backend

    def generate_scene_image(
        self,
        *,
        scene_sequence: int,
        prompt: str,
        model_id: str = "muse-image-1.0",
    ) -> tuple[bytes, str, UsageMetric]:
        if self.image_backend == "fake":
            return self._fake.generate_scene_image(scene_sequence=scene_sequence, prompt=prompt, model_id=model_id)
        if self.image_backend == "openai":
            return self._openai_img.generate(prompt=prompt, model_id=model_id)
        if self.image_backend == "gemini":
            return self._gemini_img.generate(prompt=prompt, model_id=model_id)

        api_key = self._secrets.get_secret("meta")
        if not api_key:
            raise ProviderCallError("auth", "Meta Model API credential is required for Muse Image.")

        try:
            with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                resp = client.post(
                    f"{self._base_url}/images/generations",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                        "X-Meta-Data-Mode": "standard",
                    },
                    json={
                        "model": model_id,
                        "prompt": prompt,
                        "size": "1024x1792",
                        "response_format": "b64_json",
                        "n": 1,
                    },
                )
        except httpx.TimeoutException as exc:
            raise ProviderCallError("timeout", "Muse Image generation timed out.") from exc
        except httpx.RequestError as exc:
            raise ProviderCallError("unavailable", f"Muse Image network error: {type(exc).__name__}") from exc

        if resp.status_code in (401, 403):
            raise ProviderCallError("auth", f"Muse Image rejected credentials (HTTP {resp.status_code}).")
        if resp.status_code == 429:
            raise ProviderCallError("rate_limited", "Muse Image rate limited (HTTP 429).")
        if resp.status_code >= 500:
            raise ProviderCallError("unavailable", f"Muse Image temporary failure (HTTP {resp.status_code}).")
        if resp.status_code >= 400:
            raise ProviderCallError("invalid_output", f"Muse Image bad request (HTTP {resp.status_code}).")

        try:
            b64_str = resp.json()["data"][0]["b64_json"]
            img_bytes = base64.b64decode(b64_str)
        except Exception as exc:
            raise ProviderCallError("invalid_output", "Muse Image response missing valid b64_json image.") from exc

        metric = UsageMetric(
            provider_call_id=new_id("imgcall"),
            provider="meta",
            model=model_id,
            input_tokens=len(prompt.split()),
            output_tokens=1,
            estimated_cost_minor=1,
        )
        return img_bytes, "image/png", metric

    def synthesize_scene_tts(
        self,
        *,
        scene_sequence: int,
        spoken_text: str,
        language: str = "vi",
    ) -> tuple[bytes, str, UsageMetric]:
        voice_override = ""
        if callable(self._runtime_getter):
            voice_override = str(self._runtime_getter().get("tts_voice_name") or "").strip()
        if self.tts_backend == "google_cloud_tts":
            self._google_tts.voice_name = voice_override or self._default_tts_voice or "vi-VN-Neural2-D"
            return self._google_tts.synthesize(spoken_text=spoken_text, language=language)
        if self.tts_backend == "openai_tts":
            if voice_override and not voice_override.startswith("vi-VN"):
                self._openai_tts.voice_name = voice_override
            return self._openai_tts.synthesize(spoken_text=spoken_text)
        if self.tts_backend == "windows_sapi":
            return self._sapi_tts.synthesize(spoken_text=spoken_text)
        return self._fake.synthesize_scene_tts(
            scene_sequence=scene_sequence,
            spoken_text=spoken_text,
            language=language,
        )


# Backward-compatible alias
MetaImageAndLocalTtsAdapter = MetaImageAndConfigurableTtsAdapter
