import json

from youtube_agent.video_pipeline import load_project, validate_project


def test_valid_project_warns_when_rights_not_confirmed(tmp_path, monkeypatch):
    from youtube_agent import video_pipeline
    monkeypatch.setattr(video_pipeline, "inspect_scene_assets", lambda project: {"errors": [], "warnings": []})
    (tmp_path / "scene.jpg").write_bytes(b"test fixture")
    manifest = tmp_path / "project.json"
    manifest.write_text(json.dumps({"title": "Sample", "aspect_ratio": "16:9",
        "rights_confirmed": False, "scenes": [{"image": "scene.jpg", "duration_seconds": 12}]}))
    report = validate_project(load_project(manifest))
    assert report.valid
    assert any("Rights are not confirmed" in warning for warning in report.warnings)

def test_rejects_path_traversal(tmp_path):
    report = validate_project({"title": "Unsafe", "_manifest_dir": str(tmp_path),
        "scenes": [{"image": "../outside.jpg", "duration_seconds": 4}]})
    assert not report.valid
    assert any("escapes" in error for error in report.errors)

def test_rejects_missing_scene_image(tmp_path):
    report = validate_project({"title": "Missing", "_manifest_dir": str(tmp_path),
        "scenes": [{"image": "missing.jpg", "duration_seconds": 5}]})
    assert not report.valid
    assert any("not found" in error for error in report.errors)

def test_subtitle_path_must_exist_inside_project(tmp_path):
    report = validate_project({"title": "Captions", "_manifest_dir": str(tmp_path),
        "scenes": [{"image": "missing.jpg", "duration_seconds": 2}],
        "subtitles": "../outside.srt"})
    assert any("subtitles path escapes" in error for error in report.errors)

def test_missing_subtitle_is_validation_error(tmp_path):
    report = validate_project({"title": "Captions", "_manifest_dir": str(tmp_path),
        "scenes": [{"image": "missing.jpg", "duration_seconds": 2}],
        "subtitles": "captions.srt"})
    assert any("subtitle file not found" in error for error in report.errors)

def test_approval_readiness_fails_closed_without_rights_captions_or_qa():
    from youtube_agent.video_pipeline import assess_approval_readiness
    result = assess_approval_readiness({"rights_confirmed": False}, {"passed": False})
    assert result["ready"] is False
    assert len(result["blockers"]) == 5

def test_approval_readiness_passes_only_with_all_gates():
    from youtube_agent.video_pipeline import assess_approval_readiness
    result = assess_approval_readiness(
        {"rights_confirmed": True, "subtitles": "captions.srt"}, {"passed": True},
        {"ready": True, "blockers": [], "reviewed_claim_count": 0},
        {"ready": True, "blockers": [], "scenes": []})
    assert result["ready"] is True
    assert result["blockers"] == []


def test_non_boolean_rights_confirmation_is_rejected():
    report = validate_project({"title": "Invalid rights flag", "rights_confirmed": "false",
        "_manifest_dir": ".", "scenes": [{"image": "missing.jpg", "duration_seconds": 1}]})
    assert any("rights_confirmed must be a boolean" in error for error in report.errors)


def test_global_narration_audio_must_exist_inside_project(tmp_path):
    report = validate_project({
        "title": "Narration", "_manifest_dir": str(tmp_path),
        "narration_audio": "../outside.wav",
        "scenes": [{"image": "missing.jpg", "duration_seconds": 3}],
    })
    assert any("narration_audio path escapes" in error for error in report.errors)


def test_global_narration_rejects_missing_file_and_invalid_normalization(tmp_path):
    report = validate_project({
        "title": "Narration", "_manifest_dir": str(tmp_path),
        "narration_audio": "voice.wav", "audio_normalization": "boost",
        "scenes": [{"image": "missing.jpg", "duration_seconds": 3}],
    })
    assert any("narration audio file not found" in error for error in report.errors)
    assert any("audio_normalization" in error for error in report.errors)


