import subprocess

import pytest

import youtube_agent.thumbnail_design as design


@pytest.mark.parametrize("style", design.STYLES)
@pytest.mark.parametrize("position", design.POSITIONS)
def test_designed_thumbnail_renders_each_template_and_position(monkeypatch, tmp_path, style, position):
    source = tmp_path / "source.png"
    source.write_bytes(b"source")
    output = tmp_path / "thumb.jpg"
    captured = {}

    def run(args, **kwargs):
        captured["args"] = args
        if "pipe:1" in args:
            return subprocess.CompletedProcess(args, 0, bytes(64 * 36), b"")
        output.write_bytes(b"jpeg")
        return subprocess.CompletedProcess(args, 0, b"", b"")

    monkeypatch.setattr(design, "find_media_binary", lambda _: "/usr/bin/ffmpeg")
    monkeypatch.setattr(design.subprocess, "run", run)
    result = design.compose_designed_thumbnail(
        source, output, "A deliberately long title for wrapping", kicker="FIELD NOTES",
        style=style, position=position,
    )
    assert result["style"] == style
    assert result["position"] == ("top" if position == "auto" else position)
    assert result["width"] == 1280
    assert result["height"] == 720
    assert output.read_bytes() == b"jpeg"
    assert not (tmp_path / ".thumb.designed-title.txt").exists()
    assert not (tmp_path / ".thumb.designed-kicker.txt").exists()
    filters = captured["args"][captured["args"].index("-vf") + 1]
    assert "drawtext=" in filters
    assert "scale=1280:720" in filters


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"style": "neon"}, "style must be one of"),
        ({"position": "center"}, "position must be one of"),
        ({"title": ""}, "title must contain"),
    ],
)
def test_designed_thumbnail_rejects_invalid_options(tmp_path, kwargs, message):
    source = tmp_path / "source.png"
    source.write_bytes(b"source")
    args = {"image_path": source, "output_path": tmp_path / "thumb.jpg", "title": "Title"}
    args.update(kwargs)
    with pytest.raises(ValueError, match=message):
        design.compose_designed_thumbnail(**args)


def test_designed_thumbnail_cleans_temp_files_after_ffmpeg_failure(monkeypatch, tmp_path):
    source = tmp_path / "source.png"
    source.write_bytes(b"source")
    output = tmp_path / "thumb.jpg"
    monkeypatch.setattr(design, "find_media_binary", lambda _: "/usr/bin/ffmpeg")
    monkeypatch.setattr(
        design.subprocess, "run",
        lambda *args, **kwargs: subprocess.CompletedProcess([], 1, "", "render failed"),
    )
    with pytest.raises(RuntimeError, match="render failed"):
        design.compose_designed_thumbnail(source, output, "Title", kicker="KICKER")
    assert not output.exists()
    assert not (tmp_path / ".thumb.designed-title.txt").exists()
    assert not (tmp_path / ".thumb.designed-kicker.txt").exists()


def test_designed_thumbnail_fails_when_ffmpeg_is_missing(monkeypatch, tmp_path):
    source = tmp_path / "source.png"
    source.write_bytes(b"source")
    monkeypatch.setattr(design, "find_media_binary", lambda _: None)
    with pytest.raises(RuntimeError, match="FFmpeg was not found"):
        design.compose_designed_thumbnail(source, tmp_path / "thumb.jpg", "Title")


def test_auto_position_chooses_region_with_lowest_edge_density(monkeypatch, tmp_path):
    source = tmp_path / "source.png"
    source.write_bytes(b"source")
    output = tmp_path / "auto.jpg"
    pixels = bytearray(64 * 36)
    # Make the top candidate busy; the other regions remain low complexity.
    for y in range(12):
        for x in range(52):
            pixels[y * 64 + x] = 255
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        if "pipe:1" in args:
            return subprocess.CompletedProcess(args, 0, bytes(pixels), b"")
        output.write_bytes(b"jpeg")
        return subprocess.CompletedProcess(args, 0, b"", b"")

    monkeypatch.setattr(design, "find_media_binary", lambda _: "/usr/bin/ffmpeg")
    monkeypatch.setattr(design.subprocess, "run", run)
    result = design.compose_designed_thumbnail(source, output, "A title", position="auto")
    assert result["position"] == "bottom"
    assert result["automatic_position_selection"] is True
    assert result["position_complexity_scores"]["top"] > result["position_complexity_scores"]["bottom"]
    assert len(calls) == 2


