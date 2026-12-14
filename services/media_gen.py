"""Kizora AI Media Engine: high-quality keyless image (FLUX.1-schnell) & video (LTX-Video) generation without Pollinations banners."""

import json
import httpx

_MEDIA_HTTP = httpx.Client(
    timeout=45.0,
    follow_redirects=True,
    limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
)

FLUX_SPACE_URL = "https://black-forest-labs-flux-1-schnell.hf.space"
LTX_VIDEO_SPACE_URL = "https://lightricks-ltx-video-distilled.hf.space"


def _call_gradio_sse(base_url: str, endpoint: str, data: list, timeout: float = 40.0) -> list | None:
    try:
        sub = _MEDIA_HTTP.post(
            f"{base_url}/gradio_api/call/{endpoint.lstrip('/')}",
            json={"data": data},
            timeout=12.0,
        )
        if sub.status_code != 200:
            return None
        eid = (sub.json() or {}).get("event_id")
        if not eid:
            return None
        current_event = ""
        with _MEDIA_HTTP.stream("GET", f"{base_url}/gradio_api/call/{endpoint.lstrip('/')}/{eid}", timeout=timeout) as resp:
            for line in resp.iter_lines():
                if not line:
                    continue
                if line.startswith("event:"):
                    current_event = line.split(":", 1)[1].strip()
                elif line.startswith("data:") and current_event == "complete":
                    payload = line.split(":", 1)[1].strip()
                    return json.loads(payload)
                elif current_event == "error":
                    return None
    except Exception:
        return None
    return None


def generate_image_flux(prompt: str, width: int = 1024, height: int = 1024, download_bytes: bool = True) -> dict:
    """Generate a crisp AI image via HuggingFace FLUX.1-schnell (zero watermarks or Pollinations banners)."""
    clean_prompt = (prompt or "").strip()[:500]
    if not clean_prompt:
        return {"status": "error", "message": "Image prompt cannot be empty."}

    w = max(256, min(1024, int(width or 1024)))
    h = max(256, min(1024, int(height or 1024)))
    res = _call_gradio_sse(
        FLUX_SPACE_URL,
        "infer",
        [clean_prompt, 0, True, w, h, 4],
        timeout=35.0,
    )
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
                dl = _MEDIA_HTTP.get(img_url, timeout=12.0)
                if dl.status_code == 200 and len(dl.content) > 1000:
                    out["bytes"] = dl.content
            except Exception:
                pass
        return out

    return {"status": "error", "message": "Image generator is momentarily busy. Please try again in a few seconds."}


def generate_video_ltx(prompt: str, duration_sec: int = 2, download_bytes: bool = True) -> dict:
    """Generate an AI MP4 video clip via HuggingFace LTX-Video-Distilled."""
    clean_prompt = (prompt or "").strip()[:500]
    if not clean_prompt:
        return {"status": "error", "message": "Video prompt cannot be empty."}

    dur = max(1, min(4, int(duration_sec or 2)))
    payload = [
        clean_prompt,
        "worst quality, inconsistent motion, blurry, jittery, distorted",
        None,
        None,
        512,
        704,
        "text-to-video",
        dur,
        9,
        42,
        True,
        1,
        True,
    ]
    res = _call_gradio_sse(LTX_VIDEO_SPACE_URL, "text_to_video", payload, timeout=50.0)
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
                    dl = _MEDIA_HTTP.get(v_url, timeout=18.0)
                    if dl.status_code == 200 and len(dl.content) > 4000:
                        out["bytes"] = dl.content
                except Exception:
                    pass
            return out

    return {"status": "error", "message": "Video generator is momentarily busy. Please retry in a few seconds."}