def test_global_narration_cannot_be_combined_with_scene_audio(tmp_path):
    (tmp_path / "voice.wav").write_bytes(b"fixture")
    report = validate_project({
        "title": "Narration", "_manifest_dir": str(tmp_path),
        "narration_audio": "voice.wav",
        "scenes": [{"image": "missing.jpg", "audio": "voice.wav", "duration_seconds": 3}],
    })
    assert any("cannot be combined with per-scene audio" in error for error in report.errors)


def test_global_narration_manifest_defaults_to_loudnorm(tmp_path):
    (tmp_path / "voice.wav").write_bytes(b"fixture")
    report = validate_project({
        "title": "Narration", "_manifest_dir": str(tmp_path),
        "narration_audio": "voice.wav",
        "scenes": [{"image": "missing.jpg", "duration_seconds": 3}],
    })
    assert not any("audio_normalization" in error for error in report.errors)


def test_approval_readiness_fails_without_claim_review():
    from youtube_agent.video_pipeline import assess_approval_readiness
    result = assess_approval_readiness(
        {"rights_confirmed": True, "subtitles": "captions.srt"}, {"passed": True})
    assert result["ready"] is False
    assert any("claim-ledger" in blocker for blocker in result["blockers"])


def test_claim_review_manifest_requires_explicit_scope_and_ids():
    report = validate_project({
        "title": "Claim review", "_manifest_dir": ".",
        "claim_review": {"channel_id": "", "project_id": "p", "claim_ids": ["c"]},
        "scenes": [{"image": "missing.jpg", "duration_seconds": 1}],
    })
    assert any("claim_review.channel_id" in error for error in report.errors)


def test_scene_asset_qa_errors_block_project_validation(tmp_path, monkeypatch):
    from youtube_agent import video_pipeline
    monkeypatch.setattr(
        video_pipeline, "inspect_scene_assets",
        lambda project: {"errors": ["scene 1: image could not decode"], "warnings": []},
    )
    report = validate_project({
        "title": "Broken visual", "_manifest_dir": str(tmp_path),
        "scenes": [{"image": "scene.png", "duration_seconds": 3}],
    })
    assert not report.valid
    assert "scene 1: image could not decode" in report.errors


def test_crossfade_filter_chains_video_and_audio_with_correct_offsets():
    from youtube_agent.video_pipeline import _build_crossfade_filter
    graph = _build_crossfade_filter([5.0, 6.0, 4.0], 0.5)
    assert "xfade=transition=fade:duration=0.500:offset=4.500" in graph
    assert "xfade=transition=fade:duration=0.500:offset=10.000" in graph
    assert graph.count("acrossfade=d=0.500") == 2
    assert "[v2]tpad=stop_mode=clone:stop_duration=1.000[vout]" in graph
    assert graph.endswith("[a2]apad=pad_dur=1.000[aout]")


def test_crossfade_filter_rejects_single_scene_or_zero_duration():
    import pytest

    from youtube_agent.video_pipeline import _build_crossfade_filter
    with pytest.raises(ValueError):
        _build_crossfade_filter([5.0], 0.5)
    with pytest.raises(ValueError):
        _build_crossfade_filter([5.0, 6.0], 0)


def test_crossfade_duration_must_be_shorter_than_adjacent_scenes(tmp_path, monkeypatch):
    from youtube_agent import video_pipeline
    monkeypatch.setattr(video_pipeline, "inspect_scene_assets", lambda project: {"errors": [], "warnings": []})
    (tmp_path / "one.jpg").write_bytes(b"fixture")
    (tmp_path / "two.jpg").write_bytes(b"fixture")
    report = validate_project({
        "title": "Crossfade bounds", "_manifest_dir": str(tmp_path),
        "transition_seconds": 2,
        "scenes": [
            {"image": "one.jpg", "duration_seconds": 2},
            {"image": "two.jpg", "duration_seconds": 5},
        ],
    })
    assert not report.valid
    assert any("shorter than every adjacent scene" in error for error in report.errors)