def test_auto_position_rejects_unusable_edge_map(monkeypatch, tmp_path):
    source = tmp_path / "source.png"
    source.write_bytes(b"source")
    monkeypatch.setattr(design, "find_media_binary", lambda _: "/usr/bin/ffmpeg")
    monkeypatch.setattr(
        design.subprocess, "run",
        lambda args, **kwargs: subprocess.CompletedProcess(args, 1, b"", b"decode failed"),
    )
    with pytest.raises(RuntimeError, match="Could not analyse thumbnail composition"):
        design.compose_designed_thumbnail(source, tmp_path / "auto.jpg", "A title", position="auto")


def test_auto_position_avoids_detected_face_region(monkeypatch, tmp_path):
    source = tmp_path / "source.png"
    source.write_bytes(b"source")
    output = tmp_path / "auto.jpg"

    def run(args, **kwargs):
        if "pipe:1" in args:
            return subprocess.CompletedProcess(args, 0, bytes(64 * 36), b"")
        output.write_bytes(b"jpeg")
        return subprocess.CompletedProcess(args, 0, b"", b"")

    monkeypatch.setattr(design, "find_media_binary", lambda _: "/usr/bin/ffmpeg")
    monkeypatch.setattr(design.subprocess, "run", run)
    monkeypatch.setattr(design, "detect_local_faces", lambda _: [(5.0, 2.0, 12.0, 12.0)])
    result = design.compose_designed_thumbnail(source, output, "A title", position="auto")
    assert result["position"] == "bottom"
    assert result["position_analysis"]["face_avoidance_applied"] is True
    assert result["position_analysis"]["detected_face_count"] == 1
    assert result["position_analysis"]["face_overlap_scores"]["top"] > 0
    assert result["position_analysis"]["face_overlap_scores"]["bottom"] == 0


def test_auto_position_avoids_high_saliency_region(monkeypatch, tmp_path):
    source = tmp_path / "source.png"
    source.write_bytes(b"source")
    output = tmp_path / "auto.jpg"

    def run(args, **kwargs):
        if "pipe:1" in args:
            return subprocess.CompletedProcess(args, 0, bytes(64 * 36), b"")
        output.write_bytes(b"jpeg")
        return subprocess.CompletedProcess(args, 0, b"", b"")

    monkeypatch.setattr(design, "find_media_binary", lambda _: "/usr/bin/ffmpeg")
    monkeypatch.setattr(design.subprocess, "run", run)
    monkeypatch.setattr(design, "detect_local_faces", lambda _: [])
    monkeypatch.setattr(
        design, "score_local_visual_saliency",
        lambda _path, regions: {name: (0.9 if name == "top" else 0.0) for name in regions},
    )
    result = design.compose_designed_thumbnail(source, output, "A title", position="auto")
    assert result["position"] == "bottom"
    assert result["position_analysis"]["visual_saliency_scores"]["top"] == 0.9
    assert result["position_analysis"]["visual_saliency_scores"]["bottom"] == 0.0


def test_analysis_image_uses_same_centered_wide_crop_as_renderer(tmp_path):
    source = tmp_path / "source.png"
    source.write_bytes(b"source")
    seen = {}

    class FakeImage:
        def __init__(self, height, width):
            self.shape = (height, width, 3)

        def __getitem__(self, key):
            rows, columns = key
            height = (rows.stop if rows.stop is not None else self.shape[0]) - (rows.start or 0)
            width = (columns.stop if columns.stop is not None else self.shape[1]) - (columns.start or 0)
            seen["crop"] = (height, width, rows.start or 0, columns.start or 0)
            return FakeImage(height, width)

    class FakeCV2:
        INTER_AREA = 3

        @staticmethod
        def imread(_path):
            return FakeImage(100, 200)

        @staticmethod
        def resize(image, size, interpolation):
            seen["resize_input"] = image.shape[:2]
            seen["resize_output"] = size
            return "resized"

    result = design._read_thumbnail_analysis_image(source, FakeCV2)
    assert result == "resized"
    assert seen["crop"] == (100, 178, 0, 11)
    assert seen["resize_input"] == (100, 178)
    assert seen["resize_output"] == (64, 36)


def test_analysis_image_uses_same_centered_tall_crop_as_renderer(tmp_path):
    source = tmp_path / "source.png"
    source.write_bytes(b"source")
    seen = {}

    class FakeImage:
        def __init__(self, height, width):
            self.shape = (height, width, 3)

        def __getitem__(self, key):
            rows, columns = key
            height = (rows.stop if rows.stop is not None else self.shape[0]) - (rows.start or 0)
            width = (columns.stop if columns.stop is not None else self.shape[1]) - (columns.start or 0)
            seen["crop"] = (height, width, rows.start or 0, columns.start or 0)
            return FakeImage(height, width)

    class FakeCV2:
        INTER_AREA = 3

        @staticmethod
        def imread(_path):
            return FakeImage(200, 100)

        @staticmethod
        def resize(image, size, interpolation):
            seen["resize_input"] = image.shape[:2]
            seen["resize_output"] = size
            return "resized"

    result = design._read_thumbnail_analysis_image(source, FakeCV2)
    assert result == "resized"
    assert seen["crop"] == (56, 100, 72, 0)
    assert seen["resize_input"] == (56, 100)
    assert seen["resize_output"] == (64, 36)


