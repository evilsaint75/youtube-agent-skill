"""Designed local thumbnail layouts using FFmpeg only.

Templates are deterministic and editable; no hosted model or API is used.
The operator can select a safe text region rather than relying on unreliable
automatic subject detection.
"""
from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

from youtube_agent.local_media import find_media_binary

STYLES = ("bold", "editorial", "cinematic", "minimal")
POSITIONS = ("bottom", "top", "left", "right", "auto")


def default_local_font() -> Path | None:
    """Find a bundled system font without downloading or calling a service."""
    if sys.platform == "win32":
        candidates = [
            Path("C:/Windows/Fonts/arialbd.ttf"),
            Path("C:/Windows/Fonts/Arial.ttf"),
            Path("C:/Windows/Fonts/calibrib.ttf"),
        ]
    elif sys.platform == "darwin":
        candidates = [
            Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
            Path("/System/Library/Fonts/Supplemental/Helvetica.ttc"),
        ]
    else:
        candidates = [
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"),
            Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
        ]
    return next((candidate for candidate in candidates if candidate.is_file()), None)


def _read_thumbnail_analysis_image(image_path: Path, cv2: Any) -> Any:
    """Read the same centred 16:9 crop used by the thumbnail renderer."""
    image = cv2.imread(str(image_path))
    if image is None:
        return None
    height, width = image.shape[:2]
    if height <= 0 or width <= 0:
        return None
    if width / height > 16.0 / 9.0:
        crop_width = max(1, round(height * 16.0 / 9.0))
        left = (width - crop_width) // 2
        image = image[:, left:left + crop_width]
    else:
        crop_height = max(1, round(width * 9.0 / 16.0))
        top = (height - crop_height) // 2
        image = image[top:top + crop_height, :]
    return cv2.resize(image, (64, 36), interpolation=cv2.INTER_AREA)


def detect_local_faces(image_path: Path) -> list[tuple[float, float, float, float]]:
    """Detect frontal and profile faces locally, including mirrored profiles."""
    try:
        import cv2
    except ImportError:
        return []
    cascade_dir = Path(cv2.data.haarcascades)
    image = _read_thumbnail_analysis_image(image_path, cv2)
    if image is None:
        return []
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    width = gray.shape[1]
    detections: list[tuple[float, float, float, float]] = []
    cascade_names = (
        "haarcascade_frontalface_default.xml",
        "haarcascade_profileface.xml",
    )
    for cascade_name in cascade_names:
        cascade_path = cascade_dir / cascade_name
        if not cascade_path.is_file():
            continue
        cascade = cv2.CascadeClassifier(str(cascade_path))
        if cascade.empty():
            continue
        for x, y, face_width, face_height in cascade.detectMultiScale(
            gray, scaleFactor=1.1, minNeighbors=5, minSize=(24, 24),
        ):
            detections.append((float(x), float(y), float(face_width), float(face_height)))
        if cascade_name == "haarcascade_profileface.xml":
            flipped = cv2.flip(gray, 1)
            for x, y, face_width, face_height in cascade.detectMultiScale(
                flipped, scaleFactor=1.1, minNeighbors=5, minSize=(24, 24),
            ):
                detections.append((
                    float(width - x - face_width), float(y),
                    float(face_width), float(face_height),
                ))

    # Suppress duplicate boxes from overlapping frontal/profile detections.
    unique: list[tuple[float, float, float, float]] = []
    for candidate in sorted(detections, key=lambda box: box[2] * box[3], reverse=True):
        x, y, box_width, box_height = candidate
        duplicate = False
        for other_x, other_y, other_width, other_height in unique:
            intersection_width = max(0.0, min(x + box_width, other_x + other_width) - max(x, other_x))
            intersection_height = max(0.0, min(y + box_height, other_y + other_height) - max(y, other_y))
            intersection = intersection_width * intersection_height
            union = box_width * box_height + other_width * other_height - intersection
            if union > 0 and intersection / union >= 0.35:
                duplicate = True
                break
        if not duplicate:
            unique.append(candidate)
    return unique