def test_crossfade_duration_requires_two_scenes(tmp_path, monkeypatch):
    from youtube_agent import video_pipeline
    monkeypatch.setattr(video_pipeline, "inspect_scene_assets", lambda project: {"errors": [], "warnings": []})
    (tmp_path / "one.jpg").write_bytes(b"fixture")
    report = validate_project({
        "title": "One scene", "_manifest_dir": str(tmp_path),
        "transition_seconds": 0.5,
        "scenes": [{"image": "one.jpg", "duration_seconds": 5}],
    })
    assert any("requires at least two scenes" in error for error in report.errors)



def test_render_failure_reports_ffmpeg_error_and_removes_temporary_clips(tmp_path, monkeypatch):
    from types import SimpleNamespace

    import pytest

    from youtube_agent import video_pipeline

    monkeypatch.setattr(
        video_pipeline, "inspect_scene_assets",
        lambda project: {"errors": [], "warnings": []},
    )
    monkeypatch.setattr(video_pipeline, "find_media_binary", lambda name: "/usr/bin/ffmpeg")
    image = tmp_path / "scene.jpg"
    image.write_bytes(b"fixture")
    manifest = tmp_path / "project.json"
    manifest.write_text(json.dumps({
        "title": "Render failure",
        "scenes": [{"image": "scene.jpg", "duration_seconds": 4}],
    }))

    calls = []

    def failed_ffmpeg(args, **kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=1, stderr="synthetic encoder failure")

    monkeypatch.setattr(video_pipeline.subprocess, "run", failed_ffmpeg)
    output = tmp_path / "out" / "video.mp4"

    with pytest.raises(video_pipeline.VideoProjectError, match="synthetic encoder failure"):
        video_pipeline.render_project(manifest, output)

    assert len(calls) == 1
    assert calls[0][0] == "/usr/bin/ffmpeg"
    assert not (output.parent / ".video_render").exists()
    assert not output.exists()


def test_render_fails_before_creating_work_directory_when_ffmpeg_is_missing(tmp_path, monkeypatch):
    import pytest

    from youtube_agent import video_pipeline

    monkeypatch.setattr(
        video_pipeline, "inspect_scene_assets",
        lambda project: {"errors": [], "warnings": []},
    )
    monkeypatch.setattr(video_pipeline, "find_media_binary", lambda name: None)
    (tmp_path / "scene.jpg").write_bytes(b"fixture")
    manifest = tmp_path / "project.json"
    manifest.write_text(json.dumps({
        "title": "Missing FFmpeg",
        "scenes": [{"image": "scene.jpg", "duration_seconds": 4}],
    }))
    output = tmp_path / "out" / "video.mp4"

    with pytest.raises(video_pipeline.VideoProjectError, match="FFmpeg was not found"):
        video_pipeline.render_project(manifest, output)

    assert not output.parent.exists()



def test_narration_mux_failure_removes_partial_intermediate_output(tmp_path, monkeypatch):
    from types import SimpleNamespace

    import pytest

    from youtube_agent import video_pipeline

    monkeypatch.setattr(
        video_pipeline, "inspect_scene_assets",
        lambda project: {"errors": [], "warnings": []},
    )
    monkeypatch.setattr(video_pipeline, "find_media_binary", lambda name: "/usr/bin/ffmpeg")
    (tmp_path / "scene.jpg").write_bytes(b"fixture")
    (tmp_path / "voice.wav").write_bytes(b"fixture")
    manifest = tmp_path / "project.json"
    manifest.write_text(json.dumps({
        "title": "Narration mux failure",
        "narration_audio": "voice.wav",
        "scenes": [{"image": "scene.jpg", "duration_seconds": 4}],
    }))

    output = tmp_path / "out" / "video.mp4"
    muxed = output.with_name(".video.narrated.mp4")
    calls = []

    def ffmpeg(args, **kwargs):
        calls.append(args)
        if len(calls) == 1:
            # Scene clip render: succeed without creating the final output.
            return SimpleNamespace(returncode=0, stderr="")
        if len(calls) == 2:
            # Concat pass: create the base video consumed by narration mux.
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"base render")
            return SimpleNamespace(returncode=0, stderr="")
        # Narration mux: simulate FFmpeg leaving a partial intermediate.
        muxed.write_bytes(b"partial mux")
        return SimpleNamespace(returncode=1, stderr="synthetic mux failure")

    monkeypatch.setattr(video_pipeline.subprocess, "run", ffmpeg)

    with pytest.raises(video_pipeline.VideoProjectError, match="synthetic mux failure"):
        video_pipeline.render_project(manifest, output)

    assert len(calls) == 3
    assert not muxed.exists()
    assert not (output.parent / ".video_render").exists()


