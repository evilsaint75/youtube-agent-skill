"""Create a self-contained local HTML contact sheet for human scene review."""
from __future__ import annotations

import html
import json
from pathlib import Path, PureWindowsPath
from typing import Any
from urllib.parse import quote


class SceneReviewError(ValueError):
    """Invalid scene review request or unsafe output path."""


def create_scene_review_sheet(
    project_path: str | Path,
    output_path: str = "scene-review.html",
) -> dict[str, Any]:
    """Write a local, responsive image contact sheet; never approves or edits assets."""
    manifest_path = Path(project_path).expanduser().resolve()
    try:
        project = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SceneReviewError(f"Cannot read project manifest: {exc}") from exc
    if not isinstance(project, dict) or not isinstance(project.get("scenes"), list):
        raise SceneReviewError("Project manifest must contain a scenes array")
    scenes = project["scenes"]
    if not scenes:
        raise SceneReviewError("Project has no scenes to review")
    if len(scenes) > 100:
        raise SceneReviewError("Review sheets are limited to 100 scenes")
    root = manifest_path.parent
    relative_output = Path(output_path)
    windows_output = PureWindowsPath(str(output_path))
    if (
        relative_output.is_absolute()
        or windows_output.is_absolute()
        or windows_output.drive
        or not str(output_path).strip()
        or ".." in relative_output.parts
        or ".." in windows_output.parts
    ):
        raise SceneReviewError("output_path must be a relative path inside the project directory")
    output = (root / relative_output).resolve()
    if not output.is_relative_to(root) or output.suffix.lower() not in {".html", ".htm"}:
        raise SceneReviewError("output_path must be an HTML file inside the project directory")

    title = html.escape(str(project.get("title") or manifest_path.stem))
    aspect = html.escape(str(project.get("aspect_ratio") or "16:9"))
    cards: list[str] = []
    included = 0
    missing = 0
    for index, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            scene = {}
        raw_image = scene.get("image")
        image_path = (root / raw_image).resolve() if isinstance(raw_image, str) and raw_image.strip() else None
        image_ok = bool(image_path and image_path.is_relative_to(root) and image_path.is_file())
        if image_ok:
            relative_image = image_path.relative_to(root).as_posix()
            image_url = quote(relative_image, safe="/")
            link = f'<a class="preview" href="{html.escape(image_url, quote=True)}" target="_blank" rel="noopener"><img loading="lazy" src="{html.escape(image_url, quote=True)}" alt="Scene {index} preview"></a>'
            included += 1
        else:
            link = '<div class="missing">Image missing or path unsafe</div>'
            missing += 1
        duration = scene.get("duration_seconds")
        duration_text = f"{duration:g}s" if isinstance(duration, (int, float)) and not isinstance(duration, bool) else "duration not set"
        start = scene.get("start_seconds")
        end = scene.get("end_seconds")
        timing = ""
        if isinstance(start, (int, float)) and isinstance(end, (int, float)):
            timing = f'<span>{start:.2f}s – {end:.2f}s</span>'
        prompt = html.escape(str(scene.get("visual_prompt") or "No visual prompt recorded"))
        source = html.escape(str(scene.get("source_note") or "No source / rights note"))
        status = html.escape(str(scene.get("asset_status") or "operator supplied / unspecified"))
        cards.append(f"""
        <article class="scene">
          <div class="scene-head"><strong>Scene {index:02d}</strong><span>{html.escape(duration_text)}</span>{timing}</div>
          {link}
          <p class="status">{status}</p>
          <details><summary>Visual prompt and provenance notes</summary>
            <h3>Visual prompt</h3><p>{prompt}</p>
            <h3>Source / rights note</h3><p>{source}</p>
          </details>
          <p class="review">Human review: inspect image, prompt fit, factual context and rights.</p>
        </article>""")

    document = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self' file: data:; style-src 'unsafe-inline';">
<title>Scene review – {title}</title>
<style>
:root {{ color-scheme: light dark; font: 15px/1.5 system-ui, sans-serif; }}
body {{ margin: 0 auto; max-width: 1500px; padding: 24px; }}
header {{ margin-bottom: 24px; }}
h1 {{ margin: 0 0 6px; font-size: 1.7rem; }}
.summary {{ opacity: .75; }}
.grid {{ display: grid; grid-template-columns: repeat(auto-fill,minmax(280px,1fr)); gap: 16px; }}
.scene {{ border: 1px solid #8886; border-radius: 12px; padding: 12px; min-width: 0; }}
.scene-head {{ display:flex; flex-wrap:wrap; gap:12px; align-items:baseline; justify-content:space-between; }}
.preview {{ display:flex; margin-top:10px; height:190px; background:#8882; border-radius:8px; overflow:hidden; align-items:center; justify-content:center; }}
.preview img {{ width:100%; height:100%; object-fit:contain; }}
.missing {{ margin-top:10px; height:190px; display:grid; place-items:center; color:#b44; background:#8882; border-radius:8px; }}
.status {{ font-size:.82rem; opacity:.8; overflow-wrap:anywhere; }}
details {{ border-top:1px solid #8885; padding-top:8px; }}
summary {{ cursor:pointer; font-weight:600; }}
details p {{ overflow-wrap:anywhere; }}
.review {{ font-size:.82rem; font-weight:600; }}
footer {{ margin-top:28px; border-top:1px solid #8885; padding-top:14px; opacity:.8; }}
@media print {{ body {{ padding:0; }} .grid {{ grid-template-columns:repeat(2,1fr); }} .scene {{ break-inside:avoid; }} details {{ display:block; }} }}
</style>
</head>
<body>
<header>
<h1>Scene review: {title}</h1>
<div class="summary">{len(scenes)} scenes · {included} image files found · {missing} missing/unsafe · Project aspect ratio {aspect}</div>
<p>Local review sheet. Click an image to open its full-size asset. Review every image manually; this sheet does not approve assets or confirm rights.</p>
</header>
<main class="grid">{''.join(cards)}</main>
<footer>Generated locally by YouTube Agent 3.0. No external assets, analytics, scripts or network requests are included. Review model licences, source permissions and third-party rights separately.</footer>
</body>
</html>
"""
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(document, encoding="utf-8")
    return {
        "status": "created",
        "output": str(output),
        "scene_count": len(scenes),
        "images_found": included,
        "missing_or_unsafe": missing,
        "incremental_cost": 0,
        "external_requests": False,
        "approval_granted": False,
        "human_review_required": True,
    }
