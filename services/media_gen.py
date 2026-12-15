"""Kizora AI Media Engine: high-quality keyless image (FLUX.1-schnell) & video (LTX-Video) generation without Pollinations banners."""

import json
import httpx

import config

_MEDIA_HTTP = httpx.Client(
    timeout=45.0,
    follow_redirects=True,
    limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
)

FLUX_SPACE_URL = "https://black-forest-labs-flux-1-schnell.hf.space"
LTX_VIDEO_SPACE_URL = "https://lightricks-ltx-video-distilled.hf.space"


def _hf_headers() -> dict[str, str]:
    token = str(config.HF_TOKEN or "").strip()
    if not token:
        raise RuntimeError(
            "Image/video generation needs an HF_TOKEN because Hugging Face ZeroGPU no longer allows anonymous runs."
        )
    return {"X-HF-Authorization": f"Bearer {token}"}


def _call_gradio_sse(base_url: str, endpoint: str, data: list, timeout: float = 40.0) -> list:
    headers = _hf_headers()
    route = endpoint.lstrip("/")
    try:
        sub = _MEDIA_HTTP.post(
            f"{base_url}/gradio_api/call/{route}",
            json={"data": data},
            headers=headers,
            timeout=12.0,
        )
        if sub.status_code != 200:
            raise RuntimeError(f"Hugging Face returned HTTP {sub.status_code}: {sub.text[:240]}")
        eid = (sub.json() or {}).get("event_id")
        if not eid:
            raise RuntimeError("Hugging Face did not return a generation job ID.")
        current_event = ""
        with _MEDIA_HTTP.stream(
            "GET",
            f"{base_url}/gradio_api/call/{route}/{eid}",
            headers=headers,
            timeout=timeout,
        ) as resp:
            if resp.status_code != 200:
                raise RuntimeError(f"Hugging Face result stream returned HTTP {resp.status_code}.")
            for line in resp.iter_lines():
                if not line:
                    continue
                if line.startswith("event:"):
                    current_event = line.split(":", 1)[1].strip()
                elif line.startswith("data:") and current_event == "complete":
                    return json.loads(line.split(":", 1)[1].strip())
                elif line.startswith("data:") and current_event == "error":
                    raise RuntimeError(f"Hugging Face generation failed: {line.split(':', 1)[1].strip()[:240]}")
        raise RuntimeError("Hugging Face closed the stream without a completed result.")
    except httpx.TimeoutException as exc:
        raise RuntimeError("Hugging Face generation timed out. Please try again.") from exc
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Could not reach Hugging Face: {exc}") from exc
    except (ValueError, KeyError) as exc:
        raise RuntimeError("Hugging Face returned an invalid generation response.") from exc


def _download_result(url: str, minimum_bytes: int, kind: str) -> bytes:
    try:
        result = _MEDIA_HTTP.get(url, headers=_hf_headers(), timeout=20.0)
    except httpx.TimeoutException as exc:
        raise RuntimeError(f"Timed out downloading the generated {kind}.") from exc
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Could not download the generated {kind}: {exc}") from exc
    if result.status_code != 200 or len(result.content) < minimum_bytes:
        raise RuntimeError(f"Hugging Face returned an unavailable {kind} file (HTTP {result.status_code}).")
    return result.content


def _upload_gradio_file(base_url: str, data: bytes, filename: str) -> str:
    headers = _hf_headers()
    try:
        response = _MEDIA_HTTP.post(
            f"{base_url}/gradio_api/upload",
            files={"files": (filename, data, "image/jpeg")},
            headers=headers,
            timeout=30.0,
        )
    except httpx.TimeoutException as exc:
        raise RuntimeError("Timed out uploading the source photo to the video model.") from exc
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Could not upload the source photo: {exc}") from exc
    if response.status_code != 200:
        raise RuntimeError(f"Hugging Face photo upload failed (HTTP {response.status_code}).")
    try:
        result = response.json()
    except ValueError as exc:
        raise RuntimeError("Hugging Face returned an invalid photo upload response.") from exc
    path = (result[0] if isinstance(result, list) and result else result.get("path") if isinstance(result, dict) else "")
    if not isinstance(path, str) or not path:
        raise RuntimeError("Hugging Face did not return a usable uploaded photo path.")
    return path


def generate_image_flux(prompt: str, width: int = 1024, height: int = 1024, download_bytes: bool = True) -> dict:
    """Generate a crisp AI image via HuggingFace FLUX.1-schnell (zero watermarks or Pollinations banners)."""
    clean_prompt = (prompt or "").strip()[:500]
    if not clean_prompt:
        return {"status": "error", "message": "Image prompt cannot be empty."}

    w = max(256, min(1024, int(width or 1024)))
    h = max(256, min(1024, int(height or 1024)))
    try:
        res = _call_gradio_sse(
            FLUX_SPACE_URL,
            "infer",
            [clean_prompt, 0, True, w, h, 4],
            timeout=90.0,
        )
    except RuntimeError as exc:
        return {"status": "error", "message": str(exc)}
    if res and isinstance(res[0], dict) and res[0].get("url"):
        img_url = res[0]["url"]
        out: dict = {
            "status": "success",
            "image_url": img_url,
            "provider": "flux-1-schnell",
            "filename": "kizora_image.webp",
        }
        if download_bytes:
            try:
                out["bytes"] = _download_result(img_url, 1000, "image")
            except RuntimeError as exc:
                return {"status": "error", "message": str(exc)}
        return out

    return {"status": "error", "message": "The image model returned no image. Check the prompt and retry."}


def generate_video_ltx(
    prompt: str,
    duration_sec: int = 2,
    download_bytes: bool = True,
    image_bytes: bytes | None = None,
) -> dict:
    """Generate an AI MP4 video clip via HuggingFace LTX-Video-Distilled."""
    clean_prompt = (prompt or "").strip()[:500]
    if not clean_prompt:
        return {"status": "error", "message": "Video prompt cannot be empty."}

    dur = max(1, min(4, int(duration_sec or 2)))
    uploaded_image = None
    mode = "text-to-video"
    if image_bytes:
        try:
            uploaded_image = _upload_gradio_file(LTX_VIDEO_SPACE_URL, image_bytes, "kizora_source.jpg")
        except RuntimeError as exc:
            return {"status": "error", "message": str(exc)}
        mode = "image-to-video"
    payload = [
        clean_prompt,
        "worst quality, inconsistent motion, blurry, jittery, distorted",
        uploaded_image,
        None,
        512,
        704,
        mode,
        dur,
        9,
        42,
        True,
        1,
        True,
    ]
    try:
        res = _call_gradio_sse(LTX_VIDEO_SPACE_URL, "text_to_video", payload, timeout=150.0)
    except RuntimeError as exc:
        return {"status": "error", "message": str(exc)}
    if res and isinstance(res[0], dict):
        v_obj = res[0].get("video") if isinstance(res[0].get("video"), dict) else res[0]
        v_url = (v_obj or {}).get("url")
        if v_url:
            out: dict = {
                "status": "success",
                "video_url": v_url,
                "provider": "ltx-video-distilled",
                "filename": "kizora_video.mp4",
            }
            if download_bytes:
                try:
                    out["bytes"] = _download_result(v_url, 4000, "video")
                except RuntimeError as exc:
                    return {"status": "error", "message": str(exc)}
            return out

    return {"status": "error", "message": "The video model returned no clip. Check the prompt and retry."}