def test_subtitle_burn_failure_removes_partial_intermediate_output(tmp_path, monkeypatch):
    from types import SimpleNamespace

    import pytest

    from youtube_agent import video_pipeline

    monkeypatch.setattr(
        video_pipeline, "inspect_scene_assets",
        lambda project: {"errors": [], "warnings": []},
    )
    monkeypatch.setattr(video_pipeline, "find_media_binary", lambda name: "/usr/bin/ffmpeg")
    (tmp_path / "scene.jpg").write_bytes(b"fixture")
    (tmp_path / "captions.srt").write_text(
        "1\n00:00:00,000 --> 00:00:02,000\nHello world.\n",
        encoding="utf-8",
    )
    manifest = tmp_path / "project.json"
    manifest.write_text(json.dumps({
        "title": "Subtitle burn failure",
        "subtitles": "captions.srt",
        "burn_subtitles": True,
        "scenes": [{"image": "scene.jpg", "duration_seconds": 4}],
    }))

    output = tmp_path / "out" / "video.mp4"
    burned = output.with_name("video.subtitled.mp4")
    sidecar = output.with_suffix(".srt")
    calls = []

    def ffmpeg(args, **kwargs):
        calls.append(args)
        if len(calls) == 1:
            # Scene clip render succeeds.
            return SimpleNamespace(returncode=0, stderr="")
        if len(calls) == 2:
            # Concat pass creates the base video for subtitle burn-in.
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"base render")
            return SimpleNamespace(returncode=0, stderr="")
        # Subtitle burn-in leaves a partial intermediate before failing.
        burned.write_bytes(b"partial subtitle render")
        return SimpleNamespace(returncode=1, stderr="synthetic subtitle burn failure")

    monkeypatch.setattr(video_pipeline.subprocess, "run", ffmpeg)

    with pytest.raises(video_pipeline.VideoProjectError, match="synthetic subtitle burn failure"):
        video_pipeline.render_project(manifest, output)

    assert len(calls) == 3
    assert output.read_bytes() == b"base render"
    assert sidecar.exists()
    assert not burned.exists()
    assert not (output.parent / ".video_render").exists()