def test_face_detection_includes_profile_faces_and_mirrored_profiles(monkeypatch, tmp_path):
    source = tmp_path / "source.png"
    source.write_bytes(b"source")
    cascade_dir = tmp_path / "cascades"
    cascade_dir.mkdir()
    (cascade_dir / "haarcascade_frontalface_default.xml").write_text("frontal")
    (cascade_dir / "haarcascade_profileface.xml").write_text("profile")

    class FakeGray:
        shape = (36, 64)

        def __init__(self, mirrored=False):
            self.mirrored = mirrored

    class FakeCascade:
        def __init__(self, path):
            self.profile = "profile" in path

        def empty(self):
            return False

        def detectMultiScale(self, gray, **kwargs):
            if not self.profile:
                return [(5, 4, 10, 10)]
            if gray.mirrored:
                return [(40, 4, 10, 10)]
            return [(5, 4, 10, 10)]

    class FakeCV2:
        COLOR_BGR2GRAY = 1
        data = type("Data", (), {"haarcascades": str(cascade_dir)})

        @staticmethod
        def imread(_path):
            return object()

        @staticmethod
        def resize(_image, _size, interpolation):
            return object()

        @staticmethod
        def cvtColor(_image, _code):
            return FakeGray()

        @staticmethod
        def CascadeClassifier(path):
            return FakeCascade(path)

        @staticmethod
        def flip(_gray, _axis):
            return FakeGray(mirrored=True)

    monkeypatch.setattr(design, "_read_thumbnail_analysis_image", lambda _path, _cv2: object())
    monkeypatch.setitem(__import__("sys").modules, "cv2", FakeCV2)
    faces = design.detect_local_faces(source)

    assert faces == [(5.0, 4.0, 10.0, 10.0), (14.0, 4.0, 10.0, 10.0)]


def test_face_detection_falls_back_when_opencv_is_unavailable(monkeypatch, tmp_path):
    import sys

    source = tmp_path / "source.png"
    source.write_bytes(b"source")
    monkeypatch.setitem(sys.modules, "cv2", None)

    assert design.detect_local_faces(source) == []


def test_real_opencv_thumbnail_analysis_pipeline(tmp_path):
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")

    source = tmp_path / "synthetic.png"
    image = np.zeros((720, 1280, 3), dtype=np.uint8)
    cv2.rectangle(image, (760, 180), (1180, 520), (30, 190, 240), thickness=-1)
    assert cv2.imwrite(str(source), image)

    analysed = design._read_thumbnail_analysis_image(source, cv2)
    assert analysed.shape == (36, 64, 3)

    regions = {
        "top": (0, 12, 3, 60),
        "bottom": (24, 36, 3, 60),
        "left": (7, 29, 3, 53),
        "right": (7, 29, 11, 61),
    }
    scores = design.score_local_visual_saliency(source, regions)
    assert set(scores) == set(regions)
    assert all(np.isfinite(score) and 0.0 <= score <= 1.0 for score in scores.values())

    faces = design.detect_local_faces(source)
    assert isinstance(faces, list)
    assert all(
        0.0 <= x < 64.0 and 0.0 <= y < 36.0
        and width > 0.0 and height > 0.0
        and x + width <= 64.0 and y + height <= 36.0
        for x, y, width, height in faces
    )


def test_auto_position_scores_full_left_and_right_text_footprints(monkeypatch, tmp_path):
    source = tmp_path / "source.png"
    source.write_bytes(b"source")
    pixels = bytes(64 * 36)
    captured = {}

    monkeypatch.setattr(
        design.subprocess, "run",
        lambda args, **kwargs: subprocess.CompletedProcess(args, 0, pixels, b""),
    )
    monkeypatch.setattr(design, "detect_local_faces", lambda _path: [])
    monkeypatch.setattr(
        design, "score_local_visual_saliency",
        lambda _path, regions: captured.update(regions) or {name: 0.0 for name in regions},
    )

    design.choose_low_complexity_position(source, "/usr/bin/ffmpeg")

    assert captured["left"] == (7, 29, 3, 53)
    assert captured["right"] == (7, 29, 11, 61)
    assert captured["left"][3] - captured["left"][2] > 40
    assert captured["right"][3] - captured["right"][2] > 40