def score_local_visual_saliency(
    image_path: Path,
    regions: dict[str, tuple[int, int, int, int]],
) -> dict[str, float]:
    """Estimate visually prominent non-face areas using local OpenCV features.

    This lightweight heuristic combines local luminance/chroma contrast with
    saturation. It is not a semantic object detector; unavailable OpenCV yields
    zero scores so edge-density placement remains usable.
    """
    try:
        import cv2
        import numpy as np
    except ImportError:
        return {name: 0.0 for name in regions}
    small = _read_thumbnail_analysis_image(image_path, cv2)
    if small is None:
        return {name: 0.0 for name in regions}
    lab = cv2.cvtColor(small, cv2.COLOR_BGR2LAB).astype("float32")
    blurred = cv2.GaussianBlur(lab, (0, 0), sigmaX=5.0, sigmaY=5.0)
    contrast = np.linalg.norm(lab - blurred, axis=2)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    saturation = hsv[:, :, 1].astype("float32")
    contrast_scale = max(float(np.percentile(contrast, 95)), 1.0)
    prominence = 0.7 * np.clip(contrast / contrast_scale, 0.0, 1.0)
    prominence += 0.3 * (saturation / 255.0)
    return {
        name: float(np.mean(prominence[y0:y1, x0:x1]))
        for name, (y0, y1, x0, x1) in regions.items()
    }


def choose_low_complexity_position(
    image_path: Path,
    ffmpeg: str,
) -> tuple[str, dict[str, float], dict[str, Any]]:
    """Choose a low-edge region and strongly avoid detected face locations."""
    command = [
        ffmpeg, "-v", "error", "-i", str(image_path), "-frames:v", "1",
        "-vf", "scale=64:36:force_original_aspect_ratio=increase:flags=area,crop=64:36,edgedetect=low=0.08:high=0.2,format=gray",
        "-f", "rawvideo", "pipe:1",
    ]
    result = subprocess.run(command, capture_output=True, check=False)
    expected = 64 * 36
    if result.returncode or len(result.stdout) < expected:
        detail = result.stderr.decode("utf-8", errors="replace")[-300:] if result.stderr else "edge map unavailable"
        raise RuntimeError(f"Could not analyse thumbnail composition: {detail}")
    pixels = result.stdout[:expected]
    # Score the approximate full text footprints, not just the anchor corners.
    # The left/right title blocks can extend well into the centre at large fonts.
    regions = {
        "top": (0, 12, 3, 60),
        "bottom": (24, 36, 3, 60),
        "left": (7, 29, 3, 53),
        "right": (7, 29, 11, 61),
    }
    edge_scores = {}
    for name, (y0, y1, x0, x1) in regions.items():
        values = [
            pixels[y * 64 + x]
            for y in range(y0, y1)
            for x in range(x0, x1)
        ]
        edge_scores[name] = sum(values) / (255.0 * len(values))

    faces = detect_local_faces(image_path)
    saliency_scores = score_local_visual_saliency(image_path, regions)
    face_overlap_scores = {}
    combined_scores = {}
    for name, (y0, y1, x0, x1) in regions.items():
        overlap = 0.0
        for face_x, face_y, face_width, face_height in faces:
            intersection_width = max(0.0, min(x1, face_x + face_width) - max(x0, face_x))
            intersection_height = max(0.0, min(y1, face_y + face_height) - max(y0, face_y))
            face_area = max(1.0, face_width * face_height)
            overlap += intersection_width * intersection_height / face_area
        face_overlap_scores[name] = min(1.0, overlap)
        combined_scores[name] = (
            edge_scores[name]
            + 1.25 * saliency_scores[name]
            + 2.0 * face_overlap_scores[name]
        )
    details = {
        "edge_density_scores": edge_scores,
        "visual_saliency_scores": saliency_scores,
        "face_overlap_scores": face_overlap_scores,
        "face_avoidance_applied": bool(faces),
        "detected_face_count": len(faces),
    }
    return min(combined_scores, key=combined_scores.get), combined_scores, details


