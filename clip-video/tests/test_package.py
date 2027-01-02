from tools.package import add_to_hub, cleanup_work, publish_analysis, read_clip_txt, write_clip_txt


def test_write_clip_txt_contains_required_fields(tmp_path):
    path = write_clip_txt(tmp_path / "clip_01.txt", {
        "tiktok_caption": "Kai Cenat failed the train #kaicenat #gta #fyp",
        "youtube_title": "Kai Cenat Failed The Train Mission",
        "youtube_description": "Kai Cenat Failed The Train Mission\n#shorts #kaicenat",
        "hashtags": "#kaicenat #gta #shorts #fyp",
        "why": "Stranger-readable fail with an honest 68 second beat.",
        "youtube_title_alt": "Another angle",
        "pinned_comment": "Which side are you on?",
    })
    text = path.read_text(encoding="utf-8")
    assert "TikTok caption:" in text
    assert "YouTube title:" in text
    assert "Why this clip:" in text


def test_cleanup_keeps_analysis_and_deletes_work(tmp_path):
    work = tmp_path / "work" / "run1"
    output = tmp_path / "output" / "kai"
    work.mkdir(parents=True)
    (work / "proxy.mp4").write_bytes(b"proxy")
    (work / "transcript.json").write_text("{}", encoding="utf-8")
    (work / "candidates.json").write_text("[]", encoding="utf-8")
    (work / "notes.txt").write_text("kept clip 1", encoding="utf-8")
    publish_analysis(work, output)
    cleanup_work(work)
    assert (output / "analysis" / "transcript.json").exists()
    assert (output / "analysis" / "candidates.json").exists()
    assert not work.exists()


def test_publish_analysis_copies_prefill_when_present(tmp_path):
    work = tmp_path / "work"
    output = tmp_path / "out"
    work.mkdir()
    (work / "prefill.json").write_text("[]", encoding="utf-8")
    publish_analysis(work, output)
    assert (output / "analysis" / "prefill.json").exists()


def _kept_clip(output, index, title, source):
    output.mkdir(exist_ok=True)
    for suffix in (".mp4", ".jpg"):
        (output / f"clip_{index:02d}{suffix}").write_bytes(title.encode())
    fields = {
        "tiktok_caption": "caption", "youtube_title": title, "youtube_title_alt": "alt",
        "youtube_description": "line one\n#shorts #xqc", "pinned_comment": "side?", "hashtags": "#xqc", "why": "why",
    }
    write_clip_txt(output / f"clip_{index:02d}.txt", fields, source=source)


def test_clip_txt_reads_back_with_multi_line_values(tmp_path):
    _kept_clip(tmp_path, 1, "xQc meets HR", "https://youtu.be/a?t=5s")
    fields = read_clip_txt(tmp_path / "clip_01.txt")
    assert fields["youtube_description"] == "line one\n#shorts #xqc"
    assert fields["source"] == "https://youtu.be/a?t=5s"


def test_hub_has_one_numbered_subfolder_per_clip_across_videos(tmp_path):
    hub, first, second = tmp_path / "hub", tmp_path / "a", tmp_path / "b"
    _kept_clip(first, 1, "xQc meets HR 💀", "a1")
    _kept_clip(first, 2, "xQc runs out of oil", "a2")
    _kept_clip(second, 1, "xQc builds a truck", "b1")
    add_to_hub(first, hub)
    add_to_hub(second, hub)
    add_to_hub(first, hub)
    assert sorted(p.name for p in hub.iterdir()) == ["01_xqc_meets_hr", "02_xqc_runs_out_of_oil", "03_xqc_builds_a_truck"]
    assert sorted(p.name for p in (hub / "01_xqc_meets_hr").iterdir()) == [
        "01_xqc_meets_hr.jpg", "01_xqc_meets_hr.mp4", "01_xqc_meets_hr.txt",
    ]