def test_successful_render_completes_local_pipeline_and_attaches_subtitles(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from youtube_agent import video_pipeline

    monkeypatch.setattr(
        video_pipeline, "inspect_scene_assets",
        lambda project: {"errors": [], "warnings": []},
    )
    monkeypatch.setattr(video_pipeline, "find_media_binary", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(
        "youtube_agent.local_media.inspect_video",
        lambda path, subtitle_path=None: {
            "passed": True, "path": path, "subtitle_path": subtitle_path,
        },
    )
    (tmp_path / "one.jpg").write_bytes(b"scene one fixture")
    (tmp_path / "two.jpg").write_bytes(b"scene two fixture")
    (tmp_path / "captions.srt").write_text(
        "1\n00:00:00,000 --> 00:00:02,000\nA sample caption.\n",
        encoding="utf-8",
    )
    manifest = tmp_path / "project.json"
    manifest.write_text(json.dumps({
        "title": "Successful local render",
        "aspect_ratio": "16:9",
        "subtitles": "captions.srt",
        "scenes": [
            {"image": "one.jpg", "duration_seconds": 3},
            {"image": "two.jpg", "duration_seconds": 4},
        ],
    }), encoding="utf-8")

    calls = []

    def successful_ffmpeg(args, **kwargs):
        calls.append(args)
        # The concat invocation writes the final output. Individual scene clip
        # outputs are intentionally synthetic because FFmpeg is mocked.
        if "-f" in args and "concat" in args:
            output = Path(args[-1])
            output.write_bytes(b"synthetic rendered video")
        return SimpleNamespace(returncode=0, stderr="")

    from pathlib import Path
    monkeypatch.setattr(video_pipeline.subprocess, "run", successful_ffmpeg)

    output = tmp_path / "renders" / "final.mp4"
    result = video_pipeline.render_project(manifest, output)

    assert len(calls) == 3  # two scene clips and one concat render
    assert output.read_bytes() == b"synthetic rendered video"
    assert output.with_suffix(".srt").read_text(encoding="utf-8") == (
        tmp_path / "captions.srt"
    ).read_text(encoding="utf-8")
    assert not (output.parent / ".final_render").exists()
    assert result["scene_count"] == 2
    assert result["quality_check"]["passed"] is True
    assert result["subtitle_sidecar"] == str(output.with_suffix(".srt"))
    assert result["published"] is False


def test_optional_caption_transcript_check_passes_and_warns_that_it_is_lexical_only(tmp_path, monkeypatch):
    from youtube_agent import video_pipeline

    monkeypatch.setattr(
        video_pipeline, "inspect_scene_assets",
        lambda project: {"errors": [], "warnings": []},
    )
    (tmp_path / "scene.jpg").write_bytes(b"fixture")
    (tmp_path / "captions.srt").write_text(
        "1\\n00:00:00,000 --> 00:00:03,000\\nA local creator makes videos.\\n",
        encoding="utf-8",
    )
    report = validate_project({
        "title": "Caption check", "_manifest_dir": str(tmp_path),
        "subtitles": "captions.srt", "verify_caption_transcript": True,
        "scenes": [{
            "image": "scene.jpg", "duration_seconds": 3,
            "narration_text": "A local creator makes videos.",
        }],
    })
    assert report.valid
    assert any("semantic accuracy is not established" in warning for warning in report.warnings)


def test_optional_caption_transcript_check_rejects_mismatched_captions(tmp_path, monkeypatch):
    from youtube_agent import video_pipeline

    monkeypatch.setattr(
        video_pipeline, "inspect_scene_assets",
        lambda project: {"errors": [], "warnings": []},
    )
    (tmp_path / "scene.jpg").write_bytes(b"fixture")
    (tmp_path / "captions.srt").write_text(
        "1\\n00:00:00,000 --> 00:00:03,000\\nCompletely different transcript.\\n",
        encoding="utf-8",
    )
    report = validate_project({
        "title": "Caption mismatch", "_manifest_dir": str(tmp_path),
        "subtitles": "captions.srt", "verify_caption_transcript": True,
        "max_caption_word_error_rate": 0.2,
        "scenes": [{
            "image": "scene.jpg", "duration_seconds": 3,
            "narration_text": "A local creator makes videos.",
        }],
    })
    assert not report.valid
    assert any("word error rate" in error for error in report.errors)


def test_caption_verification_requires_narration_text_on_every_scene(tmp_path, monkeypatch):
    from youtube_agent import video_pipeline

    monkeypatch.setattr(
        video_pipeline, "inspect_scene_assets",
        lambda project: {"errors": [], "warnings": []},
    )
    (tmp_path / "scene.jpg").write_bytes(b"fixture")
    (tmp_path / "captions.srt").write_text(
        "1\\n00:00:00,000 --> 00:00:03,000\\nHello there.\\n",
        encoding="utf-8",
    )
    report = validate_project({
        "title": "Missing reference", "_manifest_dir": str(tmp_path),
        "subtitles": "captions.srt", "verify_caption_transcript": True,
        "scenes": [{"image": "scene.jpg", "duration_seconds": 3}],
    })
    assert not report.valid
    assert any("narration_text on every scene" in error for error in report.errors)