def compose_designed_thumbnail(
    image_path: str | Path,
    output_path: str | Path,
    title: str,
    *,
    kicker: str = "",
    style: str = "bold",
    position: str = "bottom",
    font_path: str | Path | None = None,
) -> dict[str, Any]:
    """Render a 1280x720 designed JPEG; auto selects the least edge-dense text region."""
    source = Path(image_path).expanduser().resolve()
    output = Path(output_path).expanduser().resolve()
    if not source.is_file():
        raise ValueError(f"Thumbnail image not found: {source}")
    if source == output:
        raise ValueError("image_path and output_path must be different files")
    if output.suffix.lower() not in {".jpg", ".jpeg"}:
        raise ValueError("output_path must use a .jpg or .jpeg extension")
    if not isinstance(title, str) or not title.strip() or len(title) > 100:
        raise ValueError("title must contain 1 to 100 characters")
    if not isinstance(kicker, str) or len(kicker) > 40:
        raise ValueError("kicker must be at most 40 characters")
    if any(ord(c) < 32 and c not in "\n\t" for c in title):
        raise ValueError("title contains unsupported control characters")
    if any(ord(c) < 32 for c in kicker):
        raise ValueError("kicker contains unsupported control characters")
    if style not in STYLES:
        raise ValueError(f"style must be one of: {', '.join(STYLES)}")
    if position not in POSITIONS:
        raise ValueError(f"position must be one of: {', '.join(POSITIONS)}")
    font = Path(font_path).expanduser().resolve() if font_path else default_local_font()
    if font is not None and not font.is_file():
        raise ValueError(f"Font file not found: {font}")
    ffmpeg = find_media_binary("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg was not found. Install FFmpeg and retry.")

    position_scores = {}
    position_details = {}
    if position == "auto":
        position, position_scores, position_details = choose_low_complexity_position(source, ffmpeg)

    # The placements intentionally leave a large clear region for copy.
    # Templates differ in typography, colour and backing treatment.
    if position == "bottom":
        x, y = "72", "h-text_h-76"
        kicker_y = "h-205"
    elif position == "top":
        x, y = "72", "150"
        kicker_y = "76"
    elif position == "left":
        x, y = "64", "(h-text_h)/2"
        kicker_y = "(h-text_h)/2-90"
    else:
        x, y = "w-text_w-64", "(h-text_h)/2"
        kicker_y = "y-76"

    settings = {
        "bold": ("white", "yellow", 78, 5, "black@0.72", 34),
        "editorial": ("white", "white", 66, 2, "black@0.62", 22),
        "cinematic": ("white", "white", 72, 4, "black@0.78", 30),
        "minimal": ("white", "white", 62, 1, "black@0.48", 18),
    }
    title_color, kicker_color, size, border, box_color, padding = settings[style]
    title_file = output.parent / f".{output.stem}.designed-title.txt"
    kicker_file = output.parent / f".{output.stem}.designed-kicker.txt"

    def escape_filter_path(path: Path) -> str:
        return path.as_posix().replace(":", "\\:").replace("'", "\\'")

    font_arg = f":fontfile='{escape_filter_path(font)}'" if font else ""
    title_text = "\n".join(textwrap.wrap(title.strip(), width=22 if position in {"left", "right"} else 25,
                                              break_long_words=True, break_on_hyphens=False))
    title_filter = (
        f"drawtext=textfile='{escape_filter_path(title_file)}'{font_arg}"
        f":fontcolor={title_color}:fontsize={size}:line_spacing=7:borderw={border}:"
        f"bordercolor=black@0.9:box=1:boxcolor={box_color}:boxborderw={padding}:"
        f"x={x}:y={y}"
    )
    filters = [
        "scale=1280:720:force_original_aspect_ratio=increase",
        "crop=1280:720",
    ]
    if style == "cinematic":
        filters.extend(["eq=contrast=1.12:saturation=1.08", "vignette=PI/5"])
    elif style == "bold":
        filters.append("eq=contrast=1.08:saturation=1.15")
    if kicker.strip():
        kicker_filter = (
            f"drawtext=textfile='{escape_filter_path(kicker_file)}'{font_arg}"
            f":fontcolor={kicker_color}:fontsize=29:borderw=2:bordercolor=black@0.85:"
            f"x={x}:y={kicker_y}"
        )
        filters.append(kicker_filter)
    filters.append(title_filter)
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        title_file.write_text(title_text, encoding="utf-8")
        if kicker.strip():
            kicker_file.write_text(kicker.strip(), encoding="utf-8")
        result = subprocess.run(
            [ffmpeg, "-y", "-i", str(source), "-frames:v", "1", "-vf", ",".join(filters),
             "-q:v", "2", str(output)],
            capture_output=True, text=True, check=False,
        )
        if result.returncode or not output.is_file() or output.stat().st_size == 0:
            output.unlink(missing_ok=True)
            detail = result.stderr[-1000:] if isinstance(result.stderr, str) else result.stderr.decode("utf-8", errors="replace")[-1000:] if result.stderr else "no FFmpeg diagnostic"
            raise RuntimeError(f"Designed thumbnail rendering failed: {detail}")
    finally:
        title_file.unlink(missing_ok=True)
        kicker_file.unlink(missing_ok=True)
    return {
        "output": str(output), "width": 1280, "height": 720, "format": "jpeg",
        "style": style, "position": position, "title": title.strip(),
        "kicker": kicker.strip(), "composed": True, "draft_only": True,
        "automatic_subject_detection": False,
        "automatic_face_detection": bool(position_details.get("face_avoidance_applied", False)),
        "automatic_position_selection": bool(position_scores),
        "position_complexity_scores": position_scores,
        "position_analysis": position_details,
        "note": "Automatic placement combines edge density, optional local OpenCV visual-prominence estimates and face avoidance. Saliency is a low-level contrast/saturation heuristic, not semantic object recognition; review text placement before publishing.",
    }
