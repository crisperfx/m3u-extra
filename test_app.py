import atexit
import base64
import gzip
import inspect
import io
import json
import os
import re
import shlex
import shutil
import struct
import tempfile
import unittest
import uuid
import zlib
from pathlib import Path
from unittest import mock

_TEST_DOWNLOAD_DIR = tempfile.mkdtemp(prefix="m3u-extra-test-")
os.environ["DOWNLOAD_DIR"] = _TEST_DOWNLOAD_DIR
atexit.register(shutil.rmtree, _TEST_DOWNLOAD_DIR, True)

import app as app_module

SAMPLE_LOG = """22:50:31.885 INFO : Selected streams:
22:50:31.886 INFO : Vid *CENC 1920x1080 | 5644 Kbps | 2 | 25 | avc1.640028 | 775 Segments | ~49m30s
22:50:31.887 INFO : Aud *CENC 7 | 640 Kbps | Surround | ac-3 | eng | F801CH | 775 Segments | ~49m30s
22:50:31.887 INFO : Aud *CENC 6 | 192 Kbps | Stereo | mp4a.40.2 | eng | 2CH | 775 Segments | ~49m30s
22:50:31.888 INFO : Sub 8 | nld | Nederlands | stpp | 775 Segments | ~49m30s
22:50:31.888 WARN : Writing meta json
"""

PROGRESS_LOG = (
    "Vid 1920x1080 | 5644 Kbps | 25         ------------------------------ 84/776 10.82% 249.80MB/2.25GB 27.45MBps 00:01:11 /\r"
    "Aud 640 Kbps | Surround | eng | F801CH ------------------------------   0/100 0.00%               -     -     --:--:--\r"
    "Aud 192 Kbps | Stereo | eng | 2CH      ------------------------------   0/100 0.00%               -     -     --:--:--\r"
    "Sub nld | Nederlands | stpp            ------------------------------   0/100 0.00%               -     -     --:--:--\r"
)

MERGING_LOG = (
    "23:05:15.665 INFO : Binary merging...\n"
    "Vid 1280x720 | 4003 Kbps | 25 Merging  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━       4.17% 47.57MB/1.11GB - 00:00:02             \n"
    "Vid 1280x720 | 4003 Kbps | 25 Merging  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━      95.55% 1.06GB/1.11GB 783.29MBps 00:00:00\n"
)

DECRYPTING_LOG = (
    "23:24:24.484 INFO : Decrypting using MP4DECRYPT...\n"
    "Vid 1280x720 | 4003 Kbps | 25 Decrypting ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━           - - - 00:00:00\n"
    "Vid 1280x720 | 4003 Kbps | 25 Decrypting ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━           - - - 00:00:00\n"
    "Vid 1280x720 | 4003 Kbps | 25 Decrypting ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━           - - - 00:00:00\n"
)

PROCESSING_LOG = (
    "Vid 1280x720 | 4003 Kbps | 25 Processing completed ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━     100.00% 1.11GB - 00:00:00\n"
    "Vid 1280x720 | 4003 Kbps | 25 Processing completed          ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━        100.00%          1.11GB    -    00:00:00\n"
    "Aud 640 Kbps | Surround | eng | F801CH Finalizing  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━           -      - - 00:00:00\n"
    "23:28:47.289 INFO : Aud 640 Kbps | Surround | eng | F801CH Processing completed\n"
    "23:28:47.331 WARN : Type: cenc\n"
)


class StreamParsingTests(unittest.TestCase):
    def test_parse_video_line(self):
        parsed = app_module.parse_stream_line(SAMPLE_LOG.splitlines()[1])
        self.assertEqual(parsed["kind"], "video")
        self.assertEqual(parsed["resolution"], "1920x1080")
        self.assertEqual(parsed["track"], "2")
        self.assertIn("avc1.640028", parsed["details"])

    def test_parse_video_line_with_name_before_resolution(self):
        parsed = app_module.parse_stream_line(
            "Vid Original | 1280x720 | 4528 Kbps | 1 | dvh1.05.02 | 358 Segments | Main | ~22m52s"
        )
        self.assertEqual(parsed["resolution"], "1280x720")
        self.assertEqual(parsed["track"], "1")

    def test_parse_audio_line(self):
        parsed = app_module.parse_stream_line(SAMPLE_LOG.splitlines()[2])
        self.assertEqual(parsed["kind"], "audio")
        self.assertEqual(parsed["language"], "Engels")
        self.assertEqual(parsed["language_code"], "eng")
        self.assertEqual(parsed["track"], "7")
        self.assertNotIn("eng", parsed["details"])

    def test_parse_named_audio_track_ids(self):
        main = app_module.parse_stream_line(
            "Aud*CENC Nederlands=96001 | 96 Kbps | mp4a.40.2 | nl | 2CH | 705 Segments | Main | ~23m29s"
        )
        description = app_module.parse_stream_line(
            "Aud*CENC Nederlandse descriptie=96001 | 96 Kbps | mp4a.40.2 | nl | 2CH | 705 Segments | Alternate | ~23m29s"
        )
        self.assertEqual(main["track"], "Nederlands=96001")
        self.assertEqual(description["track"], "Nederlandse descriptie=96001")

    def test_parse_subtitle_line(self):
        parsed = app_module.parse_stream_line(SAMPLE_LOG.splitlines()[4])
        self.assertEqual(parsed["kind"], "subtitle")
        self.assertEqual(parsed["language"], "Nederlands")
        self.assertEqual(parsed["language_code"], "nld")
        self.assertIn("stpp", parsed["details"])

    def test_segment_suffix_is_removed_from_progress_label(self):
        parsed = app_module.parse_progress_line(
            "Vid 1920x1080 | 5971 Kbps | 23.976 (1/14) Downloading "
            + "━" * 30
            + " 171/198 86.36% 1015.41MB/1.15GB 30.57MBps 00:00:02"
        )
        self.assertEqual(parsed["label"], "1920x1080 | 5971 Kbps | 23.976")
        self.assertNotIn("(1/14)", parsed["text"])

    def test_parse_flemish_audio_line(self):
        parsed = app_module.parse_stream_line("Aud eac-3 | Flemish | nl-BE | 6CH")
        self.assertEqual(parsed["language"], "Vlaams")
        self.assertEqual(parsed["language_code"], "nl-be")
        self.assertNotIn("Flemish", parsed["details"])
        self.assertNotIn("nl-BE", parsed["details"])

    def test_parse_region_audio_line(self):
        parsed = app_module.parse_stream_line("Aud eac-3 | English (UK) | en-GB | 6CH")
        self.assertEqual(parsed["language"], "Engels (UK)")
        self.assertEqual(parsed["language_code"], "en-gb")

    def test_collector_parses_sample(self):
        collector = app_module.StreamCollector()
        collector.feed(SAMPLE_LOG)
        info = collector.info()
        self.assertEqual(len(info["video"]), 1)
        self.assertEqual(len(info["audio"]), 2)
        self.assertEqual(len(info["subtitle"]), 1)
        self.assertEqual(info["video"][0]["resolution"], "1920x1080")
        self.assertEqual(info["audio"][0]["language_code"], "eng")
        self.assertEqual(info["subtitle"][0]["language_code"], "nld")

    def test_collector_handles_small_chunks(self):
        collector = app_module.StreamCollector()
        for start in range(0, len(SAMPLE_LOG), 13):
            collector.feed(SAMPLE_LOG[start:start + 13])
        info = collector.info()
        self.assertEqual(len(info["video"]), 1)
        self.assertEqual(len(info["audio"]), 2)
        self.assertEqual(len(info["subtitle"]), 1)

    def test_collector_keeps_available_streams_before_selection(self):
        collector = app_module.StreamCollector()
        collector.feed(
            "22:50:30.000 INFO : Total streams: 3, 1, 0, 0\n"
            "22:50:30.001 INFO : Vid Original | 1280x720 | 4528 Kbps | 1 | dvh1.05.02 | 358 Segments | Main | ~22m52s\n"
            "22:50:30.002 INFO : Vid Original | 1280x720 | 3579 Kbps | 11 | avc1.4d401f | 358 Segments | Main | ~22m52s\n"
            "22:50:31.885 INFO : Selected streams:\n"
            "22:50:31.886 INFO : Vid Original | 1280x720 | 4528 Kbps | 1 | dvh1.05.02 | 358 Segments | Main | ~22m52s\n"
            "22:50:31.887 WARN : Writing meta json\n"
        )
        info = collector.info()
        self.assertEqual([item["track"] for item in info["video"]], ["1"])
        self.assertEqual(
            [item["track"] for item in info["available_streams"]["video"]],
            ["1", "11"],
        )

    def test_job_info_contains_streams(self):
        job = app_module.Job("N_m3u8DL-RE", ["N_m3u8DL-RE"])
        job.observe(SAMPLE_LOG)
        info = job.info()
        self.assertEqual(info["streams"]["video"][0]["resolution"], "1920x1080")
        self.assertEqual(info["streams"]["subtitle"][0]["language_code"], "nld")


class ProgressTests(unittest.TestCase):
    def test_parse_progress_line(self):
        parsed = app_module.parse_progress_line(PROGRESS_LOG.split("\r")[0])
        self.assertEqual(parsed["kind"], "video")
        self.assertEqual(parsed["current"], 84)
        self.assertEqual(parsed["total"], 776)
        self.assertEqual(parsed["percent"], 10.82)
        self.assertIn("10.82%", parsed["text"])

    def test_log_filter_drops_progress_lines(self):
        log_filter = app_module.LogFilter()
        output = log_filter.feed("INFO : Selected streams:\r" + PROGRESS_LOG + "INFO : Done\n")
        self.assertIn("Selected streams", output)
        self.assertIn("Done", output)
        self.assertNotIn("10.82%", output)
        self.assertNotIn("F801CH", output)

    def test_log_filter_handles_chunks(self):
        log_filter = app_module.LogFilter()
        output = "".join(
            log_filter.feed(PROGRESS_LOG[start:start + 19])
            for start in range(0, len(PROGRESS_LOG), 19)
        )
        self.assertEqual(output, "")

    def test_job_progress_is_based_on_all_selected_streams(self):
        job = app_module.Job("x", ["N_m3u8DL-RE"])
        job.observe(SAMPLE_LOG)
        job.observe(PROGRESS_LOG)
        info = job.info()
        self.assertEqual(info["progress"], 2)
        self.assertEqual(len(info["progress_streams"]["video"]), 1)
        self.assertEqual(len(info["progress_streams"]["audio"]), 2)
        self.assertEqual(len(info["progress_streams"]["subtitle"]), 1)
        self.assertIn("10.82%", info["progress_streams"]["video"][0]["text"])

    def test_repeated_selected_streams_block_does_not_reset_progress(self):
        job = app_module.Job("x", ["N_m3u8DL-RE"])
        job.observe(SAMPLE_LOG)
        job.observe(PROGRESS_LOG)
        self.assertEqual(job.info()["progress"], 2)
        job.observe(SAMPLE_LOG)
        self.assertEqual(job.info()["progress"], 2)

    def test_overall_progress_does_not_drop_when_next_stream_starts(self):
        job = app_module.Job("x", ["N_m3u8DL-RE"])
        job.observe(SAMPLE_LOG)
        job.observe("Vid 1920x1080 | 5644 Kbps | 2 | 25 --- 100/100 100.00% done\n")
        self.assertEqual(job.info()["progress"], 25)
        job.observe("Aud 640 Kbps | Surround | eng | F801CH --- 0/100 0.00%\n")
        self.assertEqual(job.info()["progress"], 25)
        job.observe("Aud 640 Kbps | Surround | eng | F801CH --- 50/100 50.00%\n")
        self.assertEqual(job.info()["progress"], 37)

    def test_segmented_progress_updates_one_track_row(self):
        job = app_module.Job("x", ["N_m3u8DL-RE"])
        first = (
            "Vid 1920x1080 | 5971 Kbps | 23.976 (1/14) Downloading "
            + "━" * 30
            + " 171/198 86.36% 1015.41MB/1.15GB 30.57MBps 00:00:02"
        )
        last = (
            "Vid 1920x1080 | 5971 Kbps | 23.976 (14/14) Downloading "
            + "━" * 30
            + " 197/198 99.52% 1017.37MB/1.02GB 678.09KBps 00:00:00"
        )
        job.observe(first + "\n")
        job.observe(last + "\n")
        video = job.info()["progress_streams"]["video"]
        self.assertEqual(len(video), 1)
        self.assertEqual(video[0]["percent"], 100.0)
        self.assertNotIn("(1/14)", video[0]["text"])
        self.assertNotIn("(14/14)", video[0]["text"])

    def test_merging_lines_are_ignored(self):
        self.assertIsNone(app_module.parse_progress_line(MERGING_LOG.splitlines()[1]))
        log_filter = app_module.LogFilter()
        output = log_filter.feed(MERGING_LOG + "INFO : Done\n")
        self.assertNotIn("Merging", output)
        self.assertNotIn("4.17%", output)
        self.assertNotIn("95.55%", output)
        self.assertIn("Done", output)

    def test_decrypting_status_lines_are_ignored(self):
        self.assertIsNone(app_module.parse_progress_line(DECRYPTING_LOG.splitlines()[1]))
        log_filter = app_module.LogFilter()
        output = log_filter.feed(DECRYPTING_LOG)
        self.assertIn("Decrypting using MP4DECRYPT", output)
        self.assertNotIn("Decrypting ━", output)

    def test_processing_completed_status_lines_are_ignored(self):
        log_filter = app_module.LogFilter()
        output = log_filter.feed(PROCESSING_LOG)
        self.assertNotIn("Processing completed", output)
        self.assertNotIn("Finalizing", output)
        self.assertIn("Type: cenc", output)

    def test_duplicate_progress_rows_are_merged(self):
        job = app_module.Job("x", ["N_m3u8DL-RE"])
        job.observe("Vid 1920x1080 | en | h264 --- 108/1000 10.82% 1.23MB/s\n")
        job.observe("Vid 1920x1080 | en | h264 --- 109/1000 10.92% 1.23MB/s\n")
        info = job.info()
        self.assertEqual(len(info["progress_streams"]["video"]), 1)
        self.assertEqual(info["progress_streams"]["video"][0]["current"], 109)
        self.assertEqual(info["active_stream"]["kind"], "video")

    def test_near_complete_progress_is_normalized_to_100(self):
        job = app_module.Job("x", ["N_m3u8DL-RE"])
        job.observe("Vid 1920x1080 | en | h264 --- 999/1000 99.90% 1.23MB/s\n")
        info = job.info()
        self.assertEqual(info["progress_streams"]["video"][0]["percent"], 100.0)
        self.assertEqual(info["active_stream"]["percent"], 100.0)

    def test_selected_streams_block_resets_progress(self):
        job = app_module.Job("x", ["N_m3u8DL-RE"])
        job.observe("INFO : Selected streams:\n")
        job.observe("Vid 1920x1080 | en | h264 --- 108/1000 10.82% 1.23MB/s\n")
        self.assertEqual(len(job.info()["progress_streams"]["video"]), 1)
        job.observe("INFO : Selected streams:\n")
        info = job.info()
        self.assertEqual(info["progress_streams"]["video"], [])
        self.assertIsNone(info["active_stream"])

    def test_active_stream_is_the_one_that_advances(self):
        job = app_module.Job("x", ["N_m3u8DL-RE"])
        job.observe(
            "Vid 1920x1080 | en | h264 --- 0/100 0.00%\n"
            "Aud 192 Kbps | Stereo | eng --- 0/100 0.00%\n"
            "Sub nld | Nederlands --- 0/100 0.00%\n"
        )
        job.observe(
            "Vid 1920x1080 | en | h264 --- 5/100 5.00%\n"
            "Aud 192 Kbps | Stereo | eng --- 0/100 0.00%\n"
            "Sub nld | Nederlands --- 0/100 0.00%\n"
        )
        active = job.info()["active_stream"]
        self.assertEqual(active["kind"], "video")
        self.assertEqual(active["current"], 5)

    def test_completed_stream_stays_visible_until_next_stream_advances(self):
        job = app_module.Job("x", ["N_m3u8DL-RE"])
        job.observe("Vid 1920x1080 | en | h264 --- 10/10 100.00%\n")
        active = job.info()["active_stream"]
        self.assertEqual(active["kind"], "video")
        self.assertEqual(active["percent"], 100.0)
        job.observe("Aud 192 Kbps | Stereo | eng --- 0/100 0.00%\n")
        active = job.info()["active_stream"]
        self.assertEqual(active["kind"], "video")
        job.observe("Aud 192 Kbps | Stereo | eng --- 5/100 5.00%\n")
        active = job.info()["active_stream"]
        self.assertEqual(active["kind"], "audio")
        self.assertEqual(active["current"], 5)

    def test_finish_phase_clears_progress_state(self):
        job = app_module.Job("x", ["N_m3u8DL-RE"])
        job.observe("Vid 1920x1080 | en | h264 --- 108/1000 10.82% 1.23MB/s\n")
        self.assertEqual(len(job.info()["progress_streams"]["video"]), 1)
        job.status = "done"
        job.finish_phase()
        info = job.info()
        self.assertEqual(info["progress"], 100)
        self.assertEqual(info["progress_streams"], {"video": [], "audio": [], "subtitle": []})
        self.assertIsNone(info["active_stream"])

    def _youtube_job(self):
        return app_module.YoutubeJob(
            "https://youtu.be/x",
            ["yt-dlp"],
            "Title",
            {"quality": "best", "audio": "best", "subtitles": "embed"},
            app_module.DOWNLOAD_DIR,
            "Title CrFX",
            None,
        )

    def test_youtube_progress_tracks_separate_downloads(self):
        job = self._youtube_job()
        for line in [
            "[info] x: Downloading subtitles: nl, en",
            "[info] x: Downloading 1 format(s): 399+251",
            "[download] Destination: Title CrFX.en.vtt",
            "[download]   12.44KiB at 1.44MiB/s (00:00:00)",
            "[download] Destination: Title CrFX.f399.mp4",
            "[download]  42.5% of   50.00MiB at 2.00MiB/s ETA 00:20",
            "[download] Destination: Title CrFX.f251.webm",
            "[download]  10.0% of   5.00MiB at 1.00MiB/s ETA 00:04",
        ]:
            job.observe_youtube(line)
        info = job.info()
        self.assertEqual([item["label"] for item in info["progress_streams"]["video"]], ["Video f399"])
        self.assertEqual([item["label"] for item in info["progress_streams"]["audio"]], ["Audio f251"])
        self.assertEqual([item["label"] for item in info["progress_streams"]["subtitle"]], ["Ondertitel en"])
        self.assertAlmostEqual(info["progress_streams"]["video"][0]["percent"], 42.5)
        self.assertAlmostEqual(info["progress_streams"]["audio"][0]["percent"], 10.0)
        self.assertEqual(info["active_stream"]["kind"], "audio")
        self.assertGreater(info["progress"], 0)

    def test_youtube_progress_rows_reset_on_new_format_list(self):
        job = self._youtube_job()
        job.observe_youtube("[download] Destination: Title CrFX.f399.mp4")
        job.observe_youtube("[download]  50.0% of   50.00MiB at 2.00MiB/s ETA 00:20")
        self.assertTrue(job.info()["progress_streams"]["video"])
        job.observe_youtube("[info] y: Downloading 1 format(s): 137+140")
        info = job.info()
        self.assertEqual(info["progress_streams"]["video"], [])
        self.assertIsNone(info["active_stream"])


class ArchiveTests(unittest.TestCase):
    def test_finished_job_log_can_be_reopened_and_cleared(self):
        job = app_module.Job("N_m3u8DL-RE example", ["N_m3u8DL-RE"])
        job.append_log("INFO : Example line\n")
        job.close_log()
        job.status = "done"
        job.finish_phase()
        app_module.write_archived_info(job)
        log_file = app_module.log_file_path(job.id)
        metadata_file = app_module.metadata_file_path(job.id)
        self.assertTrue(log_file.is_file())
        self.assertTrue(metadata_file.is_file())
        with app_module.app.test_client() as client:
            self.assertEqual(client.get(f"/log/{job.id}").status_code, 200)
            detail = client.get(f"/api/jobs/{job.id}").get_json()
            self.assertTrue(detail["archived"])
            jobs = client.get("/api/jobs").get_json()
            self.assertIn(job.id, [item["id"] for item in jobs])
            stream = client.get(f"/api/jobs/{job.id}/stream").get_data(as_text=True)
            self.assertIn("Example line", stream)
            self.assertIn("event: end", stream)
            self.assertEqual(client.delete("/api/jobs").status_code, 200)
            self.assertEqual(client.get(f"/log/{job.id}").status_code, 404)
        self.assertFalse(log_file.exists())
        self.assertFalse(metadata_file.exists())

    def test_append_log_removes_ansi_sequences(self):
        job = app_module.Job("N_m3u8DL-RE ansi", ["N_m3u8DL-RE"])
        job.append_log("\x1b[97mHallo\x1b[0m\n")
        job.close_log()
        self.assertEqual(app_module.log_file_path(job.id).read_text(encoding="utf-8"), "Hallo\n")

    def test_finished_live_job_uses_saved_log(self):
        job = app_module.Job("N_m3u8DL-RE live", ["N_m3u8DL-RE"])
        job.append_log("INFO : Saved live line\n")
        job.close_log()
        job.status = "done"
        job.finish_phase()
        app_module.write_archived_info(job)
        app_module._jobs[job.id] = job
        self.addCleanup(app_module._jobs.pop, job.id, None)
        self.addCleanup(lambda: app_module.metadata_file_path(job.id).unlink(missing_ok=True))
        self.addCleanup(lambda: app_module.log_file_path(job.id).unlink(missing_ok=True))
        with app_module.app.test_client() as client:
            stream = client.get(f"/api/jobs/{job.id}/stream").get_data(as_text=True)
        self.assertIn("Saved live line", stream)

    def test_job_log_endpoint_returns_polled_log_and_status(self):
        job = app_module.Job("N_m3u8DL-RE poll", ["N_m3u8DL-RE"])
        job.append_log("INFO : Polled line\n")
        job.close_log()
        job.status = "running"
        app_module._jobs[job.id] = job
        self.addCleanup(app_module._jobs.pop, job.id, None)
        self.addCleanup(lambda: app_module.log_file_path(job.id).unlink(missing_ok=True))
        with app_module.app.test_client() as client:
            response = client.get(f"/api/jobs/{job.id}/log")
            self.assertEqual(response.status_code, 200)
            data = response.get_json()
        self.assertIn("Polled line", data["log"])
        self.assertEqual(data["info"]["id"], job.id)
        self.assertEqual(data["info"]["status"], "running")

    def test_tagged_archived_log_and_metadata_remain_readable(self):
        job_id = "abc123def456"
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(
            app_module, "LOG_DIR", Path(directory)
        ):
            logs = Path(directory)
            (logs / f"{job_id} CrFX.log").write_text(
                "INFO : Tagged line\n", encoding="utf-8"
            )
            (logs / f"{job_id} CrFX.json").write_text(
                json.dumps({"id": job_id, "status": "done", "archived": True}),
                encoding="utf-8",
            )
            self.assertEqual(
                app_module.find_log_file(job_id).name, f"{job_id} CrFX.log"
            )
            self.assertEqual(
                app_module.find_metadata_file(job_id).name, f"{job_id} CrFX.json"
            )
            self.assertEqual(
                [path.name for path in app_module.job_log_paths(job_id)],
                [f"{job_id}.log", f"{job_id} CrFX.log"],
            )
            self.assertEqual(app_module.read_archived_info(job_id)["id"], job_id)
            self.assertIn(job_id, [item["id"] for item in app_module.all_job_infos()])
            with app_module.app.test_client() as client:
                self.assertIn(
                    "Tagged line",
                    client.get(f"/api/jobs/{job_id}/log").get_json()["log"],
                )
                self.assertIn(
                    "Tagged line",
                    client.get(f"/api/jobs/{job_id}/stream").get_data(as_text=True),
                )
                self.assertEqual(client.get(f"/log/{job_id}").status_code, 200)
                self.assertEqual(client.delete("/api/jobs").status_code, 200)
            self.assertFalse((logs / f"{job_id} CrFX.log").exists())
            self.assertFalse((logs / f"{job_id} CrFX.json").exists())

    def test_unshackle_tags_leave_hidden_log_dir_untouched(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            logs = root / ".logs"
            logs.mkdir()
            job_id = "abc123def456"
            log_file = logs / f"{job_id}.log"
            meta_file = logs / f"{job_id}.json"
            log_file.write_text("INFO : Keep me\n", encoding="utf-8")
            meta_file.write_text(json.dumps({"id": job_id}), encoding="utf-8")
            output = root / "Film.mkv"
            output.write_bytes(b"x")
            job = app_module.UnshackleJob(
                ["N_m3u8DL-RE", "https://example.com/index.mpd"],
                "test",
                "Film",
                None,
                None,
            )
            with (
                mock.patch.object(app_module, "DOWNLOAD_DIR", root),
                mock.patch.object(app_module, "LOG_DIR", logs),
                mock.patch.object(
                    app_module, "load_settings", return_value={"uploader_tag": "CrFX"}
                ),
            ):
                job.apply_unshackle_tags()
            self.assertTrue(log_file.is_file())
            self.assertEqual(log_file.read_text(encoding="utf-8"), "INFO : Keep me\n")
            self.assertTrue(meta_file.is_file())
            self.assertTrue((root / "Film CrFX.mkv").is_file())

    def test_clear_history_preserves_probe_job_logs(self):
        job = app_module.Job("N_m3u8DL-RE probe", ["N_m3u8DL-RE"], probe_streams=True)
        job.status = "needs_selection"
        app_module._jobs[job.id] = job
        job.append_log("INFO : Selected streams\n")
        self.addCleanup(app_module._jobs.pop, job.id, None)
        self.addCleanup(lambda: app_module.log_file_path(job.id).unlink(missing_ok=True))
        self.addCleanup(job.close_log)
        with app_module.app.test_client() as client:
            self.assertEqual(client.delete("/api/jobs").status_code, 200)
        self.assertIn(job.id, app_module._jobs)
        self.assertTrue(app_module.log_file_path(job.id).is_file())

    def test_clear_history_preserves_running_job_logs(self):
        job = app_module.Job("N_m3u8DL-RE running", ["N_m3u8DL-RE"])
        app_module._jobs[job.id] = job
        job.append_log("INFO : Still running\n")
        self.addCleanup(app_module._jobs.pop, job.id, None)
        self.addCleanup(lambda: app_module.log_file_path(job.id).unlink(missing_ok=True))
        self.addCleanup(job.close_log)
        with app_module.app.test_client() as client:
            self.assertEqual(client.delete("/api/jobs").status_code, 200)
        self.assertIn(job.id, app_module._jobs)
        self.assertTrue(app_module.log_file_path(job.id).is_file())


class AdFilterTests(unittest.TestCase):
    def test_explicit_subtitle_selector_is_preserved(self):
        command = 'N_m3u8DL-RE.exe "https://example.com/index.mpd" -sv best -sa for=all -ss lang=nld'
        with mock.patch.object(app_module, "fetch_manifest_text", return_value=None):
            argv = app_module.parse_command(command)
        self.assertEqual(argv[argv.index("-ss") + 1], "lang=nld")
        self.assertNotIn("-ds", argv)
        self.assertNotIn("-da", argv)
        self.assertNotIn("-dv", argv)
        self.assertIn("--ad-keyword", argv)

    def test_subtitle_language_zzz_filter_is_removed(self):
        command = (
            'N_m3u8DL-RE.exe "https://example.com/index.mpd?'
            'aws.manifestfilter=subtitle_language%3Azzz%3Btrickplay_type%3Anone%3Baudio_codec%3AAACL" '
            '--save-name test'
        )
        with mock.patch.object(app_module, "fetch_manifest_text", return_value=None):
            argv = app_module.parse_command(command)
        source = argv[1]
        self.assertNotIn("subtitle_language", source)
        self.assertIn("trickplay_type%3Anone", source)
        self.assertIn("audio_codec%3AAACL", source)

    def test_other_subtitle_language_filter_is_preserved(self):
        command = (
            'N_m3u8DL-RE.exe "https://example.com/index.mpd?'
            'aws.manifestfilter=subtitle_language%3Anld%3Btrickplay_type%3Anone"'
        )
        with mock.patch.object(app_module, "fetch_manifest_text", return_value=None):
            argv = app_module.parse_command(command)
        self.assertIn("subtitle_language%3Anld", argv[1])

    def test_empty_manifestfilter_is_removed(self):
        command = (
            'N_m3u8DL-RE.exe "https://example.com/index.mpd?'
            'aws.manifestfilter=subtitle_language%3Azzz&foo=bar"'
        )
        with mock.patch.object(app_module, "fetch_manifest_text", return_value=None):
            argv = app_module.parse_command(command)
        self.assertNotIn("aws.manifestfilter", argv[1])
        self.assertIn("foo=bar", argv[1])


class ResolutionFallbackTests(unittest.TestCase):
    MPD = """<MPD>
      <Period id="main">
        <AdaptationSet mimeType="video/mp4">
          <Representation id="v540" width="960" height="540" />
          <Representation id="v360" width="640" height="360" />
        </AdaptationSet>
        <AdaptationSet mimeType="audio/mp4">
          <Representation id="a" width="1280" height="720" />
        </AdaptationSet>
      </Period>
      <Period id="ad">
        <BaseURL>https://dai.google.com/segments/redirect/ad.mpd</BaseURL>
        <AdaptationSet mimeType="video/mp4">
          <Representation id="ad720" width="1280" height="720" />
        </AdaptationSet>
      </Period>
    </MPD>"""
    HLS = """#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=1441490,RESOLUTION=720x1280,CODECS="hvc1.1.6.L93.90"
hevc_720p/video.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=905663,RESOLUTION=480x854,CODECS="hvc1.1.6.L90.90"
hevc_480p/video.m3u8
"""

    def test_manifest_widths_ignore_audio_and_ad_periods(self):
        self.assertEqual(app_module.parse_manifest_video_widths(self.MPD), [640, 960])

    def test_hls_resolutions_parse_width_and_height(self):
        self.assertEqual(
            app_module.parse_manifest_video_resolutions(self.HLS),
            [(480, 854), (720, 1280)],
        )

    def test_parse_command_maps_requested_width_to_portrait_hls(self):
        command = (
            'N_m3u8DL-RE.exe "https://example.com/playlist.m3u8" '
            '"-sv" "res=^1280x"'
        )
        with (
            mock.patch.object(app_module, "fetch_manifest_text", return_value=self.HLS),
            mock.patch.object(
                app_module,
                "load_settings",
                return_value=dict(app_module.DEFAULT_SETTINGS),
            ),
        ):
            argv = app_module.parse_command(command)
        self.assertEqual(app_module.option_value(argv, "-sv"), "res=^720x")

    def test_parse_command_falls_back_to_lower_resolution(self):
        command = (
            'N_m3u8DL-RE.exe "https://example.com/index.mpd" '
            '"-sv" "res=^1280x:for=best"'
        )
        with (
            mock.patch.object(app_module, "fetch_manifest_text", return_value=self.MPD),
            mock.patch.object(
                app_module,
                "load_settings",
                return_value=dict(app_module.DEFAULT_SETTINGS),
            ),
        ):
            argv = app_module.parse_command(command)
        self.assertEqual(app_module.option_value(argv, "-sv"), "res=^960x:for=best")

    def test_fallback_video_width_keeps_exact_match(self):
        self.assertEqual(
            app_module.fallback_video_width("res=^1280x:for=best", [640, 960, 1280]),
            "res=^1280x:for=best",
        )

    def test_fallback_video_width_uses_lowest_when_nothing_is_lower(self):
        self.assertEqual(
            app_module.fallback_video_width("res=^768x:for=best", [1280, 1920]),
            "res=^1280x:for=best",
        )


class DecryptionKeyTests(unittest.TestCase):
    BASE = 'N_m3u8DL-RE.exe "https://example.com/index.mpd"'
    KEY_ONE = "0123456789abcdef0123456789abcdef"
    KEY_TWO = "fedcba9876543210fedcba9876543210"
    KID_ONE = "e315a0db6aae3454b95b8de43f650393"
    KID_TWO = "d2de49accc243ea79af5ba0213cf7608"

    def parse(self, command):
        with mock.patch.object(app_module, "fetch_manifest_text", return_value=None):
            return app_module.parse_command(command)

    def key_values(self, argv):
        return [argv[index + 1] for index, token in enumerate(argv) if token == "--key"]

    def test_single_kid_key_is_converted_to_bare_key(self):
        argv = self.parse(f"{self.BASE} --key {self.KID_ONE}:{self.KEY_ONE}")
        self.assertEqual(self.key_values(argv), [self.KEY_ONE])

    def test_multiple_distinct_keys_are_preserved(self):
        argv = self.parse(
            f"{self.BASE} --key {self.KID_ONE}:{self.KEY_ONE} "
            f"--key {self.KID_TWO}:{self.KEY_TWO}"
        )
        self.assertEqual(
            self.key_values(argv),
            [f"{self.KID_ONE}:{self.KEY_ONE}", f"{self.KID_TWO}:{self.KEY_TWO}"],
        )

    def test_duplicate_key_materials_are_collapsed(self):
        argv = self.parse(
            f"{self.BASE} --key {self.KID_ONE}:{self.KEY_ONE} "
            f"--key {self.KID_TWO}:{self.KEY_ONE}"
        )
        self.assertEqual(self.key_values(argv), [self.KEY_ONE])

    def test_decryption_key_kids_are_normalized(self):
        argv = self.parse(
            f"{self.BASE} --key {self.KID_ONE}:{self.KEY_ONE} "
            f"--key {self.KID_TWO.upper()}:{self.KEY_TWO}"
        )
        self.assertEqual(
            app_module.decryption_key_kids(argv), {self.KID_ONE, self.KID_TWO}
        )

    def test_manifest_kid_map_maps_representation_ids(self):
        argv = self.parse(f"{self.BASE} --key {self.KID_ONE}:{self.KEY_ONE}")
        manifest = (
            "<MPD xmlns:cenc='urn:mpeg:cenc:2013'><Period><AdaptationSet>"
            f"<Representation id='1'><ContentProtection cenc:default_KID='{self.KID_ONE}'/>"
            "</Representation>"
            f"<Representation id='3'><ContentProtection cenc:default_KID='{self.KID_TWO.upper()}'/>"
            "</Representation>"
            "</AdaptationSet></Period></MPD>"
        )
        with mock.patch.object(app_module, "fetch_manifest_text", return_value=manifest):
            result = app_module.manifest_kid_map(argv)
        self.assertEqual(result["1"], {self.KID_ONE})
        self.assertEqual(result["3"], {self.KID_TWO})

    def test_filter_selectors_keeps_only_decryptable_tracks(self):
        streams = [
            app_module.parse_stream_line(
                "Vid Original | 1280x720 | 4528 Kbps | 1 | avc1.4d401f | 358 Segments"
            ),
            app_module.parse_stream_line(
                "Vid Original | 960x540 | 2365 Kbps | 3 | avc1.4d401f | 358 Segments"
            ),
        ]
        result = app_module.filter_selectors_by_keys(
            {"video": "for=all"},
            {"video": streams},
            {"1": {self.KID_ONE}, "3": {self.KID_TWO}},
            {self.KID_TWO},
        )
        self.assertEqual(result["video"], "id=^(3)$:for=all")

    def test_filter_selectors_picks_best_decryptable_video(self):
        streams = [
            app_module.parse_stream_line(
                "Vid Original | 1920x1080 | 8000 Kbps | 1 | avc1.640028 | 358 Segments"
            ),
            app_module.parse_stream_line(
                "Vid Original | 1280x720 | 4528 Kbps | 3 | avc1.4d401f | 358 Segments"
            ),
            app_module.parse_stream_line(
                "Vid Original | 960x540 | 2365 Kbps | 5 | avc1.4d401f | 358 Segments"
            ),
        ]
        result = app_module.filter_selectors_by_keys(
            {"video": "res=^1920x"},
            {"video": streams},
            {"1": {self.KID_ONE}, "3": {self.KID_TWO}, "5": {self.KID_TWO}},
            {self.KID_TWO},
        )
        self.assertEqual(result["video"], "id=^(3)$:for=all")


class KeyDatabaseTests(unittest.TestCase):
    KID = "e315a0db6aae3454b95b8de43f650393"
    KEY = "0123456789abcdef0123456789abcdef"
    KID_TWO = "d2de49accc243ea79af5ba0213cf7608"
    KEY_TWO = "fedcba9876543210fedcba9876543210"

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "keys.json"
        patcher = mock.patch.object(app_module, "KEY_DB_FILE", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_save_key_pair_only_stores_coupled_values(self):
        app_module.save_key_pair("Film", self.KID, self.KEY)
        app_module.save_key_pair("Film", self.KID_TWO, "")
        app_module.save_key_pair("   ", self.KID, self.KEY)
        db = app_module.load_key_db()
        self.assertEqual(list(db["titles"]), ["Film"])
        item = db["titles"]["Film"][0]
        self.assertEqual(item["kid"], self.KID)
        self.assertEqual(item["key"], self.KEY)

    def test_pre_manifest_pairs_are_saved_as_coupled_values(self):
        command = (
            'N_m3u8DL-RE.exe "https://example.com/index.mpd" --save-name "Film" '
            f"--key {self.KID}:{self.KEY} --key {self.KID_TWO}:{self.KEY_TWO}"
        )
        app_module.save_command_key_pairs(command, "Film")
        db = app_module.load_key_db()
        self.assertEqual(
            {item["kid"]: item["key"] for item in db["titles"]["Film"]},
            {self.KID: self.KEY, self.KID_TWO: self.KEY_TWO},
        )

    def test_runtime_discovered_pair_is_saved(self):
        command = 'N_m3u8DL-RE.exe "https://example.com/index.mpd" --save-name "Film"'
        job = app_module.Job(command, shlex.split(command), title_override="Film")
        job.add_decryption_key(self.KID.upper(), self.KEY.upper())
        db = app_module.load_key_db()
        self.assertEqual(db["titles"]["Film"][0]["kid"], self.KID)
        self.assertEqual(db["titles"]["Film"][0]["key"], self.KEY)

    def test_duplicate_kid_key_pair_is_not_stored_twice(self):
        app_module.save_key_pair("Film A", self.KID, self.KEY)
        app_module.save_key_pair("Film B", self.KID.upper(), self.KEY.upper())
        db = app_module.load_key_db()
        self.assertEqual(list(db["titles"]), ["Film A"])
        self.assertEqual(len(db["titles"]["Film A"]), 1)

    def test_stale_title_is_cleaned_on_read(self):
        self.path.write_text(
            json.dumps(
                {
                    "titles": {
                        "Blue Beetle - Netflix S01E01": [
                            {
                                "kid": self.KID,
                                "key": self.KEY,
                                "source": "runtime",
                                "updated_at": 1,
                            }
                        ]
                    }
                }
            ),
            encoding="utf-8",
        )
        db = app_module.load_key_db()
        self.assertEqual(list(db["titles"]), ["Blue Beetle"])
        self.assertEqual(db["titles"]["Blue Beetle"][0]["key"], self.KEY)
        stored = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(list(stored["titles"]), ["Blue Beetle"])

    def test_key_db_api_includes_provider(self):
        app_module.save_key_pair("Film", self.KID, self.KEY)
        app_module.save_key_pair("Serie", self.KID_TWO, self.KEY_TWO, provider="netflix")
        client = app_module.app.test_client()
        response = client.get("/api/keys")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["titles"][0]["title"], "Film")
        self.assertEqual(payload["titles"][0]["keys"][0]["key"], self.KEY)
        self.assertEqual(payload["titles"][0]["keys"][0]["provider"], "other")
        self.assertEqual(payload["titles"][1]["title"], "Serie")
        self.assertEqual(payload["titles"][1]["keys"][0]["provider"], "netflix")
        self.assertEqual(client.get("/api/keys/vcard?title=Film").status_code, 404)

    def test_extract_manifest_url_from_dash_hls_and_command(self):
        mpd = "https://cdn.example.com/vod/manifest.mpd?token=abc"
        m3u8 = "https://dssott.com/abc/master.m3u8?a=1&r=2&v=3&hash=4&e=5"
        self.assertEqual(
            app_module.extract_manifest_url(
                f'N_m3u8DL-RE.exe "{mpd}" --key {self.KID}:{self.KEY}'
            ),
            mpd,
        )
        self.assertEqual(
            app_module.extract_manifest_url(
                [
                    "N_m3u8DL-RE.exe",
                    "--header",
                    "Authorization: Bearer xxx",
                    m3u8,
                ]
            ),
            "https://dssott.com/abc/master.m3u8?e=5",
        )
        self.assertEqual(
            app_module.extract_manifest_url(
                'N_m3u8DL-RE.exe "https://example.com/api/GetPlaybackResources?title=x" '
                f'--key {self.KID}:{self.KEY}'
            ),
            "",
        )
        self.assertEqual(app_module.extract_manifest_url(""), "")
        self.assertEqual(app_module.extract_manifest_url('N_m3u8DL-RE.exe "https://example.com/a.mpd\x00"'), "")

    def test_key_db_stores_manifest_and_exposes_it_in_api(self):
        mpd = "https://cdn.example.com/vod/manifest.mpd?token=abc"
        command = (
            f'N_m3u8DL-RE.exe "{mpd}" --save-name "Film" '
            f"--key {self.KID}:{self.KEY} --key {self.KID_TWO}:{self.KEY_TWO}"
        )
        app_module.save_command_key_pairs(command, "Film")
        db = app_module.load_key_db()
        self.assertEqual(
            [item["manifest"] for item in db["titles"]["Film"]],
            [mpd, mpd],
        )
        payload = app_module.app.test_client().get("/api/keys").get_json()
        self.assertEqual(
            [item["manifest"] for item in payload["titles"][0]["keys"]],
            [mpd, mpd],
        )

    def test_manifest_is_backfilled_on_existing_pair_and_runtime_key(self):
        app_module.save_key_pair("Film", self.KID, self.KEY)
        self.assertEqual(app_module.load_key_db()["titles"]["Film"][0]["manifest"], "")
        m3u8 = "https://cdn.example.com/hls/master.m3u8?token=xyz"
        command = (
            f'N_m3u8DL-RE.exe "{m3u8}" --save-name "Film" '
            f"--key {self.KID}:{self.KEY}"
        )
        app_module.save_command_key_pairs(command, "Film")
        self.assertEqual(
            app_module.load_key_db()["titles"]["Film"][0]["manifest"], m3u8
        )
        job = app_module.Job(command, shlex.split(command), title_override="Runtime Film")
        job.add_decryption_key(self.KID_TWO.upper(), self.KEY_TWO.upper())
        item = app_module.load_key_db()["titles"]["Runtime Film"][0]
        self.assertEqual(item["kid"], self.KID_TWO)
        self.assertEqual(item["manifest"], m3u8)

    def test_key_db_keys_for_job_matches_title_or_manifest(self):
        mpd = "https://cdn.example.com/vod/manifest.mpd"
        app_module.save_key_pair("VRT Film", self.KID, self.KEY, manifest=mpd)
        app_module.save_key_pair("Andere Film", self.KID_TWO, self.KEY_TWO)
        self.assertEqual(
            app_module.key_db_keys_for_job("VRT Film"), {self.KID: self.KEY}
        )
        self.assertEqual(
            app_module.key_db_keys_for_job("Andere Titel", manifest=mpd),
            {self.KID: self.KEY},
        )
        self.assertEqual(app_module.key_db_keys_for_job("Onbekend", manifest=""), {})


class PlayReadyResolverTests(unittest.TestCase):
    BASE = 'N_m3u8DL-RE.exe "https://example.com/index.mpd"'
    KID_ONE = "e315a0db6aae3454b95b8de43f650393"
    KID_TWO = "d2de49accc243ea79af5ba0213cf7608"
    KEY_ONE = "0123456789abcdef0123456789abcdef"
    KEY_TWO = "fedcba9876543210fedcba9876543210"

    @staticmethod
    def _pro(kid_hex, version="4.1.0.0"):
        value = base64.b64encode(uuid.UUID(kid_hex).bytes_le).decode("ascii")
        if version.startswith("4.0"):
            xml = (
                '<WRMHEADER version="4.0.0.0"><DATA>'
                f"<KID>{value}</KID>"
                "<PROTECTINFO><ALGID>AESCTR</ALGID></PROTECTINFO>"
                "</DATA></WRMHEADER>"
            )
        elif version.startswith("4.2"):
            xml = (
                '<WRMHEADER version="4.2.0.0"><DATA><PROTECTINFO>'
                f'<KIDS><KID VALUE="{value}" ALGID="AESCTR"/></KIDS>'
                "</PROTECTINFO></DATA></WRMHEADER>"
            )
        else:
            xml = (
                '<WRMHEADER version="4.1.0.0"><DATA><PROTECTINFO>'
                f'<KID VALUE="{value}" ALGID="AESCTR"/>'
                "</PROTECTINFO></DATA></WRMHEADER>"
            )
        raw = xml.encode("utf-16-le")
        record = struct.pack("<HH", 1, len(raw)) + raw
        pro = struct.pack("<I", 4 + 2 + len(record)) + struct.pack("<H", 1) + record
        return base64.b64encode(pro).decode("ascii")

    def _hls_line(self, kid_hex, version="4.1.0.0", keyformat="com.microsoft.playready"):
        return (
            "#EXT-X-SESSION-KEY:METHOD=SAMPLE-AES-CTR,"
            f'KEYFORMAT="{keyformat}",KEYFORMATVERSIONS="1",'
            'URI="data:text/plain;charset=UTF-16;base64,'
            + self._pro(kid_hex, version)
            + '"'
        )

    def test_parse_hls_playready_tracks_extracts_kid(self):
        for version in ("4.0.0.0", "4.1.0.0", "4.2.0.0"):
            with self.subTest(version=version):
                text = "#EXTM3U\n" + self._hls_line(self.KID_ONE, version) + "\n"
                tracks = app_module.parse_playready_tracks(text)
                self.assertEqual(len(tracks), 1)
                self.assertEqual(tracks[0]["kid"], self.KID_ONE)

    def test_parse_hls_playready_tracks_skips_widevine_keyformat(self):
        text = (
            "#EXTM3U\n"
            + self._hls_line(
                self.KID_ONE,
                keyformat="urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed",
            )
            + "\n"
        )
        self.assertEqual(app_module.parse_playready_tracks(text), [])

    def test_parse_hls_attribute_list_handles_quoted_commas(self):
        attributes = app_module.parse_hls_attribute_list(
            'METHOD=SAMPLE-AES-CTR,KEYFORMAT="com.microsoft.playready",URI="data:x"'
        )
        self.assertEqual(attributes["METHOD"], "SAMPLE-AES-CTR")
        self.assertEqual(attributes["KEYFORMAT"], "com.microsoft.playready")
        self.assertEqual(attributes["URI"], "data:x")

    def _variant(self, kid_hex):
        return (
            "#EXTM3U\n"
            + self._hls_line(kid_hex).replace("#EXT-X-SESSION-KEY", "#EXT-X-KEY")
            + "\n"
        )

    def test_hls_sub_playlist_urls_skips_subtitles(self):
        master = (
            "#EXTM3U\n"
            '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",LANGUAGE="nl",URI="audio.m3u8"\n'
            '#EXT-X-MEDIA:TYPE=SUBTITLES,GROUP-ID="s",LANGUAGE="nl",URI="subs.m3u8"\n'
            "#EXT-X-STREAM-INF:BANDWIDTH=1,RESOLUTION=1280x720\n"
            "video/index.m3u8\n"
        )
        urls = app_module._hls_sub_playlist_urls(
            master, "https://cdn.example.com/path/master.m3u8"
        )
        self.assertEqual(
            urls,
            [
                "https://cdn.example.com/path/audio.m3u8",
                "https://cdn.example.com/path/video/index.m3u8",
            ],
        )

    def test_discover_playready_tracks_reads_variant_playlists(self):
        master_url = "https://cdn.example.com/path/master.m3u8"
        audio_url = "https://cdn.example.com/path/audio.m3u8"
        video_url = "https://cdn.example.com/path/video.m3u8"
        texts = {
            master_url: (
                "#EXTM3U\n"
                '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",URI="audio.m3u8"\n'
                "#EXT-X-STREAM-INF:BANDWIDTH=1\nvideo.m3u8\n"
            ),
            audio_url: self._variant(self.KID_ONE),
            video_url: self._variant(self.KID_TWO),
        }
        with mock.patch.object(
            app_module,
            "fetch_manifest_text",
            side_effect=lambda url, headers: texts.get(url),
        ):
            tracks, _ = app_module.discover_playready_tracks([master_url])
        self.assertEqual(
            {track["kid"] for track in tracks}, {self.KID_ONE, self.KID_TWO}
        )

    def test_playready_kids_from_pssh_ignores_custom_kids_when_key_ids(self):
        custom_value = base64.b64encode(uuid.UUID(self.KID_TWO).bytes_le).decode("ascii")
        header = mock.Mock()
        header.key_ids = [mock.Mock(value=uuid.UUID(self.KID_ONE))]
        header.dumps.return_value = (
            '<WRMHEADER version="4.0.0.0"><DATA><PROTECTINFO><KEYLEN>16</KEYLEN>'
            "<ALGID>AESCTR</ALGID></PROTECTINFO><KID>x</KID><CUSTOMATTRIBUTES>"
            '<KIDS><KID ALGID="AESCTR" VALUE="'
            + custom_value
            + '"></KID></KIDS></CUSTOMATTRIBUTES></DATA></WRMHEADER>'
        )
        pssh = mock.Mock(wrm_headers=[header])
        with mock.patch("pyplayready.system.pssh.PSSH", return_value=pssh):
            kids = app_module._playready_kids_from_pssh("AAAA")
        self.assertEqual(kids, [self.KID_ONE])
        self.assertNotIn(self.KID_TWO, kids)

    def test_discover_playready_tracks_merges_master_and_variant_keys(self):
        master_url = "https://cdn.example.com/path/master.m3u8"
        video_url = "https://cdn.example.com/path/video.m3u8"
        texts = {
            master_url: (
                "#EXTM3U\n"
                + self._hls_line(self.KID_ONE)
                + "\n#EXT-X-STREAM-INF:BANDWIDTH=1\nvideo.m3u8\n"
            ),
            video_url: self._variant(self.KID_TWO),
        }
        with mock.patch.object(
            app_module,
            "fetch_manifest_text",
            side_effect=lambda url, headers: texts.get(url),
        ):
            tracks, _ = app_module.discover_playready_tracks([master_url])
        self.assertEqual(
            {track["kid"] for track in tracks}, {self.KID_ONE, self.KID_TWO}
        )

    def test_discover_playready_tracks_prefers_uncorrected_manifest(self):
        corrected = "https://cdn.example.com/path/index_corrected.mpd?token=1"
        original = "https://cdn.example.com/path/index.mpd?token=1"
        manifest = (
            "<MPD xmlns='urn:mpeg:dash:schema:mpd:2011'"
            " xmlns:cenc='urn:mpeg:cenc:2013'><Period><AdaptationSet>"
            "<Representation id='1'>"
            "<ContentProtection schemeIdUri='urn:mpeg:dash:mp4protection:2011'"
            f" cenc:default_KID='{self.KID_ONE}'/>"
            "<ContentProtection schemeIdUri='urn:uuid:9a04f079-9840-4286-ab92-e65be0885f95'>"
            "<cenc:pssh>AAAA</cenc:pssh>"
            "</ContentProtection></Representation>"
            "</AdaptationSet></Period></MPD>"
        )
        seen = []

        def fake_fetch(url, headers):
            seen.append(url)
            return manifest if url == original else None

        with mock.patch.object(
            app_module, "fetch_manifest_text", side_effect=fake_fetch
        ):
            tracks, _ = app_module.discover_playready_tracks(
                ["N_m3u8DL-RE", corrected]
            )
        self.assertEqual([track["kid"] for track in tracks], [self.KID_ONE])
        self.assertEqual(seen, [original])

    def test_manifest_default_kids_prefers_uncorrected_manifest(self):
        corrected = "https://cdn.example.com/path/index_corrected.mpd"
        original = "https://cdn.example.com/path/index.mpd"
        manifest = (
            "<MPD xmlns='urn:mpeg:dash:schema:mpd:2011'"
            " xmlns:cenc='urn:mpeg:cenc:2013'><Period><AdaptationSet>"
            f"<ContentProtection cenc:default_KID='{self.KID_ONE}'/>"
            "</AdaptationSet></Period></MPD>"
        )
        seen = []

        def fake_fetch(url, headers):
            seen.append(url)
            return manifest if url == original else None

        with mock.patch.object(
            app_module, "fetch_manifest_text", side_effect=fake_fetch
        ):
            kids = app_module.manifest_default_kids(["N_m3u8DL-RE", corrected])
        self.assertEqual(kids, [self.KID_ONE])
        self.assertEqual(seen, [original])

    def test_playready_manifest_url_strips_corrected_suffix(self):
        self.assertEqual(
            app_module._playready_manifest_url(
                "https://cdn.example.com/a/index_CORRECTED.mpd?x=1"
            ),
            "https://cdn.example.com/a/index.mpd?x=1",
        )

    def test_playready_license_urls_disney_remap_to_playready_service(self):
        class Header:
            def dumps(self):
                return "<WRMHEADER><DATA></DATA></WRMHEADER>"

        captured = (
            "https://disney.playback.edge.bamgrid.com/widevine/v1/obtain-license"
        )
        with mock.patch.object(app_module, "PLAYREADY_LICENSE_URL", ""):
            urls = app_module._playready_license_urls(
                Header(), {"url": captured}
            )
        self.assertEqual(
            urls[0],
            "https://disney-entertainment.playback.edge.bamgrid.com/"
            "playready/v1/obtain-license.asmx",
        )
        self.assertNotIn(captured, urls)

    def test_playready_license_urls_ignores_non_disney_widevine(self):
        class Header:
            def dumps(self):
                return "<WRMHEADER><DATA></DATA></WRMHEADER>"

        captured = (
            "https://edge.example.com/widevine/v1/obtain-license?token=1"
        )
        with mock.patch.object(app_module, "PLAYREADY_LICENSE_URL", ""):
            urls = app_module._playready_license_urls(
                Header(), {"url": captured}
            )
        self.assertEqual(urls, [])

    def test_playready_license_urls_keeps_raw_when_not_derivable(self):
        class Header:
            def dumps(self):
                return "<WRMHEADER><DATA></DATA></WRMHEADER>"

        captured = "https://lic.example.com/pr/RightsManager.asmx"
        with mock.patch.object(app_module, "PLAYREADY_LICENSE_URL", ""):
            urls = app_module._playready_license_urls(
                Header(), {"url": captured}
            )
        self.assertIn(captured, urls)

    def test_parse_playready_tracks_extracts_kid_and_pssh(self):
        manifest = (
            "<MPD xmlns='urn:mpeg:dash:schema:mpd:2011'"
            " xmlns:cenc='urn:mpeg:cenc:2013'><Period><AdaptationSet>"
            "<Representation id='1'>"
            "<ContentProtection schemeIdUri='urn:mpeg:dash:mp4protection:2011'"
            f" cenc:default_KID='{self.KID_ONE.upper()}'/>"
            "<ContentProtection schemeIdUri='urn:uuid:9a04f079-9840-4286-ab92-e65be0885f95'>"
            "<cenc:pssh>AAAA</cenc:pssh>"
            "</ContentProtection></Representation>"
            "</AdaptationSet></Period></MPD>"
        )
        tracks = app_module.parse_playready_tracks(manifest)
        self.assertEqual(tracks, [{"kid": self.KID_ONE, "pssh": "AAAA"}])

    def test_parse_playready_tracks_inherits_adaptation_set_protection(self):
        manifest = (
            "<MPD xmlns='urn:mpeg:dash:schema:mpd:2011'"
            " xmlns:cenc='urn:mpeg:cenc:2013'><Period><AdaptationSet>"
            "<ContentProtection schemeIdUri='urn:mpeg:dash:mp4protection:2011'"
            f" cenc:default_KID='{self.KID_ONE.upper()}'/>"
            "<ContentProtection schemeIdUri='urn:uuid:9a04f079-9840-4286-ab92-e65be0885f95'>"
            "<cenc:pssh>AAAA</cenc:pssh>"
            "</ContentProtection>"
            "<Representation id='1'/>"
            "</AdaptationSet></Period></MPD>"
        )
        tracks = app_module.parse_playready_tracks(manifest)
        self.assertEqual(tracks, [{"kid": self.KID_ONE, "pssh": "AAAA"}])

    def test_parse_playready_tracks_skips_widevine_only(self):
        manifest = (
            "<MPD xmlns='urn:mpeg:dash:schema:mpd:2011'"
            " xmlns:cenc='urn:mpeg:cenc:2013'><Period><AdaptationSet>"
            "<Representation id='1'>"
            "<ContentProtection schemeIdUri='urn:mpeg:dash:mp4protection:2011'"
            f" cenc:default_KID='{self.KID_ONE}'/>"
            "<ContentProtection schemeIdUri='urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed'>"
            "<cenc:pssh>AAAA</cenc:pssh>"
            "</ContentProtection></Representation>"
            "</AdaptationSet></Period></MPD>"
        )
        self.assertEqual(app_module.parse_playready_tracks(manifest), [])

    def test_normalize_license_auth_drops_invalid(self):
        self.assertIsNone(app_module.normalize_license_auth(None))
        self.assertIsNone(app_module.normalize_license_auth({"headers": {}}))
        result = app_module.normalize_license_auth(
            {
                "url": " u ",
                "headers": {"dt-custom-data": "abc", "x": None},
                "customerID": " customer ",
                "playbackUrl": " https://example.com/GetPlaybackResources?x=1 ",
                "playbackEnvelope": " envelope ",
                "sessionHandoffToken": " handoff ",
                "includeHdcpTestKey": True,
            }
        )
        self.assertEqual(result["url"], "u")
        self.assertEqual(result["headers"], {"dt-custom-data": "abc"})
        self.assertEqual(result["customerID"], "customer")
        self.assertEqual(
            result["playbackUrl"],
            "https://example.com/GetPlaybackResources?x=1",
        )
        self.assertEqual(result["playbackEnvelope"], "envelope")
        self.assertEqual(result["sessionHandoffToken"], "handoff")
        self.assertTrue(result["includeHdcpTestKey"])

    def test_license_headers_add_soapaction_and_override_case_insensitive(self):
        headers = app_module._playready_license_headers(
            {"User-Agent": "UA"},
            {"headers": {"user-agent": "custom", "dt-custom-data": "abc"}},
        )
        self.assertEqual(headers.get("user-agent"), "custom")
        self.assertNotIn("User-Agent", headers)
        self.assertEqual(headers["dt-custom-data"], "abc")
        self.assertEqual(headers["Content-Type"], "text/xml; charset=UTF-8")
        self.assertIn("SOAPAction", headers)

    def test_license_url_reuses_captured_url_for_playready_path(self):
        class Header:
            def dumps(self):
                return (
                    "<WRMHEADER><LA_URL>"
                    "https://lic.example.com/pr/RightsManager.asmx"
                    "</LA_URL></WRMHEADER>"
                )

        header = Header()
        base = "https://lic.example.com/pr/RightsManager.asmx"
        same = base + "?assetId=1"
        self.assertEqual(
            app_module._playready_license_url(header, {"url": same}), same
        )
        self.assertEqual(
            app_module._playready_license_url(
                header, {"url": "https://evil.example.com/pr/RightsManager.asmx"}
            ),
            base,
        )
        self.assertEqual(
            app_module._playready_license_url(
                header, {"url": "https://lic.example.com/pr/widevine/cenc/?x=1"}
            ),
            base,
        )

    def test_wrm_pssh_from_kid_roundtrips(self):
        from pyplayready.system.pssh import PSSH

        pssh = app_module._wrm_pssh_from_kid(self.KID_ONE)
        parsed = PSSH(pssh)
        self.assertEqual(parsed.wrm_headers[0].key_ids[0].value.hex, self.KID_ONE)

    def test_amazon_playready_license_url_rewrites_widevine_endpoint(self):
        auth = {
            "url": (
                "https://atv-ps-eu.primevideo.com/playback/drm-vod/"
                "GetWidevineLicense?asin=B0TEST&customerID=customer"
                "&deviceID=device&deviceTypeID=type&token=secret"
                "&titleId=amzn1.dv.gti.test&nerid=stale"
            )
        }
        url = app_module._amazon_playready_license_url(auth)
        parts = app_module.urlsplit(url)
        query = dict(app_module.parse_qsl(parts.query))
        self.assertEqual(parts.path, "/cdp/catalog/GetPlaybackResources")
        self.assertEqual(query["desiredResources"], "PlayReadyLicense")
        self.assertEqual(query["customerID"], "customer")
        self.assertEqual(query["deviceID"], "device")
        self.assertEqual(query["token"], "secret")
        self.assertNotIn("titleId", query)
        self.assertNotIn("nerid", query)
        self.assertEqual(query["operatingSystemName"], "Windows")
        self.assertEqual(query["operatingSystemVersion"], "10.0")
        self.assertEqual(query["asin"], "B0TEST")

    def test_amazon_playready_license_url_uses_windows_for_hd(self):
        auth = {
            "url": (
                "https://atv-ps-eu.primevideo.com/playback/drm-vod/"
                "GetWidevineLicense?asin=B0TEST&deviceVideoQualityOverride=HD"
            )
        }
        url = app_module._amazon_playready_license_url(auth)
        query = dict(app_module.parse_qsl(app_module.urlsplit(url).query))
        self.assertEqual(query["operatingSystemName"], "Windows")
        self.assertEqual(query["operatingSystemVersion"], "10.0")

    def test_amazon_playready_license_url_adds_asin_from_title_id(self):
        auth = {
            "url": (
                "https://atv-ps-eu.primevideo.com/playback/drm-vod/"
                "GetWidevineLicense?titleId=amzn1.dv.gti.test"
                "&deviceID=device&deviceTypeID=type"
                "&operatingSystemName=Windows&operatingSystemVersion=10.0"
            )
        }
        url = app_module._amazon_playready_license_url(auth)
        query = dict(app_module.parse_qsl(app_module.urlsplit(url).query))
        self.assertEqual(query["asin"], "amzn1.dv.gti.test")
        self.assertNotIn("titleId", query)
        self.assertEqual(query["operatingSystemName"], "Windows")
        self.assertEqual(query["operatingSystemVersion"], "10.0")

    def test_amazon_playready_webplayer_url_preserves_license_capture(self):
        captured = (
            "https://atv-ps-eu.primevideo.com/playback/drm-vod/GetPlayReadyLicense"
            "?deviceID=device&deviceTypeID=type&gascEnabled=true"
            "&marketplaceID=market&uxLocale=nl_NL&firmware=1"
            "&titleId=amzn1.dv.gti.test&nerid=nonce"
        )
        url = app_module._amazon_playready_webplayer_url({"url": captured})
        parts = app_module.urlsplit(url)
        query = dict(app_module.parse_qsl(parts.query))
        self.assertEqual(parts.path, "/playback/drm-vod/GetPlayReadyLicense")
        self.assertEqual(query["titleId"], "amzn1.dv.gti.test")
        self.assertEqual(query["deviceID"], "device")
        self.assertNotEqual(query["nerid"], "nonce")
        self.assertEqual(len(query["nerid"]), 24)

    def test_amazon_playready_webplayer_url_builds_from_playback_resources(self):
        auth = {
            "url": (
                "https://atv-ps-eu.primevideo.com/cdp/catalog/GetPlaybackResources"
                "?asin=B0TEST&deviceID=device&deviceTypeID=type"
                "&marketplaceID=market&uxLocale=nl_NL&firmware=1&nerid=nonce"
            )
        }
        url = app_module._amazon_playready_webplayer_url(auth)
        parts = app_module.urlsplit(url)
        query = dict(app_module.parse_qsl(parts.query))
        self.assertEqual(parts.path, "/playback/drm-vod/GetPlayReadyLicense")
        self.assertEqual(query["titleId"], "B0TEST")
        self.assertNotEqual(query["nerid"], "nonce")
        self.assertEqual(len(query["nerid"]), 24)
        self.assertEqual(query["gascEnabled"], "true")
        self.assertNotIn("desiredResources", query)

    def test_parse_widevine_tracks_inherits_adaptation_set_pssh(self):
        pssh_data = base64.b64encode(
            b"\x12\x10" + uuid.UUID(self.KID_ONE).bytes
        ).decode()
        manifest = (
            "<MPD xmlns='urn:mpeg:dash:schema:mpd:2011'"
            " xmlns:cenc='urn:mpeg:cenc:2013'><Period><AdaptationSet>"
            "<ContentProtection schemeIdUri='urn:mpeg:dash:mp4protection:2011'"
            f" cenc:default_KID='{self.KID_ONE}'/>"
            "<ContentProtection schemeIdUri='urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed'>"
            f"<cenc:pssh>{pssh_data}</cenc:pssh>"
            "</ContentProtection>"
            "<Representation id='1'/>"
            "</AdaptationSet></Period></MPD>"
        )
        tracks = app_module.parse_widevine_tracks(manifest)
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0]["kid"], self.KID_ONE)
        self.assertEqual(base64.b64decode(tracks[0]["pssh"])[4:8], b"pssh")

    def test_widevine_pssh_from_kid_builds_full_box(self):
        pssh = app_module._widevine_pssh_from_kid(self.KID_ONE)
        raw = base64.b64decode(pssh)
        self.assertEqual(raw[4:8], b"pssh")
        self.assertEqual(
            raw[12:28], uuid.UUID(app_module.WIDEVINE_SYSTEM_ID).bytes
        )
        self.assertEqual(app_module._widevine_kid_from_pssh(pssh), self.KID_ONE)

    def test_amazon_widevine_license_url_rewrites_playback_resource(self):
        auth = {
            "url": (
                "https://atv-ps-eu.primevideo.com/playback/drm-vod/"
                "GetWidevineLicense?asin=B0TEST&customerID=customer"
                "&desiredResources=PlayReadyLicense&nerid=nonce"
            )
        }
        url = app_module._amazon_widevine_license_url(auth)
        parts = app_module.urlsplit(url)
        query = dict(app_module.parse_qsl(parts.query))
        self.assertEqual(parts.path, "/cdp/catalog/GetPlaybackResources")
        self.assertEqual(query["desiredResources"], "Widevine2License")
        self.assertEqual(query["customerID"], "customer")
        self.assertEqual(query["asin"], "B0TEST")
        self.assertEqual(query["nerid"], "nonce")

    def test_post_widevine_license_decodes_encoded_response(self):
        url = (
            "https://atv-ps-eu.primevideo.com/cdp/catalog/"
            "GetPlaybackResources?desiredResources=Widevine2License"
        )
        response_text = json.dumps(
            {
                "widevine2License": {
                    "license": base64.b64encode(b"license").decode()
                }
            }
        )
        with mock.patch.object(
            app_module, "_post_amazon_license_request", return_value=response_text
        ) as post_mock:
            result = app_module._post_widevine_license(
                url, b"challenge", {"Accept": "application/json"}
            )
        self.assertEqual(result, b"license")
        body = post_mock.call_args.args[1].decode("utf-8")
        self.assertIn("widevine2Challenge=Y2hhbGxlbmdl", body)
        self.assertIn("includeHdcpTestKeyInLicense=false", body)

    def test_post_amazon_widevine_json_uses_envelope_payload(self):
        url = (
            "https://atv-ps-eu.primevideo.com/playback/drm-vod/"
            "GetWidevineLicense?titleId=amzn1.dv.gti.test"
        )
        response_text = json.dumps(
            {
                "widevineLicense": {
                    "license": base64.b64encode(b"license").decode()
                }
            }
        )
        with mock.patch.object(
            app_module, "_post_amazon_license_request", return_value=response_text
        ) as post_mock:
            result = app_module._post_amazon_widevine_json(
                url,
                b"challenge",
                {"Accept": "application/json"},
                "envelope",
                "handoff",
                True,
            )
        self.assertEqual(result, b"license")
        headers = post_mock.call_args.args[2]
        self.assertEqual(headers["Content-Type"], "text/plain")
        self.assertEqual(headers["Accept"], "*/*")
        body = json.loads(post_mock.call_args.args[1])
        self.assertEqual(body["playbackEnvelope"], "envelope")
        self.assertEqual(body["sessionHandoffToken"], "handoff")
        self.assertTrue(body["includeHdcpTestKey"])
        self.assertNotIn("deviceCapabilityFamily", body)
        self.assertEqual(
            body["licenseChallenge"],
            base64.b64encode(b"challenge").decode(),
        )

    def test_amazon_widevine_webplayer_url_uses_license_endpoint(self):
        auth = {
            "url": (
                "https://atv-ps-eu.primevideo.com/cdp/catalog/"
                "GetPlaybackResources?asin=B0TEST&deviceID=device"
                "&deviceTypeID=type&gascEnabled=true&marketplaceID=market"
                "&uxLocale=nl_NL&firmware=1&nerid=nonce"
            )
        }
        url = app_module._amazon_widevine_webplayer_url(auth)
        parts = app_module.urlsplit(url)
        query = dict(app_module.parse_qsl(parts.query))
        self.assertEqual(parts.path, "/playback/drm-vod/GetWidevineLicense")
        self.assertEqual(query["titleId"], "B0TEST")
        self.assertEqual(query["uxLocale"], "en_US")
        self.assertNotEqual(query["nerid"], "nonce")
        self.assertEqual(len(query["nerid"]), 24)
        self.assertNotIn("desiredResources", query)

    def test_amazon_widevine_webplayer_url_preserves_license_capture(self):
        captured = (
            "https://atv-ps-eu.primevideo.com/playback/drm-vod/GetWidevineLicense"
            "?deviceID=device&deviceTypeID=type&gascEnabled=true"
            "&marketplaceID=market&uxLocale=nl_NL&firmware=1"
            "&titleId=amzn1.dv.gti.test&nerid=nonce"
        )
        url = app_module._amazon_widevine_webplayer_url({"url": captured})
        parts = app_module.urlsplit(url)
        query = dict(app_module.parse_qsl(parts.query))
        self.assertEqual(parts.path, "/playback/drm-vod/GetWidevineLicense")
        self.assertEqual(query["titleId"], "amzn1.dv.gti.test")
        self.assertEqual(query["deviceID"], "device")
        self.assertNotEqual(query["nerid"], "nonce")
        self.assertEqual(len(query["nerid"]), 24)

    def test_widevine_device_candidates_prioritize_recent_system_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = Path(tmp)
            names = [
                "device.wvd",
                "samsung_old_4445_l3.wvd",
                "device-1.wvd",
                "samsung_28917_l3.wvd",
                "samsung_28919_l3.wvd",
            ]
            for name in names:
                (settings / name).write_bytes(b"x")
            with mock.patch.object(app_module, "SETTINGS_DIR", settings):
                candidates = app_module._widevine_device_candidates(
                    str(settings / "device.wvd")
                )
        selected = [path.name for path in candidates]
        self.assertEqual(
            selected[:2], ["samsung_28917_l3.wvd", "samsung_28919_l3.wvd"]
        )
        self.assertNotIn("device.wvd", selected)
        self.assertIn("device-1.wvd", selected)

    def test_amazon_auth_cookie_keeps_only_auth_cookies(self):
        cookie = (
            "session-id=x; ubid-main=u; x-main=v; at-main=a; "
            "ubid-main=u; foo=b"
        )
        self.assertEqual(
            app_module._amazon_auth_cookie(cookie),
            "ubid-main=u; x-main=v; at-main=a",
        )

    def test_amazon_auth_cookie_prefers_marketplace_cookies(self):
        cookie = (
            "ubid-main=u; x-main=v; at-main=a; "
            "ubid-acbde=de; x-acbde=xde; at-acbde=ade; ubid-acbde=de"
        )
        self.assertEqual(
            app_module._amazon_auth_cookie(cookie),
            "ubid-acbde=de; x-acbde=xde; at-acbde=ade",
        )

    def test_amazon_widevine_simple_url_preserves_capture_and_forces_sd(self):
        auth = {
            "url": (
                "https://atv-ps-eu.primevideo.com/cdp/catalog/"
                "GetPlaybackResources?asin=B0TEST&customerID=customer"
                "&desiredResources=PlayReadyLicense&playerType=xp"
                "&deviceVideoQualityOverride=HD"
            )
        }
        cookie = "ubid-acbde=de; x-acbde=xde; at-acbde=ade; session-id=x"
        url = app_module._amazon_widevine_simple_url(auth, cookie)
        parts = app_module.urlsplit(url)
        query = dict(app_module.parse_qsl(parts.query, keep_blank_values=True))
        self.assertEqual(parts.hostname, "atv-ps-eu.primevideo.com")
        self.assertEqual(parts.path, "/cdp/catalog/GetPlaybackResources")
        self.assertEqual(query["asin"], "B0TEST")
        self.assertEqual(query["customerID"], "customer")
        self.assertEqual(query["playerType"], "xp")
        self.assertEqual(query["desiredResources"], "Widevine2License")
        self.assertEqual(query["resourceUsage"], "ImmediateConsumption")
        self.assertEqual(query["deviceDrmOverride"], "CENC")
        self.assertEqual(query["deviceStreamingTechnologyOverride"], "DASH")
        self.assertEqual(query["deviceVideoQualityOverride"], "SD")

    def test_amazon_widevine_simple_url_preserves_main_av_host(self):
        auth = {
            "url": (
                "https://atv-ps.primevideo.com/cdp/catalog/GetPlaybackResources"
                "?asin=B0TEST&desiredResources=Widevine2License"
            )
        }
        cookie = (
            "ubid-main-av=u; x-main-av=v; at-main-av=a; session-id=x"
        )
        url = app_module._amazon_widevine_simple_url(auth, cookie)
        parts = app_module.urlsplit(url)
        query = dict(app_module.parse_qsl(parts.query, keep_blank_values=True))
        self.assertEqual(parts.hostname, "atv-ps.primevideo.com")
        self.assertEqual(query["deviceVideoQualityOverride"], "SD")

    def test_amazon_license_error_exposes_downstream_reason(self):
        payload = {
            "errorsByResource": {
                "Widevine2License": {
                    "errorCode": "PRS.Dependency.DRM.Widevine.UnsupportedCdmVersion",
                    "downstreamReason": "untrusted_device",
                    "message": "Cannot complete request.",
                }
            }
        }
        detail = app_module._amazon_license_error(payload)
        self.assertIn("Cannot complete request.", detail)
        self.assertIn("UnsupportedCdmVersion", detail)
        self.assertIn("untrusted_device", detail)

    def test_post_amazon_widevine_simple_uses_cookie_only(self):
        class Response:
            def read(self, _size):
                return json.dumps(
                    {
                        "widevine2License": {
                            "license": base64.b64encode(b"license").decode()
                        }
                    }
                ).encode()

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        with mock.patch.object(
            app_module.urllib.request,
            "urlopen",
            return_value=Response(),
        ) as urlopen:
            result = app_module._post_amazon_widevine_simple(
                "https://atv-ps-eu.primevideo.com/cdp/catalog/"
                "GetPlaybackResources?desiredResources=Widevine2License",
                b"challenge",
                "ubid-main=u; x-main=v; at-main=a",
            )
        self.assertEqual(result, b"license")
        request = urlopen.call_args.args[0]
        headers = {key.lower(): value for key, value in request.header_items()}
        self.assertEqual(
            headers["cookie"],
            "ubid-main=u; x-main=v; at-main=a",
        )
        self.assertEqual(
            headers["content-type"], "application/x-www-form-urlencoded"
        )
        body = request.data.decode()
        self.assertIn("widevine2Challenge=Y2hhbGxlbmdl", body)
        self.assertIn("includeHdcpTestKeyInLicense=true", body)

    def test_amazon_widevine_service_certificate_decodes_license(self):
        url = (
            "https://atv-ps-eu.primevideo.com/cdp/catalog/"
            "GetPlaybackResources?desiredResources=Widevine2License"
        )
        response_text = json.dumps(
            {"widevine2License": {"license": base64.b64encode(b"cert").decode()}}
        )
        with mock.patch.object(
            app_module, "_post_amazon_license_request", return_value=response_text
        ):
            certificate = app_module._amazon_widevine_service_certificate(
                url, {"Accept": "application/json"}
            )
        self.assertEqual(certificate, b"cert")

    def test_widevine_service_certificate_reads_file(self):
        directory = tempfile.mkdtemp(prefix="m3u-extra-cert-")
        path = Path(directory) / "cert.b64"
        path.write_text("  AAAA\n BBBB  ", encoding="utf-8")
        try:
            with mock.patch.object(
                app_module, "WIDEVINE_SERVICE_CERTIFICATE", str(path)
            ):
                certificate = app_module.widevine_service_certificate()
        finally:
            shutil.rmtree(directory, ignore_errors=True)
        self.assertEqual(certificate, "AAAABBBB")

    def test_acquire_widevine_keys_returns_matching_key(self):
        key_bytes = bytes.fromhex("11" * 16)
        kid = self.KID_ONE

        class FakePSSH:
            def __init__(self, value):
                self.value = value

        kid_uuid = uuid.UUID(kid)

        class FakeKey:
            key = key_bytes
            kid = kid_uuid

        class FakeCDM:
            def __init__(self):
                self.certificates = []

            def open(self):
                return b"session"

            def close(self, session_id):
                return None

            def set_service_certificate(self, session_id, certificate):
                self.certificates.append(certificate)

            def get_license_challenge(self, session_id, pssh):
                return b"challenge"

            def parse_license(self, session_id, license_message):
                return None

            def get_keys(self, session_id):
                return [FakeKey()]

        cdm = FakeCDM()
        with mock.patch.object(
            app_module, "widevine_device_path", return_value="dev.wvd"
        ), mock.patch.object(
            app_module,
            "_amazon_widevine_license_url",
            return_value="https://atv-ps-eu.primevideo.com/cdp/catalog/"
            "GetPlaybackResources?desiredResources=Widevine2License",
        ), mock.patch.object(
            app_module, "_playready_license_headers", return_value={}
        ), mock.patch.object(
            app_module, "_amazon_customer_id", return_value="customer"
        ), mock.patch.object(
            app_module, "_amazon_widevine_service_certificate", return_value=b"cert"
        ), mock.patch.object(
            app_module, "_post_widevine_license", return_value=b"license"
        ) as post_mock, mock.patch(
            "pywidevine.device.Device.load", return_value=object()
        ), mock.patch(
            "pywidevine.cdm.Cdm.from_device", return_value=cdm
        ), mock.patch(
            "pywidevine.pssh.PSSH", FakePSSH
        ):
            resolved = app_module.acquire_widevine_keys(
                [{"kid": self.KID_ONE, "pssh": "AAAA"}], {}
            )
        self.assertEqual(resolved[self.KID_ONE], key_bytes.hex())
        self.assertEqual(cdm.certificates, [b"cert"])
        post_url = post_mock.call_args.args[0]
        post_query = dict(
            app_module.parse_qsl(app_module.urlsplit(post_url).query)
        )
        self.assertEqual(post_query["customerID"], "customer")

    def test_acquire_widevine_keys_does_not_probe_when_disabled(self):
        class FakePSSH:
            def __init__(self, value):
                self.value = value

        class FakeCDM:
            def open(self):
                return b"session"

            def close(self, session_id):
                return None

            def set_service_certificate(self, session_id, certificate):
                return None

            def get_license_challenge(self, session_id, pssh):
                return b"challenge"

            def parse_license(self, session_id, license_message):
                return None

            def get_keys(self, session_id):
                return []

        candidates = mock.patch.object(
            app_module, "_widevine_device_candidates", return_value=["dev-0.wvd"]
        )
        with candidates as candidate_mock, mock.patch.object(
            app_module, "WIDEVINE_PROBE_ENABLED", False
        ), mock.patch.object(
            app_module, "WIDEVINE_SERVICE_CERTIFICATE", ""
        ), mock.patch.object(
            app_module,
            "_amazon_widevine_license_url",
            return_value="https://atv-ps-eu.primevideo.com/cdp/catalog/GetPlaybackResources?desiredResources=Widevine2License",
        ), mock.patch.object(
            app_module, "_amazon_widevine_webplayer_url", return_value=""
        ), mock.patch.object(
            app_module, "_amazon_widevine_simple_url", return_value=""
        ), mock.patch.object(
            app_module, "_playready_license_headers", return_value={}
        ), mock.patch.object(
            app_module, "_amazon_customer_id", return_value=""
        ), mock.patch.object(
            app_module, "_amazon_widevine_service_certificate", return_value=b"cert"
        ), mock.patch.object(
            app_module,
            "_post_widevine_license",
            side_effect=RuntimeError("Denied.UnsupportedCdmVersion"),
        ), mock.patch(
            "pywidevine.device.Device.load", return_value=object()
        ), mock.patch(
            "pywidevine.cdm.Cdm.from_device", return_value=FakeCDM()
        ), mock.patch(
            "pywidevine.pssh.PSSH", FakePSSH
        ):
            with self.assertRaises(RuntimeError):
                app_module.acquire_widevine_keys(
                    [{"kid": self.KID_ONE, "pssh": "AAAA"}],
                    {},
                    {
                        "url": "https://atv-ps-eu.primevideo.com/cdp/catalog/GetPlaybackResources?desiredResources=Widevine2License"
                    },
                    device_path="dev.wvd",
                )
        candidate_mock.assert_not_called()

    def test_amazon_license_headers_use_form_json(self):
        url = (
            "https://atv-ps-eu.primevideo.com/cdp/catalog/"
            "GetPlaybackResources?desiredResources=PlayReadyLicense"
        )
        headers = app_module._playready_license_headers(
            {"User-Agent": "UA"},
            {
                "url": url,
                "headers": {
                    "authorization": "Bearer test",
                    "cookie": "a=b",
                },
            },
            url,
        )
        self.assertEqual(
            headers["Content-Type"], "application/x-www-form-urlencoded"
        )
        self.assertEqual(headers["Accept"], "application/json")
        self.assertNotIn("SOAPAction", headers)
        self.assertEqual(headers["authorization"], "Bearer test")
        self.assertEqual(headers["cookie"], "a=b")

    def test_post_amazon_license_encodes_challenge_and_extracts_license(self):
        url = (
            "https://atv-ps-eu.primevideo.com/cdp/catalog/"
            "GetPlaybackResources?desiredResources=PlayReadyLicense"
        )
        response_text = json.dumps(
            {"playReadyLicense": {"encodedLicenseResponse": "license"}}
        )
        with mock.patch.object(
            app_module, "_post_amazon_license_request", return_value=response_text
        ) as post_mock:
            result = app_module._post_playready_license(
                url, "<soap/>", {"Accept": "application/json"}
            )
        self.assertEqual(result, "license")
        body = post_mock.call_args.args[1].decode("utf-8")
        self.assertIn("playReadyChallenge=PHNvYXAvPg%3D%3D", body)
        self.assertNotIn("includeHdcpTestKeyInLicense", body)

    def test_post_amazon_playready_json_uses_webplayer_payload(self):
        url = (
            "https://atv-ps-eu.primevideo.com/playback/drm-vod/"
            "GetPlayReadyLicense?titleId=amzn1.dv.gti.test"
        )
        encoded_soap = base64.b64encode(
            b"<?xml version='1.0'?><soap:Envelope></soap:Envelope>"
        ).decode()
        response_text = json.dumps(
            {"playReadyLicense": {"license": encoded_soap}}
        )
        with mock.patch.object(
            app_module, "_post_amazon_license_request", return_value=response_text
        ) as post_mock:
            result = app_module._post_amazon_playready_json(
                url,
                b"challenge",
                {"Content-Type": "application/x-www-form-urlencoded"},
                "envelope",
                "handoff",
            )
        self.assertEqual(
            result, "<?xml version='1.0'?><soap:Envelope></soap:Envelope>"
        )
        headers = post_mock.call_args.args[2]
        self.assertEqual(headers["Content-Type"], "text/plain")
        self.assertEqual(headers["Accept"], "*/*")
        body = json.loads(post_mock.call_args.args[1])
        self.assertEqual(body["packagingFormat"], "MPEG_DASH")
        self.assertEqual(body["playbackEnvelope"], "envelope")
        self.assertEqual(body["sessionHandoffToken"], "handoff")
        self.assertEqual(
            body["licenseChallenge"],
            base64.b64encode(b"challenge").decode(),
        )
        self.assertNotIn("includeHdcpTestKey", body)
        self.assertNotIn("deviceCapabilityFamily", body)

    def test_post_amazon_license_reports_capitalized_error_resource(self):
        url = (
            "https://atv-ps-eu.primevideo.com/cdp/catalog/"
            "GetPlaybackResources?desiredResources=PlayReadyLicense"
        )
        response_text = json.dumps(
            {
                "errorsByResource": {
                    "PlayReadyLicense": {
                        "errorCode": "PRS.InvalidRequest",
                        "message": "Invalid request",
                    }
                }
            }
        )
        with mock.patch.object(
            app_module, "_post_amazon_license_request", return_value=response_text
        ):
            with self.assertRaisesRegex(RuntimeError, "PRS.InvalidRequest"):
                app_module._post_playready_license(
                    url, "<soap/>", {"Accept": "application/json"}
                )

    def test_post_amazon_license_reports_top_level_error(self):
        url = (
            "https://atv-ps-eu.primevideo.com/cdp/catalog/"
            "GetPlaybackResources?desiredResources=PlayReadyLicense"
        )
        response_text = json.dumps(
            {"errorCode": "PRS.NoRights.NotOwned", "message": "Not owned"}
        )
        with mock.patch.object(
            app_module, "_post_amazon_license_request", return_value=response_text
        ):
            with self.assertRaisesRegex(RuntimeError, "PRS.NoRights.NotOwned"):
                app_module._post_playready_license(
                    url, "<soap/>", {"Accept": "application/json"}
                )

    def test_amazon_customer_id_from_playback_response(self):
        auth = {
            "url": (
                "https://atv-ps-eu.primevideo.com/cdp/catalog/"
                "GetPlaybackResources?titleId=amzn1.dv.gti.test"
                "&deviceID=device&deviceTypeID=type&marketplaceID=market"
                "&uxLocale=nl_NL&desiredResources=PlayReadyLicense"
            )
        }
        payload = {
            "returnedTitleRendition": {
                "selectedEntitlement": {"grantedByCustomerId": "customer"}
            }
        }
        with mock.patch.object(
            app_module, "_amazon_http_get_json", return_value=payload
        ) as get_mock:
            customer_id = app_module._amazon_customer_id(auth, {"cookie": "a=b"})
        self.assertEqual(customer_id, "customer")
        requested_url = get_mock.call_args.args[0]
        query = dict(app_module.parse_qsl(app_module.urlsplit(requested_url).query))
        self.assertEqual(query["asin"], "amzn1.dv.gti.test")
        desired = query["desiredResources"].split(",")
        self.assertIn("PlaybackUrls", desired)
        self.assertIn("AudioVideoUrls", desired)
        self.assertIn("CatalogMetadata", desired)
        self.assertEqual(query["deviceID"], "device")
        self.assertEqual(query["marketplaceID"], "market")
        self.assertEqual(query["supportedDRMKeyScheme"], "DUAL_KEY")
        self.assertEqual(query["uxLocale"], "en_US")
        self.assertEqual(query["operatingSystemName"], "Linux")
        self.assertEqual(query["operatingSystemVersion"], "unknown")

    def test_amazon_customer_id_prefers_captured_value(self):
        auth = {
            "url": "https://atv-ps-eu.primevideo.com/cdp/catalog/GetPlaybackResources",
            "customerID": "captured-customer",
        }
        with mock.patch.object(
            app_module, "_amazon_http_get_json"
        ) as get_mock:
            customer_id = app_module._amazon_customer_id(auth, {})
        self.assertEqual(customer_id, "captured-customer")
        get_mock.assert_not_called()

    def test_amazon_customer_id_uses_captured_playback_url(self):
        playback = (
            "https://atv-ps-eu.primevideo.com/cdp/catalog/"
            "GetPlaybackResources?asin=B0TEST&exact=1"
        )
        auth = {
            "url": "https://atv-ps-eu.primevideo.com/cdp/catalog/GetPlaybackResources",
            "playbackUrl": playback,
        }
        payload = {
            "returnedTitleRendition": {
                "selectedEntitlement": {"grantedByCustomerId": "customer"}
            }
        }
        with mock.patch.object(
            app_module, "_amazon_http_get_json", return_value=payload
        ) as get_mock:
            customer_id = app_module._amazon_customer_id(auth, {"cookie": "a=b"})
        self.assertEqual(customer_id, "customer")
        self.assertEqual(get_mock.call_args.args[0], playback)

    def test_amazon_customer_id_prefers_playback_url_over_captured(self):
        auth = {
            "url": "https://atv-ps-eu.primevideo.com/cdp/catalog/GetPlaybackResources",
            "customerID": "captured-customer",
            "playbackUrl": "https://atv-ps-eu.primevideo.com/cdp/catalog/"
            "GetPlaybackResources?exact=1",
        }
        payload = {
            "returnedTitleRendition": {
                "selectedEntitlement": {"grantedByCustomerId": "playback-customer"}
            }
        }
        with mock.patch.object(
            app_module, "_amazon_http_get_json", return_value=payload
        ):
            customer_id = app_module._amazon_customer_id(auth, {})
        self.assertEqual(customer_id, "playback-customer")

    def test_post_amazon_license_falls_back_to_urllib(self):
        url = (
            "https://atv-ps-eu.primevideo.com/cdp/catalog/"
            "GetPlaybackResources?desiredResources=PlayReadyLicense"
        )
        response = mock.Mock()
        response.read.return_value = json.dumps(
            {"playReadyLicense": {"encodedLicenseResponse": "license"}}
        ).encode("utf-8")
        context = mock.MagicMock()
        context.__enter__.return_value = response
        with mock.patch.object(
            app_module, "_post_amazon_license_request", return_value=None
        ), mock.patch(
            "app.urllib.request.urlopen", return_value=context
        ) as open_mock:
            result = app_module._post_playready_license(
                url, "<soap/>", {"Accept": "application/json"}
            )
        self.assertEqual(result, "license")
        self.assertEqual(open_mock.call_count, 1)

    def test_discover_amazon_playready_tracks_uses_manifest_kids(self):
        auth = {
            "url": (
                "https://atv-ps-eu.primevideo.com/playback/drm-vod/"
                "GetWidevineLicense?asin=B0TEST"
            )
        }
        with mock.patch.object(
            app_module,
            "manifest_default_kids",
            return_value=[self.KID_ONE],
        ):
            tracks = app_module.discover_amazon_playready_tracks(
                ["N_m3u8DL-RE", "https://example.com/index.mpd"], auth
            )
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0]["kid"], self.KID_ONE)
        self.assertTrue(tracks[0]["pssh"])

    def test_manifest_default_kids_reads_adaptation_set_level_kids(self):
        manifest = (
            "<MPD xmlns='urn:mpeg:dash:schema:mpd:2011'"
            " xmlns:cenc='urn:mpeg:cenc:2013'>"
            "<Period><AdaptationSet>"
            f"<ContentProtection schemeIdUri='urn:mpeg:dash:mp4protection:2011'"
            f" cenc:default_KID='{self.KID_ONE.upper()}'/>"
            "</AdaptationSet></Period></MPD>"
        )
        with mock.patch.object(
            app_module, "fetch_manifest_text", return_value=manifest
        ):
            kids = app_module.manifest_default_kids(
                ["N_m3u8DL-RE", "https://example.com/index.mpd"]
            )
        self.assertEqual(kids, [self.KID_ONE])

    def test_discover_amazon_playready_tracks_reads_amazon_manifest_without_auth(self):
        with mock.patch.object(
            app_module,
            "manifest_default_kids",
            return_value=[self.KID_ONE],
        ):
            tracks = app_module.discover_amazon_playready_tracks(
                [
                    "N_m3u8DL-RE",
                    "https://abc.ta.mid-pop-vod-dash.main.amazon.pv-cdn.net/index.mpd",
                ]
            )
        self.assertEqual([track["kid"] for track in tracks], [self.KID_ONE])

    def test_discover_amazon_playready_tracks_ignores_non_amazon(self):
        with mock.patch.object(app_module, "PLAYREADY_LICENSE_URL", ""):
            tracks = app_module.discover_amazon_playready_tracks(
                ["N_m3u8DL-RE", "https://example.com/index.mpd"],
                {"url": "https://example.com/license"},
            )
        self.assertEqual(tracks, [])

    def test_kid_check_reports_key_status_without_printing_secret(self):
        kid_one = "e315a0db6aae3454b95b8de43f650393"
        kid_two = "d2de49accc243ea79af5ba0213cf7608"
        kid_three = "0123456789abcdef0123456789abcdef"
        key_value = "fedcba9876543210fedcba9876543210"
        with mock.patch.object(app_module, "manifest_kid_map", return_value={}):
            job = app_module.Job(
                "x",
                [
                    "N_m3u8DL-RE",
                    "https://example.com/index.m3u8",
                    "--key",
                    kid_one + ":" + key_value,
                    "--key",
                    kid_two + ":",
                ],
            )
        job.observe(f"KID: {kid_one}\nKID: {kid_two}\nKID: {kid_three}\n")
        output = []
        while not job.output.empty():
            kind, data = job.output.get()
            if kind == "log":
                output.append(data)
        text = "".join(output)
        self.assertIn(f"KID-check {kid_one}: key=value-set", text)
        self.assertIn(f"KID-check {kid_two}: key=key-entry-no-value", text)
        self.assertIn(f"KID-check {kid_three}: key=missing", text)
        self.assertNotIn(key_value, text)
        job.close_log()

    def test_decryption_key_value_kids_requires_nonempty_value(self):
        kid_one = "e315a0db6aae3454b95b8de43f650393"
        kid_two = "d2de49accc243ea79af5ba0213cf7608"
        argv = [
            "N_m3u8DL-RE",
            "x",
            "--key",
            kid_one + ":value",
            "--key",
            kid_two + ":",
        ]
        self.assertEqual(app_module.decryption_key_value_kids(argv), {kid_one})

    def test_acquire_playready_keys_passes_supported_revocation_lists(self):
        calls = []

        class FakePSSH:
            def __init__(self, value):
                self.wrm_headers = [object()]

        class FakeCDM:
            def open(self):
                return b"session"

            def close(self, session_id):
                return None

            def get_license_challenge(
                self, session_id, wrm, rev_lists=None, **kwargs
            ):
                calls.append(rev_lists)
                raise RuntimeError("stop")

        from pyplayready.misc.revocation_list import RevocationList

        with mock.patch.object(
            app_module, "playready_device_path", return_value="dev.prd"
        ), mock.patch(
            "pyplayready.device.Device.load", return_value=object()
        ), mock.patch(
            "pyplayready.cdm.Cdm.from_device", return_value=FakeCDM()
        ), mock.patch(
            "pyplayready.system.pssh.PSSH", FakePSSH
        ), mock.patch.object(
            app_module,
            "_playready_license_urls",
            return_value=["https://disney.service/playready"],
        ):
            with self.assertRaises(RuntimeError):
                app_module.acquire_playready_keys(
                    [{"kid": self.KID_ONE, "pssh": "AAAA"}], {}
                )
        self.assertTrue(calls)
        self.assertEqual(calls[0], RevocationList.SupportedListIds)

    def test_acquire_amazon_customer_id_uses_captured_auth_headers(self):
        seen = {}

        class FakePSSH:
            def __init__(self, value):
                self.wrm_headers = [object()]

        class FakeCDM:
            def open(self):
                return b"session"

            def close(self, session_id):
                return None

            def get_license_challenge(self, *args, **kwargs):
                raise RuntimeError("stop")

        auth = {
            "url": (
                "https://atv-ps-eu.primevideo.com/cdp/catalog/"
                "GetPlaybackResources?titleId=amzn1.dv.gti.test"
                "&desiredResources=PlayReadyLicense"
            ),
            "headers": {
                "cookie": "session=abc",
                "origin": "https://www.primevideo.com",
                "user-agent": "UA",
            },
        }

        def fake_customer_id(license_auth, headers):
            seen.update(headers)
            return "customer"

        with mock.patch.object(
            app_module, "playready_device_path", return_value="dev.prd"
        ), mock.patch(
            "pyplayready.device.Device.load", return_value=object()
        ), mock.patch(
            "pyplayready.cdm.Cdm.from_device", return_value=FakeCDM()
        ), mock.patch(
            "pyplayready.system.pssh.PSSH", FakePSSH
        ), mock.patch.object(
            app_module,
            "_playready_license_urls",
            return_value=[
                "https://atv-ps-eu.primevideo.com/cdp/catalog/"
                "GetPlaybackResources?desiredResources=PlayReadyLicense"
            ],
        ), mock.patch.object(
            app_module, "_amazon_customer_id", side_effect=fake_customer_id
        ):
            with self.assertRaises(RuntimeError):
                app_module.acquire_playready_keys(
                    [{"kid": self.KID_ONE, "pssh": "AAAA"}], {}, auth
                )
        self.assertEqual(seen.get("cookie"), "session=abc")
        self.assertEqual(seen.get("origin"), "https://www.primevideo.com")

    def test_acquire_playready_keys_retries_without_revocation_lists_on_bad_request(self):
        calls = []

        class FakePSSH:
            def __init__(self, value):
                self.wrm_headers = [object()]

        class FakeCDM:
            def open(self):
                return b"session"

            def close(self, session_id):
                return None

            def get_license_challenge(
                self, session_id, wrm, rev_lists=None, **kwargs
            ):
                calls.append(rev_lists)
                if rev_lists is not None:
                    raise RuntimeError(
                        'licentieserver HTTP 400: {"code":"bad-license-request"}'
                    )
                raise RuntimeError("stop")

        from pyplayready.misc.revocation_list import RevocationList

        with mock.patch.object(
            app_module, "playready_device_path", return_value="dev.prd"
        ), mock.patch(
            "pyplayready.device.Device.load", return_value=object()
        ), mock.patch(
            "pyplayready.cdm.Cdm.from_device", return_value=FakeCDM()
        ), mock.patch(
            "pyplayready.system.pssh.PSSH", FakePSSH
        ), mock.patch.object(
            app_module,
            "_playready_license_urls",
            return_value=["https://disney.service/playready"],
        ):
            with self.assertRaises(RuntimeError):
                app_module.acquire_playready_keys(
                    [{"kid": self.KID_ONE, "pssh": "AAAA"}], {}
                )
        self.assertEqual(calls, [RevocationList.SupportedListIds, None, None])

    def test_acquire_playready_keys_retries_content_type_utf8(self):
        post_calls = []

        class FakePSSH:
            def __init__(self, value):
                self.wrm_headers = [object()]

        class FakeCDM:
            def open(self):
                return b"session"

            def close(self, session_id):
                return None

            def get_license_challenge(
                self, session_id, wrm, rev_lists=None, **kwargs
            ):
                return "xml"

        def fake_post(url, challenge, headers):
            post_calls.append(headers)
            raise RuntimeError("licentieserver HTTP 400: bad-license-request")

        with mock.patch.object(
            app_module, "playready_device_path", return_value="dev.prd"
        ), mock.patch(
            "pyplayready.device.Device.load", return_value=object()
        ), mock.patch(
            "pyplayready.cdm.Cdm.from_device", return_value=FakeCDM()
        ), mock.patch(
            "pyplayready.system.pssh.PSSH", FakePSSH
        ), mock.patch.object(
            app_module,
            "_playready_license_urls",
            return_value=["https://disney.service/playready"],
        ), mock.patch.object(
            app_module, "_post_playready_license", side_effect=fake_post
        ):
            with self.assertRaises(RuntimeError):
                app_module.acquire_playready_keys(
                    [{"kid": self.KID_ONE, "pssh": "AAAA"}], {}
                )
        self.assertEqual(len(post_calls), 3)
        original_type = post_calls[0]["Content-Type"]
        self.assertNotEqual(original_type, "text/xml; charset=utf-8")
        self.assertEqual(post_calls[1]["Content-Type"], original_type)
        self.assertEqual(
            post_calls[2]["Content-Type"], "text/xml; charset=utf-8"
        )

    def test_acquire_playready_keys_uses_webplayer_json_route(self):
        key_bytes = bytes.fromhex("22" * 16)

        class FakePSSH:
            def __init__(self, value):
                self.wrm_headers = [object()]

        class FakeKey:
            key = key_bytes
            key_id = uuid.UUID(self.KID_ONE)

        class FakeCDM:
            def open(self):
                return b"session"

            def close(self, session_id):
                return None

            def get_license_challenge(self, session_id, wrm):
                return b"challenge"

            def parse_license(self, session_id, response_text):
                return None

            def get_keys(self, session_id):
                return [FakeKey()]

        license_auth = {
            "url": (
                "https://atv-ps-eu.primevideo.com/playback/drm-vod/"
                "GetPlayReadyLicense?titleId=amzn1.dv.gti.test&nerid=nonce"
            ),
            "playbackEnvelope": "envelope",
            "sessionHandoffToken": "handoff",
        }
        with mock.patch.object(
            app_module, "playready_device_path", return_value="dev.prd"
        ), mock.patch(
            "pyplayready.device.Device.load", return_value=object()
        ), mock.patch(
            "pyplayready.cdm.Cdm.from_device", return_value=FakeCDM()
        ), mock.patch(
            "pyplayready.system.pssh.PSSH", FakePSSH
        ), mock.patch.object(
            app_module, "_playready_license_headers", return_value={}
        ), mock.patch.object(
            app_module, "_amazon_customer_id", return_value=""
        ), mock.patch.object(
            app_module,
            "_playready_license_urls",
            side_effect=AssertionError("form route should not be used"),
        ), mock.patch.object(
            app_module, "_post_amazon_playready_json", return_value="license"
        ) as post_mock, mock.patch.object(
            app_module, "_post_playready_license"
        ) as form_mock:
            result = app_module.acquire_playready_keys(
                [{"kid": self.KID_ONE, "pssh": "AAAA"}], {}, license_auth
            )
        self.assertEqual(result[self.KID_ONE], key_bytes.hex())
        self.assertEqual(post_mock.call_args.args[3], "envelope")
        self.assertEqual(post_mock.call_args.args[4], "handoff")
        form_mock.assert_not_called()

    def test_augment_adds_missing_playready_keys(self):
        command = f"{self.BASE} --key {self.KID_ONE}:{self.KEY_ONE}"
        pending = [{"kid": self.KID_TWO, "pssh": "AAAA"}]
        with mock.patch.object(
            app_module, "playready_device_path", return_value="dev.prd"
        ), mock.patch.object(
            app_module, "discover_playready_tracks", return_value=(pending, {})
        ), mock.patch.object(
            app_module,
            "acquire_playready_keys",
            return_value={self.KID_TWO: self.KEY_TWO},
        ):
            result, added, notes = app_module.augment_command_with_playready_keys(
                command, {"headers": {"dt-custom-data": "x"}}
            )
        self.assertEqual(added, [self.KID_TWO])
        self.assertEqual(notes, [])
        self.assertIn(f'--key "{self.KID_TWO}:{self.KEY_TWO}"', result)
        self.assertIn(f"--key {self.KID_ONE}:{self.KEY_ONE}", result)

    def test_augment_reports_unresolved_kids_when_partial(self):
        command = self.BASE
        pending = [
            {"kid": self.KID_ONE, "pssh": "AAAA"},
            {"kid": self.KID_TWO, "pssh": "BBBB"},
        ]
        with mock.patch.object(
            app_module, "playready_device_path", return_value="dev.prd"
        ), mock.patch.object(
            app_module, "discover_playready_tracks", return_value=(pending, {})
        ), mock.patch.object(
            app_module,
            "acquire_playready_keys",
            return_value={self.KID_ONE: self.KEY_ONE},
        ):
            result, added, notes = app_module.augment_command_with_playready_keys(
                command, {"headers": {"dt-custom-data": "x"}}
            )
        self.assertEqual(added, [self.KID_ONE])
        self.assertIn(f'--key "{self.KID_ONE}:{self.KEY_ONE}"', result)
        self.assertNotIn(self.KID_TWO, result)
        self.assertTrue(any(self.KID_TWO in note for note in notes))
        self.assertIn("geen sleutels verkregen", " ".join(notes))

    def test_augment_partial_includes_failure_details(self):
        pending = [
            {"kid": self.KID_ONE, "pssh": "AAAA"},
            {"kid": self.KID_TWO, "pssh": "BBBB"},
        ]
        resolution = app_module.PlayReadyResolution(
            {self.KID_ONE: self.KEY_ONE},
            failures=[f"{self.KID_TWO} @ https://x: HTTP 403"],
        )
        with mock.patch.object(
            app_module, "playready_device_path", return_value="dev.prd"
        ), mock.patch.object(
            app_module, "discover_playready_tracks", return_value=(pending, {})
        ), mock.patch.object(
            app_module, "acquire_playready_keys", return_value=resolution
        ):
            _, added, notes = app_module.augment_command_with_playready_keys(
                self.BASE, {"headers": {"dt-custom-data": "x"}}
            )
        self.assertEqual(added, [self.KID_ONE])
        diagnostic = " ".join(notes)
        self.assertIn("PlayReady-diagnostiek", diagnostic)
        self.assertIn("HTTP 403", diagnostic)
        self.assertIn(self.KID_TWO, diagnostic)

    def test_augment_falls_back_to_playready_after_widevine_failure(self):
        license_auth = {
            "url": "https://atv-ps-eu.primevideo.com/cdp/catalog/GetPlaybackResources?asin=x&customerID=y",
            "headers": {"cookie": "ubid-main-av=a; x-main-av=b; at-main-av=c"},
            "customerID": "y",
        }
        wv_track = {"kid": self.KID_ONE, "pssh": "AAAA"}
        pr_track = {"kid": self.KID_TWO, "pssh": "BBBB"}
        with mock.patch.object(
            app_module, "widevine_device_path", return_value="dev.wvd"
        ), mock.patch.object(
            app_module, "discover_widevine_tracks", return_value=([wv_track], {})
        ), mock.patch.object(
            app_module, "acquire_widevine_keys", return_value={}
        ), mock.patch.object(
            app_module, "playready_device_path", return_value="dev.prd"
        ), mock.patch.object(
            app_module, "discover_playready_tracks", return_value=([pr_track], {})
        ), mock.patch.object(
            app_module,
            "acquire_playready_keys",
            return_value={self.KID_TWO: self.KEY_TWO},
        ):
            result, added, notes = app_module.augment_command_with_playready_keys(
                self.BASE, license_auth
            )
        self.assertEqual(added, [self.KID_TWO])
        self.assertIn(f'--key "{self.KID_TWO}:{self.KEY_TWO}"', result)
        diagnostic = " ".join(notes)
        self.assertIn("Widevine: geen sleutels verkregen", diagnostic)
        self.assertNotIn("PlayReady: device niet gevonden", diagnostic)

    def test_augment_skips_when_key_already_present(self):
        command = f"{self.BASE} --key {self.KID_ONE}:{self.KEY_ONE}"
        pending = [{"kid": self.KID_ONE, "pssh": "AAAA"}]
        with mock.patch.object(
            app_module, "playready_device_path", return_value="dev.prd"
        ), mock.patch.object(
            app_module, "discover_playready_tracks", return_value=(pending, {})
        ), mock.patch.object(
            app_module, "acquire_playready_keys"
        ) as acquire:
            result, added, notes = app_module.augment_command_with_playready_keys(
                command, {"headers": {"dt-custom-data": "x"}}
            )
        self.assertEqual(added, [])
        self.assertTrue(any("stage=not-missing" in note for note in notes))
        self.assertEqual(result, command)
        acquire.assert_not_called()


    def test_augment_skips_without_auth_source(self):
        command = f"{self.BASE} --key {self.KID_ONE}:{self.KEY_ONE}"
        pending = [{"kid": self.KID_TWO, "pssh": "AAAA"}]
        with mock.patch.object(
            app_module, "PLAYREADY_LICENSE_HEADERS", ""
        ), mock.patch.object(
            app_module, "PLAYREADY_LICENSE_URL", ""
        ), mock.patch.object(
            app_module, "discover_playready_tracks", return_value=(pending, {})
        ):
            result, added, notes = app_module.augment_command_with_playready_keys(
                command
            )
        self.assertEqual(added, [])
        self.assertEqual(result, command)
        self.assertTrue(notes)
        self.assertIn("geen licentie-headers", notes[0])

    def test_augment_adds_keys_without_existing_keys(self):
        command = self.BASE
        pending = [{"kid": self.KID_ONE, "pssh": "AAAA"}]
        with mock.patch.object(
            app_module, "playready_device_path", return_value="dev.prd"
        ), mock.patch.object(
            app_module, "discover_playready_tracks", return_value=(pending, {})
        ), mock.patch.object(
            app_module,
            "acquire_playready_keys",
            return_value={self.KID_ONE: self.KEY_ONE},
        ):
            result, added, notes = app_module.augment_command_with_playready_keys(
                command, {"headers": {"dt-custom-data": "x"}}
            )
        self.assertEqual(added, [self.KID_ONE])
        self.assertEqual(notes, [])
        self.assertIn(f'--key "{self.KID_ONE}:{self.KEY_ONE}"', result)

    def test_augment_reports_missing_device(self):
        command = f"{self.BASE} --key {self.KID_ONE}:{self.KEY_ONE}"
        pending = [{"kid": self.KID_TWO, "pssh": "AAAA"}]
        with (
            mock.patch.object(app_module, "PLAYREADY_DEVICE", r"/settings/missing.prd"),
            mock.patch.object(app_module, "playready_device_path", return_value=None),
            mock.patch.object(
                app_module, "discover_playready_tracks", return_value=(pending, {})
            ),
        ):
            result, added, notes = app_module.augment_command_with_playready_keys(
                command, {"headers": {"dt-custom-data": "x"}}
            )
        self.assertEqual(added, [])
        self.assertEqual(result, command)
        self.assertTrue(notes)
        self.assertIn("device niet gevonden", notes[0])


class TitleMetadataTests(unittest.TestCase):
    def test_series_title_from_meta(self):
        self.assertEqual(
            app_module.title_from_meta(
                {"title": "Omerta", "season": "1", "episode": 3}
            ),
            "Omerta S01E03",
        )

    def test_movie_title_from_meta(self):
        self.assertEqual(
            app_module.title_from_meta({"title": "The Loner", "year": "2026"}),
            "The Loner (2026)",
        )

    def test_resolution_from_meta_is_ignored(self):
        self.assertEqual(
            app_module.title_from_meta(
                {
                    "title": "The Odyssey",
                    "year": "2026",
                    "resolution": "1080p",
                }
            ),
            "The Odyssey (2026)",
        )

    def test_series_title_from_raw_site_name(self):
        self.assertEqual(
            app_module.normalize_series_name(
                "De Slimste Mens ter Wereld - S24 - Aflevering 36 online kijken -HotNacho"
            ),
            "De Slimste Mens ter Wereld S24E36",
        )
        self.assertEqual(
            app_module.normalize_series_name(
                "Omerta S1 A3 Hiep hiep hoera - Online kijken - Streamz"
            ),
            "Omerta S01E03",
        )

    def test_prime_video_series_name_strips_provider_and_season_label(self):
        self.assertEqual(
            app_module.normalize_series_name(
                "Prime Video_ Fallout - seizoen 1 S01E01"
            ),
            "Fallout S01E01",
        )
        self.assertEqual(
            app_module.title_from_meta(
                {"title": "Prime Video_ Fallout - seizoen 1 S01E01"}
            ),
            "Fallout S01E01",
        )
        self.assertEqual(
            app_module.title_from_meta(
                {"title": "Prime Video_ Fallout", "season": "1", "episode": "1"}
            ),
            "Fallout S01E01",
        )

    def test_provider_labels_and_bogus_episode_codes_are_cleaned(self):
        self.assertEqual(
            app_module.title_from_meta({"title": "Titanic | Disney+ (1997)"}),
            "Titanic (1997)",
        )
        self.assertEqual(
            app_module.title_from_meta(
                {"title": "Percy Jackson and the Olympians Disney+ S03E03"}
            ),
            "Percy Jackson and the Olympians S03E03",
        )
        self.assertEqual(
            app_module.title_from_meta(
                {"title": "Spuiten en Slikken S1 A1 Ward Lemmelijn S01E01"}
            ),
            "Spuiten en Slikken Ward Lemmelijn S01E01",
        )
        self.assertEqual(
            app_module.title_from_meta(
                {"title": "Apollo Has Fallen S2 A1 Episode 1 S02E01 CrFX"}
            ),
            "Apollo Has Fallen S02E01",
        )
        self.assertEqual(
            app_module.title_from_meta(
                {"title": "De Slimste Mens ter Wereld - S24 - Aflevering 1"}
            ),
            "De Slimste Mens ter Wereld S24E01",
        )
        self.assertEqual(
            app_module.title_from_meta(
                {"title": "Wonka S24E03", "year": "2023", "provider": "play-tv"}
            ),
            "Wonka 2023",
        )
        self.assertEqual(app_module.title_from_meta({"title": "Wonka S24E03"}), "Wonka 2023")

    def test_netflix_movie_meta_is_not_treated_as_episode(self):
        self.assertEqual(
            app_module.title_from_meta({"title": "Blue Beetle - Netflix"}),
            "Blue Beetle 2023",
        )
        self.assertEqual(
            app_module.title_from_meta(
                {"title": "Blue Beetle", "year": "2023", "provider": "netflix"}
            ),
            "Blue Beetle 2023",
        )
        self.assertEqual(
            app_module.display_title_from_meta(
                {
                    "title": "Blue Beetle - Netflix",
                    "show_title": "Blue Beetle - Netflix",
                    "season": "01",
                    "episode": "01",
                    "wanted": "S01E01",
                    "is_episodic": False,
                    "provider": "netflix",
                }
            ),
            "Blue Beetle",
        )

    def test_vrtmax_movie_strips_page_suffix(self):
        self.assertEqual(
            app_module.title_from_meta(
                {
                    "title": "Kunnen Harry en Sally vrienden zijn? - Kijk gratis online (1989)",
                    "year": "1989",
                    "provider": "vrt-max",
                }
            ),
            "Kunnen Harry en Sally vrienden zijn? (1989)",
        )

    def test_vrtmax_series_code_is_converted(self):
        self.assertEqual(
            app_module.normalize_series_name("Altijd welkom - 1 (1) CrFX (S01E01)"),
            "Altijd welkom S01E01",
        )
        self.assertEqual(
            app_module.normalize_series_name("Altijd welkom - Seizoen 1 - S01E02"),
            "Altijd welkom S01E02",
        )
        self.assertEqual(
            app_module.title_from_meta(
                {
                    "title": "Altijd welkom - 1 (1) CrFX",
                    "season": "1",
                    "episode": "1",
                    "is_episodic": True,
                }
            ),
            "Altijd welkom S01E01",
        )

    def test_vrtmax_series_never_gets_year(self):
        self.assertEqual(
            app_module.title_from_meta(
                {
                    "title": "Altijd welkom - Seizoen 1 - S01E02",
                    "season": "1",
                    "episode": "2",
                    "is_episodic": True,
                }
            ),
            "Altijd welkom S01E02",
        )
        self.assertEqual(
            app_module.normalize_series_name("Altijd welkom (1962) S01E01"),
            "Altijd welkom S01E01",
        )

    def test_vrtmax_slug_s21a1_maps_to_s21e01(self):
        self.assertEqual(
            app_module.title_from_meta(
                {
                    "title": "F.C. De Kampioenen",
                    "pageUrl": "https://www.vrt.be/vrtmax/a-z/fc-de-kampioenen/21/f-c--de-kampioenen-s21a1/",
                    "is_episodic": True,
                }
            ),
            "F.C. De Kampioenen S21E01",
        )

    def test_vrtmax_datetime_title_uses_slug_episode(self):
        self.assertEqual(
            app_module.title_from_meta(
                {
                    "title": "Thuis - dinsdag 22 december 2026 om 06:00 CrFX",
                    "pageUrl": "https://www.vrt.be/vrtmax/a-z/thuis/32/thuis-s32a6191/",
                    "is_episodic": True,
                }
            ),
            "Thuis S32E6191",
        )

    def test_vrtmax_movie_uses_url_title(self):
        self.assertEqual(
            app_module.title_from_meta(
                {
                    "title": "Cleopatra speelt een spel van macht, verraad en passie (1962)",
                    "year": "1962",
                    "provider": "vrt-max",
                    "pageUrl": "https://www.vrt.be/vrtmax/a-z/cleopatra/1962/cleopatra/",
                }
            ),
            "Cleopatra (1962)",
        )
        self.assertEqual(
            app_module.title_from_meta(
                {
                    "title": "Kunnen Harry en Sally vrienden zijn?",
                    "year": "1989",
                    "provider": "vrt-max",
                    "pageUrl": "https://www.vrt.be/vrtmax/a-z/when-harry-met-sally/1989/when-harry-met-sally/",
                }
            ),
            "When Harry met Sally (1989)",
        )
        self.assertEqual(
            app_module.slug_to_title("when-harry-met-sally"),
            "When Harry met Sally",
        )
        self.assertEqual(
            app_module.slug_to_title("cleopatra"),
            "Cleopatra",
        )

    def test_vrtmax_provider_is_detected(self):
        self.assertEqual(app_module.detect_provider(service="VRTMAX"), "vrt-max")
        self.assertEqual(
            app_module.detect_provider(command="https://www.vrt.be/vrtmax/a-z/altijd-welkom/1/altijd-welkom-s1a1/"),
            "vrt-max",
        )
        self.assertEqual(app_module.normalize_provider("VRT MAX"), "vrt-max")

    def test_amazon_subtitle_entries_and_language_selector(self):
        payload = {
            "timedTextUrls": {
                "result": {
                    "subtitleUrls": [
                        {
                            "url": "https://example.test/nl.ttml2",
                            "languageCode": "nl_NL",
                            "type": "SDH",
                        },
                        {
                            "url": "https://example.test/de.ttml2",
                            "languageCode": "de-DE",
                        },
                    ]
                }
            }
        }
        entries = app_module._subtitle_entries_from_payload(payload)
        self.assertEqual(
            [entry["languageCode"] for entry in entries], ["nl-NL", "de-DE"]
        )
        self.assertEqual(
            app_module._subtitle_selector_languages("lang=^nl$|^nld$"), {"nl"}
        )
        self.assertIsNone(app_module._subtitle_selector_languages("for=all"))

    def test_ttml_to_srt(self):
        ttml = (
            "<?xml version='1.0' encoding='utf-8'?>"
            "<tt xmlns='http://www.w3.org/ns/ttml' xml:lang='nl'>"
            "<body><div><p begin='00:00:01.000' end='00:00:03.500'>"
            "Hallo<br/>wereld</p></div></body></tt>"
        )
        srt = app_module._ttml_to_srt(ttml)
        self.assertIn("00:00:01,000 --> 00:00:03,500", srt)
        self.assertIn("Hallo\nwereld", srt)

    def test_amazon_subtitle_mux_import_filters_language(self):
        payload = {
            "timedTextUrls": {
                "result": {
                    "subtitleUrls": [
                        {
                            "url": "https://example.test/nl.ttml2",
                            "languageCode": "nl-NL",
                        },
                        {
                            "url": "https://example.test/nl-narrative.ttml2",
                            "languageCode": "nl-NL",
                            "type": "narrative",
                        },
                        {
                            "url": "https://example.test/de.ttml2",
                            "languageCode": "de-DE",
                        },
                    ]
                }
            }
        }
        ttml = (
            "<tt xmlns='http://www.w3.org/ns/ttml' xml:lang='nl'>"
            "<body><div><p begin='1s' end='2s'>Hallo</p></div></body></tt>"
        )
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
            app_module, "_amazon_playback_payload", return_value=payload
        ), mock.patch.object(
            app_module, "_http_get_text", return_value=ttml
        ), mock.patch.object(
            app_module, "_playready_license_headers", return_value={}
        ), mock.patch.object(
            app_module.tempfile, "mkdtemp", return_value=tmp
        ):
            imports, note = app_module._amazon_subtitle_mux_imports(
                ["url", "-ss", "lang=^nl$", "-M", "format=mkv"],
                {
                    "url": (
                        "https://atv-ps-eu.primevideo.com/playback/drm-vod/"
                        "GetWidevineLicense?titleId=amzn1.dv.gti.test"
                    )
                },
            )
        self.assertEqual(len(imports), 1)
        self.assertIn("lang=nl", imports[0])
        self.assertNotIn("narrative", imports[0])
        self.assertIn("1 TTML", note)

    def test_amazon_playback_api_url_uses_requested_codec(self):
        auth = {
            "url": (
                "https://atv-ps-eu.primevideo.com/cdp/catalog/"
                "GetPlaybackResources?asin=B0TEST&deviceID=device"
                "&deviceTypeID=type&marketplaceID=market"
            )
        }
        url = app_module._amazon_playback_api_url(auth, "H265", "CVBR")
        query = dict(app_module.parse_qsl(app_module.urlsplit(url).query))
        self.assertEqual(query["deviceVideoCodecOverride"], "H265")
        self.assertEqual(query["deviceBitrateAdaptationsOverride"], "CVBR")

    def test_prefer_amazon_h265_manifest_replaces_input(self):
        payload = {
            "vodPlaylistedPlaybackUrls": {
                "result": {
                    "playbackUrls": {
                        "intraTitlePlaylist": [
                            {
                                "type": "Main",
                                "manifestMetadata": {"codec": "H265"},
                                "urls": [{"url": "https://cdn.example/new.mpd"}],
                            }
                        ]
                    }
                }
            }
        }
        auth = {
            "url": (
                "https://atv-ps-eu.primevideo.com/playback/drm-vod/"
                "GetWidevineLicense?titleId=amzn1.dv.gti.test"
            )
        }
        with mock.patch.object(
            app_module, "_playready_license_headers", return_value={}
        ), mock.patch.object(
            app_module, "_amazon_http_get_json", return_value=payload
        ):
            args, note = app_module._prefer_amazon_h265_manifest(
                ["https://cdn.example/old.mpd", "-M", "format=mkv"], auth
            )
        self.assertEqual(args[0], "https://cdn.example/new.mpd")
        self.assertIn("H265", note)

    def test_amazon_playback_post_body_requests_h265_cvbr(self):
        body = app_module._amazon_playback_post_body(
            {"playbackEnvelope": "envelope"}, "amzn1.dv.gti.test", "H265", "CVBR"
        )
        dash = body["vodPlaylistedPlaybackUrlsRequest"]["device"][
            "streamingTechnologies"
        ]["DASH"]
        self.assertEqual(dash["codecs"], ["H265"])
        self.assertEqual(dash["bitrateAdaptations"], ["CVBR"])
        self.assertEqual(
            body["globalParameters"]["playbackEnvelope"], "envelope"
        )

    def test_prefer_amazon_h265_manifest_uses_webplayer_post(self):
        payload = {
            "vodPlaylistedPlaybackUrls": {
                "result": {
                    "playbackUrls": {
                        "intraTitlePlaylist": [
                            {
                                "type": "Main",
                                "manifestMetadata": {"codec": "H265"},
                                "urls": [{"url": "https://cdn.example/post.mpd"}],
                            }
                        ]
                    }
                }
            }
        }
        auth = {
            "url": (
                "https://atv-ps-eu.primevideo.com/playback/drm-vod/"
                "GetWidevineLicense?titleId=amzn1.dv.gti.test"
            ),
            "playbackEnvelope": "envelope",
        }
        with mock.patch.object(
            app_module, "_playready_license_headers", return_value={}
        ), mock.patch.object(
            app_module, "_amazon_playback_post_payload", return_value=payload
        ) as post_mock, mock.patch.object(
            app_module, "_amazon_http_get_json"
        ) as get_mock:
            args, note = app_module._prefer_amazon_h265_manifest(
                ["https://cdn.example/old.mpd", "-M", "format=mkv"], auth
            )
        self.assertEqual(args[0], "https://cdn.example/post.mpd")
        self.assertIn("H265", note)
        post_mock.assert_called_once()
        get_mock.assert_not_called()

    def test_series_title_from_meta_normalizes_raw_site_name(self):
        self.assertEqual(
            app_module.title_from_meta(
                {
                    "title": "De Slimste Mens ter Wereld - S24 - Aflevering 36 "
                    "online kijken -HotNacho"
                }
            ),
            "De Slimste Mens ter Wereld S24E36",
        )

    def test_normalize_series_name_ignores_movies(self):
        self.assertIsNone(app_module.normalize_series_name("The Odyssey (2026)"))

    def test_parse_command_normalizes_series_save_name(self):
        command = (
            'N_m3u8DL-RE.exe "https://example.com/index.mpd" '
            '--save-name "De Slimste Mens ter Wereld - S24 - Aflevering 36 '
            'online kijken -HotNacho"'
        )
        with mock.patch.object(app_module, "fetch_manifest_text", return_value=None):
            argv = app_module.parse_command(command)
        self.assertEqual(
            argv[argv.index("--save-name") + 1],
            "De Slimste Mens ter Wereld S24E36",
        )

    def test_parse_command_uses_title_override(self):
        command = (
            'N_m3u8DL-RE.exe "https://example.com/index.mpd" '
            '--save-name "Omerta S1 A3 Hiep hiep hoera - Online kijken - Streamz"'
        )
        with mock.patch.object(app_module, "fetch_manifest_text", return_value=None):
            argv = app_module.parse_command(command, title_override="Omerta S01E03")
        self.assertEqual(argv[argv.index("--save-name") + 1], "Omerta S01E03")

    def test_series_titles_are_detected(self):
        self.assertTrue(app_module.is_series_title("Omerta S01E03"))
        self.assertTrue(app_module.is_series_title("Show s1e2 (2026)"))
        self.assertFalse(app_module.is_series_title("The Odyssey (2026)"))

    def test_folder_settings_apply_by_media_type(self):
        settings_dir = Path(tempfile.mkdtemp(dir=app_module.DOWNLOAD_DIR))
        self.addCleanup(shutil.rmtree, settings_dir, True)
        settings_path = settings_dir / ".settings.json"
        settings_path.write_text(
            json.dumps(
                {
                    "uploader_tag": "YTS",
                    "folder_movies": True,
                    "folder_series": False,
                    "folder_uploader_tag": False,
                    "folder_resolution_tag": False,
                }
            ),
            encoding="utf-8",
        )
        command = 'N_m3u8DL-RE.exe "https://example.com/index.mpd" --save-name "source"'

        def option(argv, name):
            return argv[argv.index(name) + 1]

        with (
            mock.patch.object(app_module, "SETTINGS_FILE", settings_path),
            mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
        ):
            movie = app_module.parse_command(command, title_override="The Odyssey (2026)")
            series = app_module.parse_command(command, title_override="Omerta S01E03")
        self.assertEqual(option(movie, "--save-name"), "The Odyssey (2026) YTS")
        self.assertEqual(
            option(movie, "--save-dir"), str(app_module.DOWNLOAD_DIR / "The Odyssey (2026)")
        )
        self.assertEqual(option(series, "--save-name"), "Omerta S01E03 YTS")
        self.assertEqual(option(series, "--save-dir"), str(app_module.DOWNLOAD_DIR))

    def test_parse_command_forces_mkvmerge_for_mkv(self):
        base = 'N_m3u8DL-RE.exe "https://example.com/index.mpd"'
        with mock.patch.object(app_module, "fetch_manifest_text", return_value=None):
            argv = app_module.parse_command(f"{base} -M format=mkv")
            replaced = app_module.parse_command(
                f"{base} -M format=mkv:muxer=ffmpeg"
            )
            mp4 = app_module.parse_command(f"{base} --mux-after-done=format=mp4")
        self.assertIn("format=mkv:muxer=mkvmerge", argv)
        self.assertIn("format=mkv:muxer=mkvmerge", replaced)
        self.assertIn("--mux-after-done=format=mp4", mp4)
        self.assertNotIn("muxer=ffmpeg", replaced)

    def test_extension_submit_applies_meta(self):
        with (
            mock.patch.object(app_module, "EXT_TOKEN", "token"),
            mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
            mock.patch.object(app_module, "enqueue_job") as enqueue,
        ):
            enqueue.return_value.id = "abc"
            response = app_module.app.test_client().post(
                "/api/extension/submit",
                json={
                    "token": "token",
                    "command": 'N_m3u8DL-RE.exe "https://example.com/index.mpd"',
                    "meta": {"title": "The Loner", "year": "2026"},
                },
            )
        self.assertEqual(response.status_code, 201)
        argv = enqueue.call_args.args[1]
        self.assertEqual(argv[argv.index("--save-name") + 1], "The Loner (2026)")


class YouTubeTests(unittest.TestCase):
    def test_normalize_youtube_urls(self):
        expected = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        for value in (
            "https://youtu.be/dQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10",
            "https://m.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://music.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://www.youtube.com/shorts/dQw4w9WgXcQ",
            "https://www.youtube.com/live/dQw4w9WgXcQ",
            "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ",
        ):
            self.assertEqual(app_module.normalize_youtube_url(value), expected)

    def test_normalize_youtube_url_rejects_non_video(self):
        for value in (
            "https://example.com/watch?v=dQw4w9WgXcQ",
            "https://www.youtube.com/playlist?list=PL123",
            "ftp://youtu.be/dQw4w9WgXcQ",
        ):
            with self.assertRaises(ValueError):
                app_module.normalize_youtube_url(value)

    def test_youtube_format_selector(self):
        self.assertEqual(
            app_module.youtube_format_selector("1080"),
            "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best",
        )
        self.assertEqual(app_module.youtube_format_selector("audio"), "bestaudio/best")
        self.assertEqual(
            app_module.youtube_format_selector("unknown"),
            "bestvideo*+bestaudio/best",
        )

    def test_build_youtube_job(self):
        with (
            mock.patch.object(app_module, "load_settings", return_value={}),
            mock.patch.object(
                app_module, "youtube_oembed_title", return_value="Test Video"
            ),
        ):
            data = app_module.build_youtube_job(
                "https://youtu.be/dQw4w9WgXcQ",
                quality="1080",
                audio="all",
                subtitles="embed",
            )
        self.assertEqual(data["title"], "Test Video")
        self.assertEqual(data["save_name"], "Test Video")
        self.assertEqual(data["save_dir"], app_module.DOWNLOAD_DIR)
        argv = data["argv"]
        self.assertEqual(
            argv[argv.index("-f") + 1],
            "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best",
        )
        self.assertIn("--audio-multistreams", argv)
        self.assertEqual(argv[argv.index("--sub-langs") + 1], "nl.*,en.*")
        self.assertIn("--ignore-errors", argv)
        self.assertEqual(argv[-1], "https://www.youtube.com/watch?v=dQw4w9WgXcQ")

    def test_build_youtube_job_escapes_percent_in_title(self):
        with mock.patch.object(app_module, "load_settings", return_value={}):
            data = app_module.build_youtube_job(
                "https://youtu.be/dQw4w9WgXcQ", title="100% Test"
            )
        output = data["argv"][data["argv"].index("--output") + 1]
        self.assertIn("100%% Test.%(ext)s", output)

    def test_build_youtube_job_includes_cookies(self):
        with tempfile.TemporaryDirectory() as directory:
            cookies = Path(directory) / "cookies.txt"
            cookies.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
            with (
                mock.patch.object(app_module, "load_settings", return_value={}),
                mock.patch.object(app_module, "YOUTUBE_COOKIES_FILE", str(cookies)),
            ):
                data = app_module.build_youtube_job(
                    "https://youtu.be/dQw4w9WgXcQ", title="Test"
                )
        self.assertEqual(
            data["argv"][data["argv"].index("--cookies") + 1], str(cookies)
        )

    def test_build_youtube_job_prefers_uploaded_cookies(self):
        with tempfile.TemporaryDirectory() as directory:
            global_cookies = Path(directory) / "global.txt"
            uploaded_cookies = Path(directory) / "uploaded.txt"
            global_cookies.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
            uploaded_cookies.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
            with (
                mock.patch.object(app_module, "load_settings", return_value={}),
                mock.patch.object(
                    app_module, "YOUTUBE_COOKIES_FILE", str(global_cookies)
                ),
            ):
                data = app_module.build_youtube_job(
                    "https://youtu.be/dQw4w9WgXcQ",
                    title="Test",
                    cookies_file=uploaded_cookies,
                )
        self.assertEqual(
            data["argv"][data["argv"].index("--cookies") + 1],
            str(uploaded_cookies),
        )

    def test_save_uploaded_youtube_cookies(self):
        text = (
            "# Netscape HTTP Cookie File\n"
            ".youtube.com\tTRUE\t/\tTRUE\t0\tSID\tvalue\n"
        )
        path = app_module.save_uploaded_youtube_cookies(text)
        self.addCleanup(app_module.remove_youtube_cookies_file, path)
        self.assertTrue(path.is_file())
        self.assertIn("SID", path.read_text(encoding="utf-8"))
        with self.assertRaises(ValueError):
            app_module.save_uploaded_youtube_cookies("no cookies here")

    def test_enqueue_youtube_job_uses_uploaded_cookies(self):
        text = (
            "# Netscape HTTP Cookie File\n"
            ".youtube.com\tTRUE\t/\tTRUE\t0\tSID\tvalue\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            with (
                mock.patch.object(app_module, "DOWNLOAD_DIR", Path(directory)),
                mock.patch.object(app_module, "_jobs", {}),
                mock.patch.object(app_module, "load_settings", return_value={}),
                mock.patch.object(
                    app_module, "youtube_oembed_title", return_value="Test Video"
                ),
            ):
                job = app_module.enqueue_youtube_job(
                    "https://youtu.be/dQw4w9WgXcQ",
                    title="Test Video",
                    queue=True,
                    cookies_text=text,
                )
                cookie_path = job.cookies_file
                self.assertTrue(cookie_path.is_file())
                self.assertEqual(
                    job.argv[job.argv.index("--cookies") + 1],
                    str(cookie_path),
                )
                job.cleanup_cookies_file()
                self.assertFalse(cookie_path.exists())

    def test_youtube_run_argv_adds_proxy_at_launch_only(self):
        with (
            mock.patch.object(app_module, "load_settings", return_value={}),
            mock.patch.object(app_module, "YOUTUBE_PROXY", "socks5://u:p@host:1080"),
        ):
            data = app_module.build_youtube_job(
                "https://youtu.be/dQw4w9WgXcQ", title="Test"
            )
            run_argv = app_module.youtube_run_argv(data["argv"])
        self.assertNotIn("--proxy", data["argv"])
        self.assertEqual(run_argv[1:3], ["--proxy", "socks5://u:p@host:1080"])
        self.assertEqual(run_argv[0], data["argv"][0])
        self.assertEqual(run_argv[3:], data["argv"][1:])

    def test_youtube_run_argv_without_proxy_is_unchanged(self):
        argv = ["yt-dlp", "--no-playlist", "https://youtu.be/dQw4w9WgXcQ"]
        with mock.patch.object(app_module, "YOUTUBE_PROXY", ""):
            self.assertEqual(app_module.youtube_run_argv(argv), argv)
        with mock.patch.object(app_module, "YOUTUBE_PROXY", "http://host:8080"):
            explicit = ["yt-dlp", "--proxy", "", "https://youtu.be/x"]
            self.assertEqual(app_module.youtube_run_argv(explicit), explicit)

    def test_youtube_ignore_errors_only_with_subtitles(self):
        with mock.patch.object(app_module, "load_settings", return_value={}):
            without = app_module.build_youtube_job(
                "https://youtu.be/dQw4w9WgXcQ", title="Test", subtitles="none"
            )
            with_subs = app_module.build_youtube_job(
                "https://youtu.be/dQw4w9WgXcQ", title="Test", subtitles="all"
            )
        self.assertNotIn("--ignore-errors", without["argv"])
        self.assertIn("--ignore-errors", with_subs["argv"])

    def test_youtube_media_output_detection(self):
        with tempfile.TemporaryDirectory() as directory:
            job = app_module.YoutubeJob(
                "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                ["yt-dlp"],
                "Test Video",
                {"subtitles": "all"},
                Path(directory),
                "Test Video",
                None,
            )
            job.started = 0
            self.assertFalse(job.has_media_output())
            (Path(directory) / "Test Video.webp").write_bytes(b"thumb")
            self.assertFalse(job.has_media_output())
            (Path(directory) / "Test Video.m4a").write_bytes(b"audio")
            self.assertFalse(job.has_media_output())
            (Path(directory) / "Test Video.mkv").write_bytes(b"video")
            self.assertTrue(job.has_media_output())

    def test_youtube_cleanup_removes_embedded_subtitle_files(self):
        with tempfile.TemporaryDirectory() as directory:
            job = app_module.YoutubeJob(
                "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                ["yt-dlp"],
                "Test Video",
                {"subtitles": "embed"},
                Path(directory),
                "Test Video",
                None,
            )
            job.started = 0
            sidecar = Path(directory) / "Test Video.nl.vtt"
            unrelated = Path(directory) / "Other.nl.vtt"
            video = Path(directory) / "Test Video.mkv"
            sidecar.write_bytes(b"subs")
            unrelated.write_bytes(b"subs")
            video.write_bytes(b"video")
            self.assertEqual(job.cleanup_subtitle_files(), 1)
            self.assertFalse(sidecar.exists())
            self.assertTrue(unrelated.exists())
            self.assertTrue(video.exists())

    def test_youtube_job_info(self):
        job = app_module.YoutubeJob(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            ["yt-dlp", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"],
            "Test Video",
            {"quality": "1080", "audio": "best", "subtitles": "none", "container": "mkv"},
            app_module.DOWNLOAD_DIR,
            "Test Video",
            None,
        )
        info = job.info()
        self.assertEqual(info["kind"], "youtube")
        self.assertEqual(info["url"], "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertEqual(info["youtube"]["quality"], "1080")
        self.assertFalse(info["needs_stream_selection"])

    def test_create_youtube_job_endpoint(self):
        with mock.patch.object(app_module, "enqueue_youtube_job") as enqueue:
            enqueue.return_value.info.return_value = {"id": "abc", "kind": "youtube"}
            response = app_module.app.test_client().post(
                "/api/youtube/jobs",
                json={
                    "url": "https://youtu.be/dQw4w9WgXcQ",
                    "title": "Test",
                    "quality": "720",
                    "subtitle_langs": "nl.*,de.*",
                    "queue": True,
                },
            )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["kind"], "youtube")
        self.assertEqual(enqueue.call_args.kwargs["quality"], "720")
        self.assertEqual(enqueue.call_args.kwargs["subtitle_langs"], "nl.*,de.*")
        self.assertTrue(enqueue.call_args.kwargs["queue"])

    def test_extension_submit_youtube(self):
        with (
            mock.patch.object(app_module, "EXT_TOKEN", "token"),
            mock.patch.object(app_module, "enqueue_youtube_job") as enqueue,
        ):
            enqueue.return_value.id = "abc"
            response = app_module.app.test_client().post(
                "/api/extension/submit",
                json={
                    "token": "token",
                    "kind": "youtube",
                    "youtube": {
                        "url": "https://youtu.be/dQw4w9WgXcQ",
                        "title": "Test Video",
                        "quality": "1080",
                        "subtitles": "all",
                        "subtitle_langs": "nl.*,de.*",
                        "cookies": "# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t0\tSID\tvalue\n",
                    },
                    "meta": {"title": "Ignored"},
                },
            )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json(), {"ok": True, "id": "abc", "kind": "youtube"})
        self.assertEqual(
            enqueue.call_args.args[0], "https://youtu.be/dQw4w9WgXcQ"
        )
        self.assertEqual(enqueue.call_args.kwargs["title"], "Test Video")
        self.assertEqual(enqueue.call_args.kwargs["subtitles"], "all")
        self.assertEqual(enqueue.call_args.kwargs["subtitle_langs"], "nl.*,de.*")
        self.assertIn("SID", enqueue.call_args.kwargs["cookies_text"])

    def test_build_youtube_job_custom_subtitle_langs(self):
        with mock.patch.object(app_module, "load_settings", return_value={}):
            data = app_module.build_youtube_job(
                "https://youtu.be/dQw4w9WgXcQ",
                title="Test",
                subtitles="embed",
                subtitle_langs="nl.*,en.*,de.*",
            )
        self.assertEqual(
            data["argv"][data["argv"].index("--sub-langs") + 1],
            "nl.*,en.*,de.*",
        )
        self.assertEqual(data["options"]["subtitle_langs"], "nl.*,en.*,de.*")

    def test_normalize_youtube_subtitle_langs(self):
        self.assertEqual(
            app_module.normalize_youtube_subtitle_langs(" nl.* , en.* "),
            "nl.*,en.*",
        )
        self.assertEqual(
            app_module.normalize_youtube_subtitle_langs(""),
            app_module.DEFAULT_YOUTUBE_SUBTITLE_LANGS,
        )
        with self.assertRaises(ValueError):
            app_module.normalize_youtube_subtitle_langs("nl.*;rm -rf")

    def test_youtube_job_update_options_only_when_queued(self):
        with tempfile.TemporaryDirectory() as directory:
            job = app_module.YoutubeJob(
                "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                ["yt-dlp"],
                "Test Video",
                {"quality": "1080", "subtitles": "none"},
                Path(directory),
                "Test Video",
                None,
            )
            job.status = "queued"
            with mock.patch.object(app_module, "load_settings", return_value={}):
                info = job.update_options(
                    quality="720",
                    subtitles="embed",
                    subtitle_langs="nl.*,de.*",
                )
            self.assertEqual(info["youtube"]["quality"], "720")
            self.assertEqual(info["youtube"]["subtitle_langs"], "nl.*,de.*")
            self.assertEqual(
                job.argv[job.argv.index("--sub-langs") + 1], "nl.*,de.*"
            )
            job.status = "running"
            with (
                mock.patch.object(app_module, "load_settings", return_value={}),
                self.assertRaises(RuntimeError),
            ):
                job.update_options(quality="480")

    def test_update_youtube_job_endpoint(self):
        job = app_module.YoutubeJob(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            ["yt-dlp"],
            "Test Video",
            {"quality": "1080", "subtitles": "none"},
            app_module.DOWNLOAD_DIR,
            "Test Video",
            None,
        )
        job.status = "queued"
        with (
            mock.patch.object(app_module, "_jobs", {job.id: job}),
            mock.patch.object(app_module, "load_settings", return_value={}),
        ):
            response = app_module.app.test_client().post(
                f"/api/jobs/{job.id}/youtube",
                json={
                    "quality": "720",
                    "audio": "all",
                    "subtitles": "embed",
                    "subtitle_langs": "nl.*,en.*,de.*",
                    "container": "mp4",
                },
            )
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["youtube"]["quality"], "720")
        self.assertEqual(data["youtube"]["subtitle_langs"], "nl.*,en.*,de.*")
        job.status = "running"
        with mock.patch.object(app_module, "_jobs", {job.id: job}):
            response = app_module.app.test_client().post(
                f"/api/jobs/{job.id}/youtube", json={"quality": "480"}
            )
        self.assertEqual(response.status_code, 409)

    def test_edit_streams_rejects_youtube_job(self):
        job = app_module.YoutubeJob(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            ["yt-dlp"],
            "Test Video",
            {},
            app_module.DOWNLOAD_DIR,
            "Test Video",
            None,
        )
        job.status = "running"
        with mock.patch.object(app_module, "_jobs", {job.id: job}):
            response = app_module.app.test_client().post(
                f"/api/jobs/{job.id}/streams", json={"video": "lang=nld"}
            )
        self.assertEqual(response.status_code, 400)


class SettingsAndQueueTests(unittest.TestCase):
    def test_settings_endpoints(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".settings.json"
            with mock.patch.object(app_module, "SETTINGS_FILE", path):
                client = app_module.app.test_client()
                saved = client.post(
                    "/api/settings",
                    json={"uploader_tag": "YTS", "resolution_tag": False},
                )
                self.assertEqual(saved.status_code, 200)
                loaded = client.get("/api/settings").get_json()
                self.assertEqual(
                    loaded,
                    {
                        "uploader_tag": "YTS",
                        "resolution_tag": False,
                        "auto_start": True,
                        "folder_movies": True,
                        "folder_series": False,
                        "folder_uploader_tag": False,
                        "folder_resolution_tag": False,
                        "avoid_dv_video": True,
                        "max_tasks": 5,
                    },
                )

    def test_legacy_settings_are_migrated(self):
        with (
            tempfile.TemporaryDirectory() as settings_dir,
            tempfile.TemporaryDirectory() as download_dir,
        ):
            target = Path(settings_dir) / "settings.json"
            legacy = Path(download_dir) / ".settings.json"
            legacy.write_text(
                json.dumps({"uploader_tag": "YTS", "auto_start": False}),
                encoding="utf-8",
            )
            with (
                mock.patch.object(app_module, "SETTINGS_FILE", target),
                mock.patch.object(app_module, "LEGACY_SETTINGS_FILE", legacy),
            ):
                loaded = app_module.load_settings()
            self.assertEqual(loaded["uploader_tag"], "YTS")
            self.assertFalse(loaded["auto_start"])
            self.assertTrue(target.exists())
            self.assertFalse(legacy.exists())

    def test_auto_start_false_queues_new_jobs(self):
        command = 'N_m3u8DL-RE.exe "https://example.com/index.mpd"'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text(
                json.dumps(
                    {"uploader_tag": "", "resolution_tag": True, "auto_start": False}
                ),
                encoding="utf-8",
            )
            with (
                mock.patch.object(app_module, "SETTINGS_FILE", path),
                mock.patch.object(app_module, "_jobs", {}),
                mock.patch.object(app_module.Job, "launch") as launch,
                mock.patch.object(
                    app_module.Job,
                    "run_probe",
                    autospec=True,
                    side_effect=lambda job: setattr(job, "status", "needs_selection"),
                ) as probe,
                mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
            ):
                response = app_module.app.test_client().post(
                    "/api/jobs", json={"command": command}
                )
                self.assertEqual(response.status_code, 201)
                job = app_module._jobs[response.get_json()["id"]]
                self.assertEqual(job.status, "needs_selection")
                self.assertTrue(job.needs_stream_selection)
                probe.assert_called_once()
                launch.assert_not_called()

    def test_explicit_start_overrides_auto_start_false(self):
        command = 'N_m3u8DL-RE.exe "https://example.com/index.mpd"'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text(
                json.dumps(
                    {"uploader_tag": "", "resolution_tag": True, "auto_start": False}
                ),
                encoding="utf-8",
            )
            with (
                mock.patch.object(app_module, "SETTINGS_FILE", path),
                mock.patch.object(app_module, "_jobs", {}),
                mock.patch.object(app_module.Job, "launch") as launch,
                mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
            ):
                response = app_module.app.test_client().post(
                    "/api/jobs", json={"command": command, "queue": False}
                )
                self.assertEqual(response.status_code, 201)
                job = app_module._jobs[response.get_json()["id"]]
                self.assertEqual(job.status, "running")
                self.assertFalse(job.needs_stream_selection)
                launch.assert_called_once()

    def test_uploader_tag_is_appended_to_save_name(self):
        command = 'N_m3u8DL-RE.exe "https://example.com/index.mpd"'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".settings.json"
            path.write_text(
                json.dumps({"uploader_tag": "YTS", "resolution_tag": True}),
                encoding="utf-8",
            )
            with (
                mock.patch.object(app_module, "SETTINGS_FILE", path),
                mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
                mock.patch.object(app_module, "detect_vod_drop_parts", return_value=None),
            ):
                argv = app_module.parse_command(
                    command, title_override="The Odyssey (2026)"
                )
        self.assertEqual(
            argv[argv.index("--save-name") + 1], "The Odyssey (2026) YTS"
        )

    def test_queue_job_waits_for_stream_selection(self):
        with (
            mock.patch.object(app_module, "_jobs", {}),
            mock.patch.object(app_module.Job, "launch") as launch,
            mock.patch.object(
                app_module.Job,
                "run_probe",
                autospec=True,
                side_effect=lambda job: setattr(job, "status", "needs_selection"),
            ) as probe,
            mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
        ):
            response = app_module.app.test_client().post(
                "/api/jobs",
                json={
                    "command": 'N_m3u8DL-RE.exe "https://example.com/index.mpd"',
                    "queue": True,
                },
            )
            self.assertEqual(response.status_code, 201)
            job = app_module._jobs[response.get_json()["id"]]
            self.assertEqual(job.status, "needs_selection")
            probe.assert_called_once()
            launch.assert_not_called()

    def test_start_queue_launches_queued_jobs(self):
        job = app_module.Job(
            'N_m3u8DL-RE.exe "https://example.com/index.mpd"',
            ["N_m3u8DL-RE", "https://example.com/index.mpd"],
        )
        with (
            mock.patch.object(app_module, "_jobs", {job.id: job}),
            mock.patch.object(app_module.Job, "launch") as launch,
        ):
            response = app_module.app.test_client().post("/api/jobs/queue/start")
            self.assertEqual(response.get_json()["started"], 1)
            launch.assert_called_once()

    def test_start_queue_launches_saved_probe_job(self):
        command = 'N_m3u8DL-RE.exe "https://example.com/index.mpd"'
        job = app_module.Job(
            command,
            ["N_m3u8DL-RE", "https://example.com/index.mpd"],
            probe_streams=True,
        )
        job.status = "needs_selection"
        job.phase = "needsSelection"
        with (
            mock.patch.object(app_module, "_jobs", {job.id: job}),
            mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
            mock.patch.object(
                app_module,
                "load_settings",
                return_value=dict(app_module.DEFAULT_SETTINGS),
            ),
            mock.patch.object(app_module.Job, "launch") as launch,
            mock.patch.object(app_module, "_queue_pump_active", {"ndl": False, "youtube": False}),
        ):
            client = app_module.app.test_client()
            saved = client.post(
                f"/api/jobs/{job.id}/streams",
                json={"tracks": {"audio": ["15"]}},
            )
            self.assertEqual(saved.get_json()["status"], "queued")
            response = client.post("/api/jobs/queue/start")
        self.assertEqual(response.get_json()["started"], 1)
        launch.assert_called_once()

    def test_delete_job_endpoint_removes_queued_job(self):
        job = app_module.Job("N_m3u8DL-RE", ["N_m3u8DL-RE"])
        job.status = "queued"
        log_path = app_module.log_file_path(job.id)
        metadata_path = app_module.metadata_file_path(job.id)
        log_path.write_text("probe", encoding="utf-8")
        metadata_path.write_text("{}", encoding="utf-8")
        with mock.patch.object(app_module, "_jobs", {job.id: job}):
            response = app_module.app.test_client().delete(f"/api/jobs/{job.id}")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(job.id, app_module._jobs)
        self.assertFalse(log_path.exists())
        self.assertFalse(metadata_path.exists())

    def test_delete_job_endpoint_removes_job_temp_directory(self):
        job = app_module.Job("N_m3u8DL-RE", ["N_m3u8DL-RE"])
        job.status = "queued"
        job.save_name = f"temp-{job.id}"
        job.save_dir = app_module.DOWNLOAD_DIR
        temp_dir = app_module.DOWNLOAD_DIR / job.save_name
        temp_dir.mkdir()
        (temp_dir / "meta.json").write_text("{}", encoding="utf-8")
        self.addCleanup(shutil.rmtree, temp_dir, True)
        with mock.patch.object(app_module, "_jobs", {job.id: job}):
            response = app_module.app.test_client().delete(f"/api/jobs/{job.id}")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(temp_dir.exists())

    def test_delete_job_endpoint_removes_empty_queue_save_folder(self):
        job = app_module.Job("N_m3u8DL-RE", ["N_m3u8DL-RE"])
        job.status = "queued"
        job.save_name = f"file-{job.id}"
        job.save_dir = app_module.DOWNLOAD_DIR / f"folder-{job.id}"
        job.save_dir.mkdir()
        self.addCleanup(shutil.rmtree, job.save_dir, True)
        with mock.patch.object(app_module, "_jobs", {job.id: job}):
            response = app_module.app.test_client().delete(f"/api/jobs/{job.id}")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(job.save_dir.exists())

    def test_delete_job_endpoint_removes_temp_and_save_folder_variants(self):
        job = app_module.Job("N_m3u8DL-RE", ["N_m3u8DL-RE"])
        job.status = "queued"
        job.save_name = f"Stage Kiss Episode 1 \u00b7 ReelFren {job.id}"
        job.save_dir = app_module.DOWNLOAD_DIR / f"Stage Kiss Episode 1 _ ReelFren {job.id}"
        job.save_dir.mkdir()
        temp_dir = app_module.DOWNLOAD_DIR / job.save_name
        temp_dir.mkdir()
        (temp_dir / "meta.json").write_text("{}", encoding="utf-8")
        self.addCleanup(shutil.rmtree, temp_dir, True)
        self.addCleanup(shutil.rmtree, job.save_dir, True)
        with mock.patch.object(app_module, "_jobs", {job.id: job}):
            response = app_module.app.test_client().delete(f"/api/jobs/{job.id}")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(temp_dir.exists())
        self.assertFalse(job.save_dir.exists())

    def test_delete_job_endpoint_removes_ndl_sanitized_temp_directory(self):
        job = app_module.Job("N_m3u8DL-RE", ["N_m3u8DL-RE"])
        job.status = "queued"
        job.save_name = f"pipe|name-{job.id}"
        job.save_dir = app_module.DOWNLOAD_DIR
        temp_dir = app_module.DOWNLOAD_DIR / f"pipe_name-{job.id}"
        temp_dir.mkdir()
        (temp_dir / "meta.json").write_text("{}", encoding="utf-8")
        self.addCleanup(shutil.rmtree, temp_dir, True)
        with mock.patch.object(app_module, "_jobs", {job.id: job}):
            response = app_module.app.test_client().delete(f"/api/jobs/{job.id}")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(temp_dir.exists())

    def test_delete_job_endpoint_removes_partial_download_files(self):
        job = app_module.Job("N_m3u8DL-RE", ["N_m3u8DL-RE"])
        job.kind = "youtube"
        job.status = "queued"
        save_dir = Path(tempfile.mkdtemp(dir=app_module.DOWNLOAD_DIR))
        self.addCleanup(shutil.rmtree, save_dir, True)
        job.save_dir = save_dir
        job.save_name = f"partial-{job.id}"
        partial = save_dir / f"{job.save_name}.f137.mp4.part"
        final = save_dir / f"{job.save_name}.mkv"
        partial.write_text("partial", encoding="utf-8")
        final.write_text("final", encoding="utf-8")
        with mock.patch.object(app_module, "_jobs", {job.id: job}):
            response = app_module.app.test_client().delete(f"/api/jobs/{job.id}")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(partial.exists())
        self.assertTrue(final.exists())

    def test_delete_job_endpoint_preserves_media_folder(self):
        job = app_module.Job("N_m3u8DL-RE", ["N_m3u8DL-RE"])
        job.status = "queued"
        job.save_name = f"media-{job.id}"
        job.save_dir = app_module.DOWNLOAD_DIR / job.save_name
        job.save_dir.mkdir()
        final = job.save_dir / f"{job.save_name}.mkv"
        final.write_text("final", encoding="utf-8")
        self.addCleanup(shutil.rmtree, job.save_dir, True)
        with mock.patch.object(app_module, "_jobs", {job.id: job}):
            response = app_module.app.test_client().delete(f"/api/jobs/{job.id}")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(final.exists())

    def test_delete_job_endpoint_rejects_running_job(self):
        job = app_module.Job("N_m3u8DL-RE", ["N_m3u8DL-RE"])
        job.status = "running"
        with mock.patch.object(app_module, "_jobs", {job.id: job}):
            response = app_module.app.test_client().delete(f"/api/jobs/{job.id}")
            self.assertEqual(response.status_code, 409)
            self.assertIn(job.id, app_module._jobs)

    def test_clear_history_preserves_queued_jobs(self):
        with (
            mock.patch.object(app_module, "_jobs", {}),
            mock.patch.object(
                app_module.Job,
                "run_probe",
                autospec=True,
                side_effect=lambda job: setattr(job, "status", "needs_selection"),
            ),
            mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
        ):
            client = app_module.app.test_client()
            response = client.post(
                "/api/jobs",
                json={
                    "command": 'N_m3u8DL-RE.exe "https://example.com/index.mpd"',
                    "queue": True,
                },
            )
            client.delete("/api/jobs")
            self.assertIn(response.get_json()["id"], app_module._jobs)


class QueueDrainingTests(unittest.TestCase):
    class FakeJob:
        def __init__(self, status, kind="ndl"):
            self.status = status
            self.phase = status
            self.kind = kind
            self.launch = mock.Mock()

    def test_queue_keeps_filling_free_slots(self):
        running = self.FakeJob("running")
        first = self.FakeJob("queued")
        second = self.FakeJob("queued")
        third = self.FakeJob("queued")
        with (
            mock.patch.object(
                app_module,
                "_jobs",
                {"running": running, "first": first, "second": second, "third": third},
            ),
            mock.patch.object(app_module, "_queue_pump_active", {"ndl": True, "youtube": False}),
            mock.patch.object(app_module, "MAX_CONCURRENT", 2),
        ):
            started, remaining = app_module.pump_queue_once()
            self.assertEqual(started, 1)
            self.assertEqual(remaining, 2)
            first.launch.assert_called_once()
            running.status = "done"

            started, remaining = app_module.pump_queue_once()
            self.assertEqual(started, 1)
            self.assertEqual(remaining, 1)
            second.launch.assert_called_once()
            first.status = "done"

            started, remaining = app_module.pump_queue_once()
            self.assertEqual(started, 1)
            self.assertEqual(remaining, 0)
            third.launch.assert_called_once()
            self.assertFalse(app_module._queue_pump_active["ndl"])

    def test_queue_pump_is_inactive_without_start(self):
        first = self.FakeJob("queued")
        with (
            mock.patch.object(app_module, "_jobs", {"first": first}),
            mock.patch.object(app_module, "_queue_pump_active", {"ndl": False, "youtube": False}),
            mock.patch.object(app_module, "MAX_CONCURRENT", 3),
        ):
            started, remaining = app_module.pump_queue_once()
        self.assertEqual(started, 0)
        self.assertEqual(remaining, 1)
        first.launch.assert_not_called()


    def test_youtube_queue_only_starts_youtube_jobs(self):
        ndl = self.FakeJob("queued", "ndl")
        youtube = self.FakeJob("queued", "youtube")
        with (
            mock.patch.object(app_module, "_jobs", {"ndl": ndl, "youtube": youtube}),
            mock.patch.object(
                app_module,
                "_queue_pump_active",
                {"ndl": False, "youtube": False},
            ),
            mock.patch.object(app_module, "MAX_CONCURRENT", 1),
        ):
            response = app_module.app.test_client().post(
                "/api/youtube/jobs/queue/start"
            )
        self.assertEqual(response.get_json()["started"], 1)
        youtube.launch.assert_called_once()
        ndl.launch.assert_not_called()

    def test_ndl_queue_only_starts_ndl_jobs(self):
        ndl = self.FakeJob("queued", "ndl")
        youtube = self.FakeJob("queued", "youtube")
        with (
            mock.patch.object(app_module, "_jobs", {"ndl": ndl, "youtube": youtube}),
            mock.patch.object(
                app_module,
                "_queue_pump_active",
                {"ndl": False, "youtube": False},
            ),
            mock.patch.object(app_module, "MAX_CONCURRENT", 1),
        ):
            response = app_module.app.test_client().post("/api/jobs/queue/start")
        self.assertEqual(response.get_json()["started"], 1)
        ndl.launch.assert_called_once()
        youtube.launch.assert_not_called()


class JobStreamEditTests(unittest.TestCase):
    def test_stream_selectors_reads_long_and_short_options(self):
        argv = [
            "N_m3u8DL-RE",
            "-sv",
            "lang=eng",
            "--select-audio=lang=nld",
        ]
        self.assertEqual(
            app_module.stream_selectors(argv),
            {"video": "lang=eng", "audio": "lang=nld"},
        )

    def test_rewrite_stream_selectors_replaces_values(self):
        command = 'N_m3u8DL-RE.exe "https://example.com/index.mpd" -sv lang=eng -sa 7'
        result = app_module.rewrite_stream_selectors(
            command, {"video": "lang=nld", "audio": "lang=eng", "subtitle": ""}
        )
        self.assertIn("--select-video lang=nld", result)
        self.assertIn("--select-audio lang=eng", result)
        self.assertNotIn("lang=eng -sa", result)
        self.assertNotIn("--select-subtitle", result)

    def test_expand_language_selector_accepts_french_aliases(self):
        expected = "lang=^fr(-[A-Za-z0-9]+)?$|^fra$|^fre$"
        for value in (
            "lang=^fr$",
            "lang=^fra$",
            "lang=^fre$",
            "lang=^fr-FR$",
            "lang=^fr$|^fre$",
        ):
            self.assertEqual(app_module.expand_language_selector(value), expected)

    def test_expand_language_selector_removes_unsupported_noncapturing_groups(self):
        self.assertEqual(
            app_module.expand_language_selector(
                "lang=^en(?:-[A-Za-z0-9]+)?$|^eng$|^fr(?:-[A-Za-z0-9]+)?$"
            ),
            "lang=^en(-[A-Za-z0-9]+)?$|^eng$|^fr(-[A-Za-z0-9]+)?$",
        )

    def test_parse_command_expands_audio_and_subtitle_language_aliases(self):
        command = (
            'N_m3u8DL-RE.exe "https://example.com/index.mpd" '
            '--select-audio "lang=^fr$" '
            '--select-subtitle "lang=^fr-FR$:for=best" '
            '--select-video "lang=^fr$"'
        )
        with mock.patch.object(app_module, "fetch_manifest_text", return_value=None):
            argv = app_module.parse_command(command)
        self.assertEqual(
            app_module.option_value(argv, "--select-audio"),
            "lang=^fr(-[A-Za-z0-9]+)?$|^fra$|^fre$",
        )
        self.assertEqual(
            app_module.option_value(argv, "--select-subtitle"),
            "lang=^fr(-[A-Za-z0-9]+)?$|^fra$|^fre$:for=best",
        )
        self.assertEqual(app_module.option_value(argv, "--select-video"), "lang=^fr$")

    def test_parse_command_preserves_advanced_language_regex(self):
        command = (
            'N_m3u8DL-RE.exe "https://example.com/index.mpd" '
            '--select-audio "lang=^fr(-|$)"'
        )
        with mock.patch.object(app_module, "fetch_manifest_text", return_value=None):
            argv = app_module.parse_command(command)
        self.assertEqual(app_module.option_value(argv, "--select-audio"), "lang=^fr(-|$)")

    def test_parse_command_keeps_unknown_language_code_exact(self):
        command = (
            'N_m3u8DL-RE.exe "https://example.com/index.mpd" '
            '-sa "lang=^sv$"'
        )
        with mock.patch.object(app_module, "fetch_manifest_text", return_value=None):
            argv = app_module.parse_command(command)
        self.assertEqual(app_module.option_value(argv, "-sa"), "lang=^sv$")

    def test_probe_run_waits_for_stream_selection(self):
        command = 'N_m3u8DL-RE.exe "https://example.com/index.mpd"'
        job = app_module.Job(command, ["N_m3u8DL-RE", "https://example.com/index.mpd"], probe_streams=True)
        self.addCleanup(job.close_log)
        self.addCleanup(lambda: app_module.log_file_path(job.id).unlink(missing_ok=True))

        class FakeStdout:
            def __iter__(self):
                return iter([
                    "INFO : Selected streams:\n",
                    "INFO : Vid Original | 1280x720 | 4528 Kbps | 1 | dvh1.05.02 | 358 Segments | Main | ~22m52s\n",
                ])

        class FakeProc:
            stdout = FakeStdout()

            def wait(self):
                return 0

        with (
            mock.patch.object(app_module.subprocess, "Popen", return_value=FakeProc()) as popen,
            mock.patch.object(app_module, "pump_queue_once"),
            mock.patch.object(app_module, "write_archived_info"),
        ):
            job._run()
        self.assertIn("--skip-download", popen.call_args.args[0])
        self.assertEqual(job.status, "needs_selection")
        self.assertEqual(job.streams.info()["video"][0]["track"], "1")

    def test_queued_job_runs_probe_during_enqueue(self):
        command = 'N_m3u8DL-RE.exe "https://example.com/index.mpd"'

        class FakeStdout:
            def __iter__(self):
                return iter([
                    "INFO : Selected streams:\n",
                    "INFO : Aud Original | 1280 Kbps | 15 | ac-3 | eng | 6CH\n",
                ])

        class FakeProc:
            stdout = FakeStdout()

            def wait(self):
                return 0

        with (
            mock.patch.object(app_module, "_jobs", {}),
            mock.patch.object(app_module.subprocess, "Popen", return_value=FakeProc()) as popen,
            mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
            mock.patch.object(app_module, "pump_queue_once"),
            mock.patch.object(app_module, "write_archived_info"),
        ):
            job = app_module.enqueue_job(
                command, ["N_m3u8DL-RE", "https://example.com/index.mpd"], queue=True
            )
        self.addCleanup(job.close_log)
        self.addCleanup(lambda: app_module.log_file_path(job.id).unlink(missing_ok=True))
        self.assertIn("--skip-download", popen.call_args.args[0])
        self.assertEqual(job.status, "needs_selection")
        self.assertEqual(job.streams.info()["audio"][0]["track"], "15")

    def test_enqueue_job_keeps_subtitle_import_without_new_keys(self):
        command = (
            "N_m3u8DL-RE https://example.com/index.mpd "
            "--save-name Test -M format=mkv"
        )
        augmented = (
            command + ' --mux-import "path=subs/nl.srt:lang=nl:name=Nederlands"'
        )
        with (
            mock.patch.object(app_module, "_jobs", {}),
            mock.patch.object(
                app_module,
                "augment_command_with_playready_keys",
                return_value=(
                    augmented,
                    [],
                    ["Ondertiteling: 1 TTML(s) toegevoegd (nl)."],
                ),
            ),
            mock.patch.object(app_module, "write_archived_info"),
        ):
            job = app_module.enqueue_job(
                command, app_module.parse_command(command), queue=True
            )
        self.addCleanup(job.close_log)
        self.addCleanup(lambda: app_module.log_file_path(job.id).unlink(missing_ok=True))
        self.assertIn("--mux-import", job.argv)

    def test_enqueue_job_attaches_stored_key_db_keys_to_command_and_argv(self):
        kid = "e315a0db6aae3454b95b8de43f650393"
        key = "0123456789abcdef0123456789abcdef"
        mpd = "https://cdn.example.com/vod/manifest.mpd"
        command = f'N_m3u8DL-RE "{mpd}" --save-name "VRT Film"'
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(
                app_module, "KEY_DB_FILE", Path(directory) / "keys.json"
            ):
                app_module.save_key_pair("VRT Film", kid, key, manifest=mpd)
                with (
                    mock.patch.object(app_module, "_jobs", {}),
                    mock.patch.object(
                        app_module,
                        "augment_command_with_playready_keys",
                        return_value=(command, [], []),
                    ),
                    mock.patch.object(app_module, "write_archived_info"),
                ):
                    job = app_module.enqueue_job(
                        command, app_module.parse_command(command), queue=True
                    )
        self.addCleanup(job.close_log)
        self.addCleanup(lambda: app_module.log_file_path(job.id).unlink(missing_ok=True))
        self.assertIn(f'--key "{kid}:{key}"', job.command)
        self.assertIn(f"{kid}:{key}", job.argv)
        self.assertEqual(job.decryption_keys.get(kid), key)

    def test_probe_argv_adds_skip_download_and_selects_all_without_filters(self):
        argv = ["N_m3u8DL-RE", "https://example.com/index.mpd"]
        expected = argv + [
            "--skip-download",
            "--select-video",
            "all",
            "--select-audio",
            "all",
            "--select-subtitle",
            "all",
        ]
        self.assertEqual(app_module.probe_argv(argv), expected)
        self.assertEqual(app_module.probe_argv(argv + ["--skip-download"]), expected)

    def test_probe_argv_preserves_existing_selectors(self):
        argv = ["N_m3u8DL-RE", "https://example.com/index.mpd", "-sa", "lang=en"]
        self.assertEqual(app_module.probe_argv(argv), argv + ["--skip-download"])

    def test_no_matched_streams_is_detected(self):
        job = app_module.Job("N_m3u8DL-RE", ["N_m3u8DL-RE"])
        job.observe("ERROR: No stream found to download\n")
        self.assertTrue(job.no_matched_streams)

    def test_requeue_without_stream_selectors_builds_probe_job(self):
        command = (
            'N_m3u8DL-RE "https://example.com/index.mpd" '
            '--save-name "L\'age de glace" '
            '-H "Referer: https://www.m6.fr/" '
            '--select-video "res=^1280x" '
            '--select-audio "lang=^nl$|^en$" '
            '--select-subtitle "lang=^nl$|^en$" '
            "-M format=mkv"
        )
        job = app_module.Job(command, app_module.parse_command(command))
        retried = mock.Mock()
        retried.id = "retry1234567"
        retried.auto_selection_retry = False
        with (
            mock.patch.object(app_module, "enqueue_job", return_value=retried) as enqueue,
            mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
        ):
            result = app_module.requeue_without_stream_selectors(job)
        self.assertIs(result, retried)
        new_command = enqueue.call_args.args[0]
        self.assertNotIn("--select-video", new_command)
        self.assertNotIn("--select-audio", new_command)
        self.assertNotIn("--select-subtitle", new_command)
        self.assertIn("-M format=mkv", new_command)
        self.assertIn("Referer: https://www.m6.fr/", new_command)
        self.assertTrue(enqueue.call_args.kwargs["queue"])
        self.assertTrue(enqueue.call_args.kwargs["probe_now"])
        self.assertTrue(retried.auto_selection_retry)

    def test_requeue_without_stream_selectors_skips_already_retried_job(self):
        command = 'N_m3u8DL-RE "https://example.com/index.mpd" -sa lang=en'
        job = app_module.Job(command, app_module.parse_command(command))
        job.auto_selection_retry = True
        with mock.patch.object(app_module, "enqueue_job") as enqueue:
            result = app_module.requeue_without_stream_selectors(job)
        self.assertIsNone(result)
        enqueue.assert_not_called()

    def test_failed_no_match_job_requeues_for_stream_selection(self):
        command = 'N_m3u8DL-RE "https://example.com/index.mpd" -sa lang=en'
        job = app_module.Job(command, app_module.parse_command(command))

        class FakeStdout:
            def __iter__(self):
                return iter(["ERROR: No stream found to download\n"])

        class FakeProc:
            stdout = FakeStdout()

            def wait(self):
                return 1

        self.addCleanup(job.close_log)
        self.addCleanup(lambda: app_module.log_file_path(job.id).unlink(missing_ok=True))
        with (
            mock.patch.object(app_module.subprocess, "Popen", return_value=FakeProc()),
            mock.patch.object(app_module, "requeue_without_stream_selectors") as retry,
            mock.patch.object(app_module, "pump_queue_once"),
            mock.patch.object(app_module, "write_archived_info"),
        ):
            job._run()
        self.assertEqual(job.status, "failed")
        retry.assert_called_once_with(job)

    def test_missing_selected_audio_requeues_for_stream_selection(self):
        command = 'N_m3u8DL-RE "https://example.com/index.mpd" -sa lang=nl'
        job = app_module.Job(command, app_module.parse_command(command))

        class FakeStdout:
            def __iter__(self):
                return iter(
                    [
                        "Selected streams:\n",
                        "Vid 1280x720 | 5000 Kbps\n",
                    ]
                )

        class FakeProc:
            stdout = FakeStdout()

            def wait(self):
                return 0

        self.addCleanup(job.close_log)
        self.addCleanup(lambda: app_module.log_file_path(job.id).unlink(missing_ok=True))
        with (
            mock.patch.object(app_module.subprocess, "Popen", return_value=FakeProc()),
            mock.patch.object(app_module, "requeue_without_stream_selectors") as retry,
            mock.patch.object(app_module, "apply_effective_resolution"),
            mock.patch.object(app_module, "pump_queue_once"),
            mock.patch.object(app_module, "write_archived_info"),
        ):
            job._run()
        self.assertEqual(job.status, "failed")
        retry.assert_called_once_with(job)

    def test_selected_audio_does_not_requeue_for_stream_selection(self):
        command = 'N_m3u8DL-RE "https://example.com/index.mpd" -sa lang=nl'
        job = app_module.Job(command, app_module.parse_command(command))

        class FakeStdout:
            def __iter__(self):
                return iter(
                    [
                        "Selected streams:\n",
                        "Vid 1280x720 | 5000 Kbps\n",
                        "Aud Dutch | nl | 128 Kbps\n",
                    ]
                )

        class FakeProc:
            stdout = FakeStdout()

            def wait(self):
                return 0

        self.addCleanup(job.close_log)
        self.addCleanup(lambda: app_module.log_file_path(job.id).unlink(missing_ok=True))
        with (
            mock.patch.object(app_module.subprocess, "Popen", return_value=FakeProc()),
            mock.patch.object(app_module, "requeue_without_stream_selectors") as retry,
            mock.patch.object(app_module, "apply_effective_resolution"),
            mock.patch.object(app_module, "pump_queue_once"),
            mock.patch.object(app_module, "write_archived_info"),
        ):
            job._run()
        self.assertEqual(job.status, "done")
        retry.assert_not_called()

    def test_update_streams_from_probe_queues_job(self):
        command = 'N_m3u8DL-RE.exe "https://example.com/index.mpd"'
        job = app_module.Job(command, ["N_m3u8DL-RE", "https://example.com/index.mpd"], probe_streams=True)
        job.status = "needs_selection"
        with mock.patch.object(app_module, "fetch_manifest_text", return_value=None):
            info = job.update_streams({"audio": "id=^(15)$:for=all"})
        self.assertEqual(info["status"], "queued")
        self.assertEqual(job.status, "queued")
        self.assertFalse(job.needs_stream_selection)

    def test_update_streams_replaces_external_subtitle_imports(self):
        command = "N_m3u8DL-RE https://example.com/index.mpd -M format=mkv"
        job = app_module.Job(
            command, ["N_m3u8DL-RE", "https://example.com/index.mpd", "-M", "format=mkv"]
        )
        job.status = "queued"
        updated = (
            command
            + ' --mux-import "path=nl.srt:lang=nl:name=Nederlands"'
        )
        with (
            mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
            mock.patch.object(
                app_module,
                "_replace_amazon_subtitle_imports",
                return_value=(updated, "Ondertiteling: 1 TTML(s) toegevoegd (nl)."),
            ) as replace,
        ):
            info = job.update_streams(
                {"audio": "for=all"}, external_subtitles=["nl"]
            )
        replace.assert_called_once()
        self.assertIn("--mux-import", info["command"])
        self.assertEqual(info["external_subtitles"][0]["languageCode"], "nl")

    def test_replace_external_subtitles_disables_mpd_subtitle_selection(self):
        command = (
            "N_m3u8DL-RE https://example.com/index.mpd "
            '-ss "for=all" -M format=mkv'
        )
        fragment = '--mux-import "path=nl.srt:lang=nl:name=nl"'
        with mock.patch.object(
            app_module,
            "_amazon_subtitle_mux_imports",
            return_value=([fragment], "Ondertiteling: 1 TTML(s) toegevoegd (nl)."),
        ):
            result, note = app_module._replace_amazon_subtitle_imports(
                command, {}, ["nl"]
            )
        tokens = shlex.split(result)
        self.assertEqual(tokens.count("-ss"), 1)
        self.assertEqual(tokens[tokens.index("-ss") + 1], "id=^$:for=all")
        self.assertIn("--mux-import", tokens)
        self.assertIn("1 TTML", note)

    def test_external_subtitle_entries_parse_mux_imports(self):
        entries = app_module._external_subtitle_entries_from_argv(
            [
                "N_m3u8DL-RE",
                "https://example.com/index.mpd",
                "--mux-import",
                "path=nl.srt:lang=nl:name=Nederlands",
                "--mux-import",
                "path=en.srt:lang=en:name=eng",
            ]
        )
        self.assertEqual(
            [(item["languageCode"], item["type"]) for item in entries],
            [("nl", "Nederlands"), ("en", "eng")],
        )

    def test_selector_for_tracks_builds_id_regex(self):
        self.assertEqual(
            app_module.selector_for_tracks(["10", "2", "10"]),
            "id=^(2|10)$:for=all",
        )
        self.assertEqual(app_module.selector_for_tracks([]), "for=all")

    def test_selector_for_tracks_accepts_named_ids(self):
        selector = app_module.selector_for_tracks(
            ["Nederlandse descriptie=96001", "Nederlands=96001"]
        )
        self.assertEqual(
            app_module.selected_track_ids(selector),
            {"Nederlandse descriptie=96001", "Nederlands=96001"},
        )

    def test_selector_for_tracks_accepts_parenthesized_ids(self):
        selector = app_module.selector_for_tracks(["textstream_nederlands_(t888)"])
        self.assertEqual(
            app_module.selected_track_ids(selector),
            {"textstream_nederlands_(t888)"},
        )

    def test_expand_multi_period_selectors_maps_equivalent_tracks(self):
        manifest = """<MPD>
          <Period id="main">
            <AdaptationSet mimeType="video/mp4">
              <Representation id="p0-720" width="1280" height="720" codecs="avc1.64001F" bandwidth="2300000"/>
              <Representation id="p0-1080" width="1920" height="1080" codecs="avc1.640028" bandwidth="4300000"/>
            </AdaptationSet>
          </Period>
          <Period id="mid-roll">
            <BaseURL>https://dai.google.com/segments/redirect/ad.mpd</BaseURL>
            <AdaptationSet mimeType="video/mp4">
              <Representation id="ad-720" width="1280" height="720" codecs="avc1.64001F" bandwidth="2300000"/>
            </AdaptationSet>
          </Period>
          <Period id="main-2">
            <AdaptationSet mimeType="video/mp4">
              <Representation id="p15-720" width="1280" height="720" codecs="avc1.64001F" bandwidth="2300000"/>
              <Representation id="p15-1080" width="1920" height="1080" codecs="avc1.640028" bandwidth="4300000"/>
            </AdaptationSet>
          </Period>
        </MPD>"""
        with mock.patch.object(app_module, "fetch_manifest_text", return_value=manifest):
            result = app_module.expand_multi_period_selectors(
                {"video": "id=^(p0-720)$:for=all"},
                ["N_m3u8DL-RE", "https://example.com/index.mpd"],
            )
        self.assertEqual(
            result["video"],
            app_module.selector_for_tracks(["p0-720", "p15-720"]),
        )
        self.assertNotIn("ad-720", result["video"])

    def test_update_streams_expands_multi_period_ids(self):
        manifest = """<MPD>
          <Period id="main">
            <AdaptationSet mimeType="video/mp4">
              <Representation id="p0-720" width="1280" height="720" codecs="avc1.64001F" bandwidth="2300000"/>
            </AdaptationSet>
          </Period>
          <Period id="main-2">
            <AdaptationSet mimeType="video/mp4">
              <Representation id="p15-720" width="1280" height="720" codecs="avc1.64001F" bandwidth="2300000"/>
            </AdaptationSet>
          </Period>
        </MPD>"""
        job = app_module.Job(
            'N_m3u8DL-RE.exe "https://example.com/index.mpd"',
            ["N_m3u8DL-RE.exe", "https://example.com/index.mpd"],
        )
        self.addCleanup(job.close_log)
        job.status = "needs_selection"
        with (
            mock.patch.object(app_module, "fetch_manifest_text", return_value=manifest),
            mock.patch.object(
                app_module,
                "load_settings",
                return_value=dict(app_module.DEFAULT_SETTINGS),
            ),
        ):
            job.update_streams({"video": "id=^(p0-720)$:for=all"})
        selected = app_module.selected_track_ids(
            app_module.stream_selectors(job.argv)["video"]
        )
        self.assertEqual(selected, {"p0-720", "p15-720"})

    def test_update_streams_remembers_selected_tracks(self):
        command = 'N_m3u8DL-RE.exe "https://example.com/index.mpd"'
        argv = app_module.parse_command(command)
        job = app_module.Job(command, argv)
        self.addCleanup(job.close_log)
        job.status = "needs_selection"
        job.streams.feed(
            "22:50:30.001 INFO : Vid Original | 1920x1080 | 5000 Kbps | 1 | avc1.640028 | 358 Segments | Main\n"
            "22:50:30.002 INFO : Vid Original | 1280x720 | 3000 Kbps | 2 | avc1.4d401f | 358 Segments | Main\n"
            "22:50:30.003 INFO : Aud Nederlands | 128 Kbps | 15 | aac | 358 Segments | Main\n"
            "22:50:30.004 INFO : Aud English | 128 Kbps | 16 | aac | 358 Segments | Main\n"
            "22:50:31.885 INFO : Selected streams:\n"
            "22:50:31.886 INFO : Vid Original | 1920x1080 | 5000 Kbps | 1 | avc1.640028 | 358 Segments | Main\n"
            "22:50:31.887 INFO : Vid Original | 1280x720 | 3000 Kbps | 2 | avc1.4d401f | 358 Segments | Main\n"
            "22:50:31.888 INFO : Aud Nederlands | 128 Kbps | 15 | aac | 358 Segments | Main\n"
            "22:50:31.889 INFO : Aud English | 128 Kbps | 16 | aac | 358 Segments | Main\n"
            "22:50:31.890 WARN : Writing meta json\n"
        )
        with (
            mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
            mock.patch.object(
                app_module,
                "load_settings",
                return_value=dict(app_module.DEFAULT_SETTINGS),
            ),
        ):
            info = job.update_streams(
                {"video": "id=^(2)$:for=all", "audio": "id=^(16)$:for=all"}
            )
        self.assertEqual([item["track"] for item in info["streams"]["video"]], ["2"])
        self.assertEqual([item["track"] for item in info["streams"]["audio"]], ["16"])
        self.assertEqual(len(info["streams"]["available_streams"]["video"]), 2)

    def test_update_streams_does_not_expand_for_all_into_every_track(self):
        command = 'N_m3u8DL-RE.exe "https://example.com/index.mpd"'
        argv = app_module.parse_command(command)
        job = app_module.Job(command, argv)
        self.addCleanup(job.close_log)
        job.status = "needs_selection"
        job.streams.feed(
            "22:50:30.001 INFO : Aud Nederlands | 128 Kbps | 15 | aac | 358 Segments | Main\n"
            "22:50:30.002 INFO : Aud English | 128 Kbps | 16 | aac | 358 Segments | Main\n"
            "22:50:30.003 INFO : Aud Deutsch | 128 Kbps | 17 | aac | 358 Segments | Main\n"
            "22:50:31.885 INFO : Selected streams:\n"
            "22:50:31.886 INFO : Aud Nederlands | 128 Kbps | 15 | aac | 358 Segments | Main\n"
            "22:50:31.887 WARN : Writing meta json\n"
        )
        with (
            mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
            mock.patch.object(
                app_module,
                "load_settings",
                return_value=dict(app_module.DEFAULT_SETTINGS),
            ),
        ):
            info = job.update_streams({"audio": "for=all"})
        self.assertEqual([item["track"] for item in info["streams"]["audio"]], ["15"])
        self.assertEqual(len(info["streams"]["available_streams"]["audio"]), 3)

    def test_edit_streams_endpoint_accepts_tracks(self):
        command = 'N_m3u8DL-RE.exe "https://example.com/index.mpd"'
        job = app_module.Job(command, ["N_m3u8DL-RE", "https://example.com/index.mpd"])
        with (
            mock.patch.object(app_module, "_jobs", {job.id: job}),
            mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
        ):
            response = app_module.app.test_client().post(
                f"/api/jobs/{job.id}/streams",
                json={"tracks": {"audio": ["15", "16"], "subtitle": []}},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json()["selectors"],
            {"audio": "id=^(15|16)$:for=all", "subtitle": "for=all"},
        )

    def test_edit_streams_endpoint_uses_selector_overrides(self):
        command = 'N_m3u8DL-RE.exe "https://example.com/index.mpd"'
        job = app_module.Job(command, ["N_m3u8DL-RE", "https://example.com/index.mpd"])
        with (
            mock.patch.object(app_module, "_jobs", {job.id: job}),
            mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
        ):
            response = app_module.app.test_client().post(
                f"/api/jobs/{job.id}/streams",
                json={
                    "tracks": {"audio": ["15"]},
                    "selectors": {"audio": "for=all", "subtitle": "for=all"},
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json()["selectors"],
            {"audio": "for=all", "subtitle": "for=all"},
        )

    def test_edit_streams_endpoint_updates_queued_job(self):
        command = 'N_m3u8DL-RE.exe "https://example.com/index.mpd" -sv lang=eng'
        job = app_module.Job(command, ["N_m3u8DL-RE", "-sv", "lang=eng"])
        with (
            mock.patch.object(app_module, "_jobs", {job.id: job}),
            mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
        ):
            client = app_module.app.test_client()
            response = client.post(
                f"/api/jobs/{job.id}/streams",
                json={"video": "lang=nld", "audio": "", "subtitle": ""},
            )
        self.assertEqual(response.status_code, 200)
        info = response.get_json()
        self.assertEqual(info["selectors"], {"video": "lang=nld"})
        self.assertEqual(job.status, "queued")

    def test_edit_streams_endpoint_keeps_probe_job_queued(self):
        command = 'N_m3u8DL-RE.exe "https://example.com/index.mpd"'
        job = app_module.Job(
            command,
            ["N_m3u8DL-RE", "https://example.com/index.mpd"],
            probe_streams=True,
        )
        job.status = "needs_selection"
        job.phase = "needsSelection"
        with (
            mock.patch.object(app_module, "_jobs", {job.id: job}),
            mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
            mock.patch.object(app_module, "start_queued_job") as start,
        ):
            response = app_module.app.test_client().post(
                f"/api/jobs/{job.id}/streams",
                json={"tracks": {"audio": ["15"]}},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(job.status, "queued")
        start.assert_not_called()

    def test_start_queued_job_starts_without_queue_pump(self):
        job = app_module.Job("N_m3u8DL-RE", ["N_m3u8DL-RE"])
        with (
            mock.patch.object(app_module, "_jobs", {job.id: job}),
            mock.patch.object(app_module.Job, "launch") as launch,
            mock.patch.object(app_module, "_queue_pump_active", {"ndl": False, "youtube": False}),
        ):
            started = app_module.start_queued_job(job)
        self.assertEqual(started, 1)
        self.assertEqual(job.status, "running")
        launch.assert_called_once()

    def test_start_queued_job_keeps_job_waiting_when_full(self):
        job = app_module.Job("N_m3u8DL-RE", ["N_m3u8DL-RE"])
        running = app_module.Job("N_m3u8DL-RE", ["N_m3u8DL-RE"])
        running.status = "running"
        with (
            mock.patch.object(app_module, "_jobs", {job.id: job, running.id: running}),
            mock.patch.object(app_module.Job, "launch") as launch,
            mock.patch.object(app_module, "MAX_CONCURRENT", 1),
            mock.patch.object(app_module, "_queue_pump_active", {"ndl": False, "youtube": False}),
        ):
            started = app_module.start_queued_job(job)
        self.assertEqual(started, 0)
        self.assertEqual(job.status, "queued")
        launch.assert_not_called()

    def test_edit_streams_endpoint_rejects_running_job(self):
        job = app_module.Job("N_m3u8DL-RE", ["N_m3u8DL-RE"])
        job.status = "running"
        with mock.patch.object(app_module, "_jobs", {job.id: job}):
            response = app_module.app.test_client().post(
                f"/api/jobs/{job.id}/streams", json={"video": "lang=nld"}
            )
        self.assertEqual(response.status_code, 409)

    def test_retry_endpoint_restarts_failed_job(self):
        command = 'N_m3u8DL-RE.exe "https://example.com/index.mpd"'
        job = app_module.Job(command, ["N_m3u8DL-RE", "https://example.com/index.mpd"])
        job.status = "failed"
        with (
            mock.patch.object(app_module, "_jobs", {job.id: job}),
            mock.patch.object(app_module.Job, "launch") as launch,
            mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
        ):
            response = app_module.app.test_client().post(
                f"/api/jobs/{job.id}/retry"
            )
        self.assertEqual(response.status_code, 201)
        self.assertNotEqual(response.get_json()["id"], job.id)
        launch.assert_called_once()

    def test_retry_endpoint_queues_when_capacity_is_full(self):
        failed = app_module.Job(
            'N_m3u8DL-RE.exe "https://example.com/index.mpd"',
            ["N_m3u8DL-RE", "https://example.com/index.mpd"],
        )
        failed.status = "failed"
        running = app_module.Job(
            'N_m3u8DL-RE.exe "https://example.com/running.mpd"',
            ["N_m3u8DL-RE", "https://example.com/running.mpd"],
        )
        running.status = "running"
        self.addCleanup(failed.close_log)
        self.addCleanup(running.close_log)
        with (
            mock.patch.object(
                app_module, "_jobs", {failed.id: failed, running.id: running}
            ),
            mock.patch.object(app_module.Job, "launch") as launch,
            mock.patch.object(app_module, "MAX_CONCURRENT", 1),
            mock.patch.object(
                app_module, "_queue_pump_active", {"ndl": False, "youtube": False}
            ),
        ):
            response = app_module.app.test_client().post(
                f"/api/jobs/{failed.id}/retry"
            )
            self.assertEqual(response.status_code, 201)
            retried = app_module._jobs[response.get_json()["id"]]
            self.assertEqual(retried.status, "queued")
            launch.assert_not_called()
            running.status = "done"
            started, remaining = app_module.pump_queue_once()
        self.assertEqual(started, 1)
        self.assertEqual(remaining, 0)
        self.assertEqual(retried.status, "running")
        launch.assert_called_once()

    def test_start_queue_launches_needs_selection_job(self):
        job = app_module.Job(
            'N_m3u8DL-RE.exe "https://example.com/index.mpd"',
            ["N_m3u8DL-RE", "https://example.com/index.mpd"],
            probe_streams=True,
        )
        job.status = "needs_selection"
        job.phase = "needsSelection"
        job.needs_stream_selection = True
        self.addCleanup(job.close_log)
        with (
            mock.patch.object(app_module, "_jobs", {job.id: job}),
            mock.patch.object(app_module.Job, "launch") as launch,
            mock.patch.object(
                app_module, "_queue_pump_active", {"ndl": False, "youtube": False}
            ),
        ):
            response = app_module.app.test_client().post("/api/jobs/queue/start")
        self.assertEqual(response.get_json()["started"], 1)
        self.assertEqual(job.status, "running")
        self.assertFalse(job.needs_stream_selection)
        launch.assert_called_once()

    def test_retry_endpoint_restarts_archived_failed_job(self):
        command = 'N_m3u8DL-RE.exe "https://example.com/index.mpd"'
        job = app_module.Job(command, ["N_m3u8DL-RE", "https://example.com/index.mpd"])
        info = {
            "id": job.id,
            "status": "failed",
            "command": command,
            "title_override": "The Odyssey (2026)",
            "archived": True,
        }
        with (
            mock.patch.object(app_module, "read_archived_info", return_value=info),
            mock.patch.object(app_module, "enqueue_job") as enqueue,
            mock.patch.object(app_module, "activate_queue") as activate,
            mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
        ):
            enqueue.return_value.info.return_value = {"id": "new"}
            response = app_module.app.test_client().post(
                f"/api/jobs/{job.id}/retry"
            )
        self.assertEqual(response.status_code, 201)
        argv = enqueue.call_args.args[1]
        self.assertEqual(argv[argv.index("--save-name") + 1], "The Odyssey (2026)")
        self.assertEqual(enqueue.call_args.kwargs["title_override"], "The Odyssey (2026)")
        self.assertTrue(enqueue.call_args.kwargs["queue"])
        activate.assert_called_once()

    def test_retry_endpoint_rejects_running_job(self):
        job = app_module.Job("N_m3u8DL-RE", ["N_m3u8DL-RE"])
        job.status = "running"
        with mock.patch.object(app_module, "_jobs", {job.id: job}):
            response = app_module.app.test_client().post(
                f"/api/jobs/{job.id}/retry"
            )
        self.assertEqual(response.status_code, 409)

    def test_start_queue_waits_for_auto_selection_retry(self):
        job = app_module.Job(
            'N_m3u8DL-RE.exe "https://example.com/index.mpd"',
            ["N_m3u8DL-RE", "https://example.com/index.mpd"],
            probe_streams=True,
        )
        job.status = "needs_selection"
        job.phase = "needsSelection"
        job.auto_selection_retry = True
        self.addCleanup(job.close_log)
        with (
            mock.patch.object(app_module, "_jobs", {job.id: job}),
            mock.patch.object(app_module.Job, "launch") as launch,
            mock.patch.object(
                app_module, "_queue_pump_active", {"ndl": False, "youtube": False}
            ),
        ):
            response = app_module.app.test_client().post("/api/jobs/queue/start")
        self.assertEqual(response.get_json()["started"], 0)
        self.assertEqual(job.status, "needs_selection")
        launch.assert_not_called()


class EffectiveResolutionTests(unittest.TestCase):
    def test_strip_name_tags(self):
        self.assertEqual(
            app_module.strip_name_tags("The Odyssey (2026) YTS", ["YTS"]),
            "The Odyssey (2026)",
        )

    def test_resolution_label_uses_width_for_widescreen(self):
        self.assertEqual(app_module._resolution_label(1920, 1080), "1080p")
        self.assertEqual(app_module._resolution_label(1920, 800), "1080p")
        self.assertEqual(app_module._resolution_label(1280, 720), "720p")
        self.assertEqual(app_module._resolution_label(1440, 1080), "1080p")
        self.assertEqual(app_module._resolution_label(3840, 1600), "2160p")

    def test_apply_effective_resolution_renames_output(self):
        directory = Path(tempfile.mkdtemp(dir=app_module.DOWNLOAD_DIR))
        settings_dir = Path(tempfile.mkdtemp(dir=app_module.DOWNLOAD_DIR))
        self.addCleanup(shutil.rmtree, directory, True)
        self.addCleanup(shutil.rmtree, settings_dir, True)
        settings_path = settings_dir / ".settings.json"
        settings_path.write_text(
            json.dumps({"uploader_tag": "YTS", "resolution_tag": True}),
            encoding="utf-8",
        )
        old_name = "The Odyssey (2026) YTS"
        output_dir = directory / old_name
        output_dir.mkdir()
        (output_dir / f"{old_name}.mkv").write_bytes(b"fake")
        argv = ["N_m3u8DL-RE", "--save-dir", str(output_dir), "--save-name", old_name]
        with (
            mock.patch.object(app_module, "SETTINGS_FILE", settings_path),
            mock.patch.object(app_module, "probe_video_resolution", return_value="720p"),
        ):
            job = app_module.Job("command", argv)
            self.addCleanup(job.close_log)
            job.started = app_module.time.time()
            result = app_module.apply_effective_resolution(job)
        new_name = "The Odyssey (2026) 720p YTS"
        folder_name = "The Odyssey (2026)"
        self.assertEqual(result, new_name)
        self.assertEqual(job.title, new_name)
        self.assertEqual(job.folder_name, folder_name)
        self.assertTrue((directory / folder_name / f"{new_name}.mkv").exists())

    def test_apply_effective_resolution_uses_folder_tag_settings(self):
        directory = Path(tempfile.mkdtemp(dir=app_module.DOWNLOAD_DIR))
        settings_dir = Path(tempfile.mkdtemp(dir=app_module.DOWNLOAD_DIR))
        self.addCleanup(shutil.rmtree, directory, True)
        self.addCleanup(shutil.rmtree, settings_dir, True)
        settings_path = settings_dir / ".settings.json"
        settings_path.write_text(
            json.dumps(
                {
                    "uploader_tag": "YTS",
                    "resolution_tag": True,
                    "folder_uploader_tag": True,
                    "folder_resolution_tag": True,
                }
            ),
            encoding="utf-8",
        )
        old_name = "The Odyssey (2026) YTS"
        output_dir = directory / old_name
        output_dir.mkdir()
        (output_dir / f"{old_name}.mkv").write_bytes(b"fake")
        argv = ["N_m3u8DL-RE", "--save-dir", str(output_dir), "--save-name", old_name]
        with (
            mock.patch.object(app_module, "SETTINGS_FILE", settings_path),
            mock.patch.object(app_module, "probe_video_resolution", return_value="720p"),
        ):
            job = app_module.Job("command", argv)
            self.addCleanup(job.close_log)
            job.started = app_module.time.time()
            result = app_module.apply_effective_resolution(job)
        new_name = "The Odyssey (2026) 720p YTS"
        self.assertEqual(result, new_name)
        self.assertEqual(job.folder_name, new_name)
        self.assertTrue((directory / new_name / f"{new_name}.mkv").exists())

    def test_apply_effective_resolution_skips_when_disabled(self):
        directory = Path(tempfile.mkdtemp(dir=app_module.DOWNLOAD_DIR))
        settings_dir = Path(tempfile.mkdtemp(dir=app_module.DOWNLOAD_DIR))
        self.addCleanup(shutil.rmtree, directory, True)
        self.addCleanup(shutil.rmtree, settings_dir, True)
        settings_path = settings_dir / ".settings.json"
        settings_path.write_text(
            json.dumps({"uploader_tag": "YTS", "resolution_tag": False}),
            encoding="utf-8",
        )
        old_name = "The Odyssey (2026) YTS"
        (directory / f"{old_name}.mkv").write_bytes(b"fake")
        argv = ["N_m3u8DL-RE", "--save-dir", str(directory), "--save-name", old_name]
        with mock.patch.object(app_module, "SETTINGS_FILE", settings_path):
            job = app_module.Job("command", argv)
            result = app_module.apply_effective_resolution(job)
        self.assertIsNone(result)
        self.assertTrue((directory / f"{old_name}.mkv").exists())


class StaticAssetTests(unittest.TestCase):
    def test_index_static_links_are_versioned(self):
        html = app_module.app.test_client().get("/").get_data(as_text=True)
        version = re.escape(app_module.APP_VERSION)
        self.assertRegex(html, rf"/static/style\.css\?v={version}-\d+")
        self.assertRegex(html, rf"/static/app\.js\?v={version}-\d+")

    def test_index_shows_app_version(self):
        html = app_module.app.test_client().get("/").get_data(as_text=True)
        self.assertIn(f">{app_module.APP_DISPLAY_VERSION}<", html)

    def test_progress_widgets_only_render_for_running_jobs(self):
        js = app_module.STATIC_DIR.joinpath("streams.js").read_text(encoding="utf-8")
        self.assertEqual(js.count("job.status !== 'running'"), 2)
        self.assertIn("function buildProgress(job) {\n    if (!job || job.status !== 'running') return null;", js)
        self.assertIn("function buildActive(job) {\n    if (!job || job.status !== 'running') return null;", js)

    def test_index_has_terminal_tab(self):
        html = app_module.app.test_client().get("/").get_data(as_text=True)
        js = app_module.STATIC_DIR.joinpath("app.js").read_text(encoding="utf-8")
        i18n = app_module.STATIC_DIR.joinpath("i18n.js").read_text(encoding="utf-8")
        self.assertIn('data-tab="terminal"', html)
        self.assertIn('id="panel-terminal"', html)
        self.assertIn('id="terminal-frame"', html)
        self.assertIn("terminal: document.getElementById('panel-terminal')", js)
        self.assertIn("['youtube', 'terminal', 'keys'].includes(name)", js)
        self.assertIn("'tab.terminal'", i18n)
        self.assertIn("'terminal.disabled'", i18n)

    def test_index_has_key_database_button(self):
        html = app_module.app.test_client().get("/").get_data(as_text=True)
        js = app_module.STATIC_DIR.joinpath("app.js").read_text(encoding="utf-8")
        i18n = app_module.STATIC_DIR.joinpath("i18n.js").read_text(encoding="utf-8")
        css = app_module.STATIC_DIR.joinpath("style.css").read_text(encoding="utf-8")
        self.assertIn('id="keyDb"', html)
        self.assertIn('id="panel-keys"', html)
        self.assertIn("keys: document.getElementById('panel-keys')", js)
        self.assertIn("'/api/keys'", js)
        self.assertIn("'/api/keys'", js)
        self.assertIn("T('keyDb.empty')", js)
        self.assertNotIn("TR('keyDb.download')", js)
        self.assertNotIn("TR('keyDb.empty')", js)
        self.assertNotIn("/api/keys/vcard", js)
        self.assertNotIn("key-vcard", js)
        self.assertNotIn(".download = ''", js)
        self.assertNotIn("'keyDb.download'", i18n)
        self.assertIn("'keyDb.all'", i18n)
        self.assertIn("document.createElement('details')", js)
        self.assertIn("card.className = 'key-db-card'", js)
        self.assertIn("value.textContent = `${kid}:${key}`", js)
        self.assertIn("key-db-card", js)
        self.assertIn("key-db-head", js)
        self.assertIn("key-db-body", js)
        self.assertIn("key-db-row", js)
        self.assertIn("key-db-provider", js)
        self.assertIn("keyDbProviders", js)
        self.assertIn("key-db-filter", js)
        self.assertIn("function providerBadge(job)", js)
        self.assertNotIn("card.open = true", js)
        self.assertNotIn("setAttribute('open'", js)
        self.assertIn("'action.keyDb'", i18n)
        self.assertIn("provider-netflix", css)
        self.assertIn("KEY_DB_COPY_ICON", js)
        self.assertIn("keyDbCopyButton(manifest, T('keyDb.copyManifest'))", js)
        self.assertIn("keyDbCopyButton(pair, T('keyDb.copyKey'))", js)
        self.assertIn("'keyDb.manifest':", i18n)
        self.assertIn("'keyDb.copyKey':", i18n)
        self.assertIn("'keyDb.copyManifest':", i18n)
        self.assertIn(".key-db-manifest-row", css)
        self.assertIn(".key-db-copy", css)

    def test_copy_buttons_have_non_secure_context_fallback(self):
        js = app_module.STATIC_DIR.joinpath("app.js").read_text(encoding="utf-8")
        log_js = app_module.STATIC_DIR.joinpath("log.js").read_text(encoding="utf-8")
        i18n = app_module.STATIC_DIR.joinpath("i18n.js").read_text(encoding="utf-8")
        self.assertIn("async function copyToClipboard(value)", js)
        self.assertIn("async function copyToClipboard(value)", log_js)
        self.assertIn("document.execCommand('copy')", js)
        self.assertIn("document.execCommand('copy')", log_js)
        self.assertIn("await copyToClipboard(value)", js)
        self.assertIn("await copyToClipboard(logText)", log_js)
        self.assertIn("if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function')", js)
        self.assertIn("if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function')", log_js)
        self.assertEqual(i18n.count("'action.copyFailed':"), 3)

    def test_provider_detection_and_badge_markers(self):
        self.assertEqual(app_module.detect_provider(service="NF"), "netflix")
        self.assertEqual(app_module.detect_provider(service="STREAMZ"), "streamz")
        self.assertEqual(
            app_module.detect_provider(command="N_m3u8DL-RE https://www.netflix.com/watch/1"),
            "netflix",
        )
        self.assertEqual(
            app_module.detect_provider(
                command="N_m3u8DL-RE https://www.streamz.be/video/1"
            ),
            "streamz",
        )
        job = app_module.UnshackleJob(
            ["unshackle", "--debug", "dl", "NF", "80057281"],
            "NF",
            "80057281",
            True,
            True,
            display_title="Stranger Things S01E01",
        )
        self.assertEqual(job.info()["provider"], "netflix")
        js = app_module.STATIC_DIR.joinpath("app.js").read_text(encoding="utf-8")
        css = app_module.STATIC_DIR.joinpath("style.css").read_text(encoding="utf-8")
        self.assertIn("function providerBadge(job)", js)
        self.assertIn("provider-netflix", css)

    def test_terminal_config_requires_web_credentials(self):
        with mock.patch.multiple(
            app_module,
            WEB_USER="",
            WEB_PASSWORD="",
            TERMINAL_PORT="7681",
            TERMINAL_PUBLIC_URL="",
        ):
            response = app_module.app.test_client().get("/api/terminal/config")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.get_json()["enabled"])

        token = base64.b64encode(b"debug:secret").decode("ascii")
        with mock.patch.multiple(
            app_module,
            WEB_USER="debug",
            WEB_PASSWORD="secret",
            TERMINAL_PORT="7681",
            TERMINAL_PUBLIC_URL="",
        ):
            response = app_module.app.test_client().get(
                "/api/terminal/config",
                headers={"Authorization": f"Basic {token}"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json(), {"enabled": True, "port": "7681", "url": ""}
        )

    def test_docker_has_unshackle_terminal_stack(self):
        root = Path(app_module.__file__).resolve().parent
        dockerfile = root.joinpath("Dockerfile").read_text(encoding="utf-8")
        compose = root.joinpath("docker-compose.yml").read_text(encoding="utf-8")
        script = root.joinpath("start-app.sh").read_text(encoding="utf-8")
        self.assertIn("ARG TTYD_VERSION=1.7.7", dockerfile)
        self.assertIn("ARG SHAKA_PACKAGER_VERSION=2.6.1", dockerfile)
        self.assertIn("ca-certificates curl git unzip xz-utils", dockerfile)
        self.assertIn("ttyd.${ttydarch}", dockerfile)
        self.assertIn("packager-linux-${shakaarch}", dockerfile)
        self.assertIn(
            'RUN case "${TARGETARCH:-amd64}" in amd64) shakaarch=x64 ;; '
            "arm64) shakaarch=arm64 ;;",
            dockerfile,
        )
        self.assertIn("/opt/unshackle", dockerfile)
        self.assertIn("unshackle/archive/refs/heads/${UNSHACKLE_REF}.tar.gz", dockerfile)
        self.assertIn("COPY patches/patch_unshackle.py /tmp/patch_unshackle.py", dockerfile)
        self.assertIn("/opt/unshackle/bin/python /tmp/patch_unshackle.py", dockerfile)
        patch = root.joinpath("patches/patch_unshackle.py").read_text(encoding="utf-8")
        self.assertIn('headers={"Range": "bytes=0-1"}, stream=True', patch)
        self.assertIn('have_keys = bool(getattr(drm, "content_keys", None))', patch)
        self.assertIn('READ_TIMEOUT = 120', patch)
        self.assertIn('config.network.get("read_timeout")', patch)
        self.assertIn('"Range": "bytes=0-1"', patch)
        self.assertIn('rest["timeout"] = (10, 10)', patch)
        self.assertIn("EXPOSE 8000 7681", dockerfile)
        self.assertIn('ENTRYPOINT ["/usr/local/bin/start-app.sh"]', dockerfile)
        self.assertIn('"${TERMINAL_PORT:-7681}:${TERMINAL_PORT:-7681}"', compose)
        self.assertIn('"${UNSHACKLE_DIR:-./unshackle}:/unshackle"', compose)
        self.assertIn("WEB_USER}:${WEB_PASSWORD}", script)
        self.assertIn("-w /unshackle", script)
        self.assertIn("/root/.config/unshackle", script)

    def test_mobile_bottom_nav_css_present(self):
        css = app_module.STATIC_DIR.joinpath("style.css").read_text(encoding="utf-8")
        self.assertIn("position: fixed", css)
        self.assertIn("bottom: calc(84px", css)
        self.assertIn("backdrop-filter: none", css)
        self.assertIn("z-index: 60", css)

    def test_queue_track_editor_present(self):
        js = app_module.STATIC_DIR.joinpath("app.js").read_text(encoding="utf-8")
        css = app_module.STATIC_DIR.joinpath("style.css").read_text(encoding="utf-8")
        self.assertIn("mode: 'tracks'", js)
        self.assertIn("box.type = 'checkbox'", js)
        self.assertIn("draft.tracks[kind]", js)
        self.assertIn(".track-row", css)

    def test_jobs_are_collapsible(self):
        js = app_module.STATIC_DIR.joinpath("app.js").read_text(encoding="utf-8")
        css = app_module.STATIC_DIR.joinpath("style.css").read_text(encoding="utf-8")
        self.assertIn("collapsedJobs", js)
        self.assertIn("jobStatuses", js)
        self.assertNotIn("collapsedJobs.has(job.id) || job.status !== 'running'", js)
        self.assertNotIn("job.status === 'failed' && !job.archived", js)
        self.assertIn("job-toggle", js)
        self.assertIn("job-details", js)
        self.assertIn(".job-details[hidden]", css)

    def test_extension_command_uses_metadata_title(self):
        root = Path(app_module.__file__).resolve().parent
        history = root.joinpath("extension/src/ui/history.min.js").read_text(encoding="utf-8")
        popup = root.joinpath("extension/src/ui/popup.min.js").read_text(encoding="utf-8")
        self.assertIn("metaName=e&&e.meta?wp2Name(e)", history)
        self.assertIn("metaName=e&&e.meta?wp2Name(e)", popup)
        self.assertIn('"manifest"!==titleName.toLowerCase()', history)
        self.assertIn('"manifest"!==titleName.toLowerCase()', popup)
        self.assertIn("function wp2CleanTitle", history)
        self.assertIn("function wp2CleanTitle", popup)
        self.assertIn("VTM\\s*GO|VRT\\s*MAX|Streamz|Netflix|Play\\.tv|Disney\\+", history)
        self.assertIn("VTM\\s*GO|VRT\\s*MAX|Streamz|Netflix|Play\\.tv|Disney\\+", popup)
        self.assertIn("^(?:blue beetle|wonka)$/i", history)
        self.assertIn("^(?:blue beetle|wonka)$/i", popup)

    def test_extension_extracts_disney_episode_metadata(self):
        root = Path(app_module.__file__).resolve().parent
        bundle = root.joinpath("extension/src/library/main/bundle.min.js").read_text(
            encoding="utf-8"
        )
        self.assertIn("function wp2DisneyMetaFrom", bundle)
        self.assertIn("function wp2CaptureDisney", bundle)
        self.assertIn("function wp2InspectDisneyText", bundle)
        self.assertIn("function wp2InspectYearText", bundle)
        self.assertIn("__wp2DisneyJsonHook", bundle)
        self.assertIn("seasonSequenceNumber", bundle)
        self.assertIn("episodeSequenceNumber", bundle)
        self.assertIn("internalTitle", bundle)
        self.assertIn("Seizoen|Season", bundle)
        self.assertIn('"Wonka":"2023"', bundle)
        self.assertIn("wp2InspectYearText(e,t);const n=u.getManifestType(e)", bundle)
        self.assertIn("u.host===v.host&&u.pathname===v.pathname", bundle)

    def test_extension_version_labels_show_scripts_version(self):
        root = Path(app_module.__file__).resolve().parent
        popup = root.joinpath("extension/src/ui/popup.min.js").read_text(encoding="utf-8")
        html = root.joinpath("extension/src/ui/popup.html").read_text(encoding="utf-8")
        css = root.joinpath("extension/src/ui/popup.css").read_text(encoding="utf-8")
        i18n = root.joinpath("extension/src/ui/i18n.js").read_text(encoding="utf-8")
        background = root.joinpath("extension/src/library/background/bundle.min.js").read_text(encoding="utf-8")
        readme = root.joinpath("README.md").read_text(encoding="utf-8")
        self.assertIn('id="versionScripts"', html)
        self.assertIn(".version.scripts", css)
        self.assertIn("function wp2VCompare", popup)
        self.assertIn('ssT("popup.activeVersion","Active: {version}"', popup)
        self.assertIn('ssT("popup.scriptsVersion","Scripts: {version}"', popup)
        self.assertIn('ssT("popup.availableVersion","Version Available: {version}"', popup)
        self.assertIn('e.wp2Live&&e.wp2Live.version', popup)
        self.assertIn('ssT("popup.updated","Updated {version}"', popup)
        self.assertIn('<script src="i18n.js"></script>', html)
        self.assertIn("function ssT(key, fallback, vars)", i18n)
        self.assertIn("window.ssT = ssT;", i18n)
        self.assertNotIn('c.textContent="Active: "+r.data.version', popup)
        self.assertIn("async function liveAvailableVersion()", background)
        self.assertIn('if("LIVE_VERSION"===e.type){liveAvailableVersion()', background)
        self.assertIn("effective script version as **Scripts**", readme)
        self.assertIn("package changes still require installing a new CRX", readme)
        self.assertIn("**Version Available** shows `unknown`", readme)

    def test_extension_live_options_ui_bridge(self):
        root = Path(app_module.__file__).resolve().parent
        manifest = json.loads(
            root.joinpath("extension/src/manifest.json").read_text(encoding="utf-8")
        )
        shell = root.joinpath("extension/src/ui/options-shell.js").read_text(encoding="utf-8")
        bridge = root.joinpath("extension/src/ui/options-live.js").read_text(encoding="utf-8")
        background = root.joinpath("extension/src/library/background/live-ui.js").read_text(encoding="utf-8")
        readme = root.joinpath("README.md").read_text(encoding="utf-8")
        self.assertEqual(manifest["options_ui"]["page"], "ui/options-shell.html")
        self.assertIn("ui/options-live.html", manifest["sandbox"]["pages"])
        self.assertEqual(
            manifest["background"]["service_worker"], "library/background/live.js"
        )
        self.assertIn("LIVE_OPTIONS_GET", shell)
        self.assertIn("LIVE_OPTIONS_FETCH", shell)
        self.assertIn("LIVE_OPTIONS_PERMISSIONS", shell)
        self.assertIn("LIVE_OPTIONS_GET", bridge)
        self.assertIn("LIVE_OPTIONS_PERMISSIONS", bridge)
        self.assertIn("window.fetch = fetchProxy", bridge)
        self.assertIn("ui/options.html", background)
        self.assertIn("ui/options.css", background)
        self.assertIn("ui/options.js", background)
        self.assertIn("wp2LiveUi", background)
        self.assertIn("Options page", readme)

    def test_queue_panels_follow_active_tab(self):
        js = app_module.STATIC_DIR.joinpath("app.js").read_text(encoding="utf-8")
        self.assertIn("let activeTab = 'ndl';", js)
        self.assertIn("activeTab = target;", js)
        self.assertIn("panel.hidden = activeTab !== kind || waiting.length === 0;", js)
        self.assertIn("panel.hidden = key !== target", js)
        self.assertIn("const fileKind = activeTab === 'youtube' ? 'youtube' : 'ndl';", js)
        self.assertIn("renderFiles(lastFiles);", js)

    def test_task_lists_are_split_by_kind(self):
        html = app_module.app.test_client().get("/").get_data(as_text=True)
        js = app_module.STATIC_DIR.joinpath("app.js").read_text(encoding="utf-8")
        for marker in (
            'id="busy-jobs"',
            'id="busy-job-count"',
            'id="finished-jobs"',
            'id="finished-job-count"',
        ):
            self.assertIn(marker, html)
        self.assertIn("renderJobItem(job, false)", js)
        self.assertIn("renderJobItem(job, true)", js)

    def test_visible_app_uses_streamhub_and_videohub_names(self):
        html = app_module.app.test_client().get("/").get_data(as_text=True)
        i18n = app_module.STATIC_DIR.joinpath("i18n.js").read_text(encoding="utf-8")
        js = app_module.STATIC_DIR.joinpath("app.js").read_text(encoding="utf-8")
        self.assertIn('data-i18n="tab.ndl">Streamhub', html)
        self.assertIn('data-i18n="tab.youtube">VideoHub', html)
        self.assertIn("'tab.ndl': 'Streamhub'", i18n)
        self.assertIn("'tab.youtube': 'VideoHub'", i18n)
        self.assertIn("'panel.ndlTasks': 'Streamhub-taken'", i18n)
        self.assertIn("'panel.ndlQueue': 'Streamhub-wachtrij'", i18n)
        self.assertIn("'panel.youtubeTasks': 'VideoHub-taken'", i18n)
        self.assertNotIn("StreamHubs", i18n)
        self.assertIn("`VideoHub - ${job.title || job.url}`", js)

    def test_youtube_queue_editor_and_subtitle_langs_present(self):
        js = app_module.STATIC_DIR.joinpath("app.js").read_text(encoding="utf-8")
        html = app_module.app.test_client().get("/").get_data(as_text=True)
        self.assertIn("buildYoutubeQueueEditor", js)
        self.assertIn("/api/jobs/${job.id}/youtube", js)
        self.assertIn("subtitle_langs", js)
        self.assertIn('id="youtube-subtitle-langs"', html)

    def test_extension_youtube_defaults_present(self):
        root = Path(app_module.__file__).resolve().parent
        options = root.joinpath("extension/src/ui/options.js").read_text(encoding="utf-8")
        popup = root.joinpath("extension/src/ui/popup.html").read_text(encoding="utf-8")
        youtube = root.joinpath("extension/src/ui/youtube.js").read_text(encoding="utf-8")
        manifest = json.loads(
            root.joinpath("extension/src/manifest.json").read_text(encoding="utf-8")
        )
        self.assertIn('youtube_quality: "1080"', options)
        self.assertIn('youtube_button_action: "copy_send"', options)
        self.assertIn('id="youtube-urls"', popup)
        self.assertNotIn('id="youtube-summary"', popup)
        self.assertNotIn('id="youtube-url"', popup)
        self.assertNotIn('id="youtube-quality"', popup)
        self.assertIn("cfg.youtube_subtitle_langs", youtube)
        self.assertIn("data.subtitle_langs", youtube)
        self.assertIn("chrome.cookies.getAll", youtube)
        self.assertIn("data.cookies", youtube)
        self.assertIn("cookies", manifest["permissions"])

    def test_probe_queue_ui_present(self):
        js = app_module.STATIC_DIR.joinpath("app.js").read_text(encoding="utf-8")
        i18n = app_module.STATIC_DIR.joinpath("i18n.js").read_text(encoding="utf-8")
        self.assertIn("job.status === 'needs_selection'", js)
        self.assertIn("edit.probeHint", js)
        self.assertIn("phase.needsSelection", i18n)

    def test_all_streams_buttons_present(self):
        js = app_module.STATIC_DIR.joinpath("app.js").read_text(encoding="utf-8")
        i18n = app_module.STATIC_DIR.joinpath("i18n.js").read_text(encoding="utf-8")
        css = app_module.STATIC_DIR.joinpath("style.css").read_text(encoding="utf-8")
        self.assertIn("action.allAudio", js)
        self.assertIn("action.allSubs", js)
        self.assertIn("draft.all[kind]", js)
        self.assertIn("selectors: Object.fromEntries", js)
        self.assertIn("result[kind] = configuredQueueStreamItems(job, kind).map", js)
        self.assertIn("function queueStreamKey(kind, item)", js)
        self.assertIn("const id = queueStreamKey(kind, item)", js)
        self.assertIn("draft.tracks[kind].includes(id)", js)
        self.assertIn("queueStreamTrackLookup(job, kind)", js)
        self.assertNotIn("const id = String(item.track)", js)
        self.assertNotIn("result[kind] = items.length && text ? selectedTrackIds", js)
        self.assertEqual(i18n.count("'action.allAudio':"), 3)
        self.assertEqual(i18n.count("'action.allSubs':"), 3)
        self.assertEqual(i18n.count("'edit.allHint':"), 3)
        self.assertIn(".track-quick", css)

    def test_options_expose_folder_naming_controls(self):
        html = app_module.app.test_client().get("/options").get_data(as_text=True)
        js = app_module.STATIC_DIR.joinpath("options.js").read_text(encoding="utf-8")
        css = app_module.STATIC_DIR.joinpath("style.css").read_text(encoding="utf-8")
        i18n = app_module.STATIC_DIR.joinpath("i18n.js").read_text(encoding="utf-8")
        self.assertEqual(html.count('class="options-group"'), 7)
        self.assertNotIn('unshackle.yaml', html)
        self.assertIn('data-options-tab="app"', html)
        self.assertIn('data-options-tab="unshackle"', html)
        self.assertIn('id="unshackleConfigEditor"', html)
        self.assertIn('id="saveUnshackleConfig"', html)
        self.assertIn('class="options-actions"', html)
        self.assertIn('data-i18n="options.subtitle">Instellingen</span>', html)
        self.assertIn('class="option-item', html)
        self.assertIn('class="toggle"', html)
        self.assertNotIn('class="switch option-switch"', html)
        self.assertIn(".options-group", css)
        self.assertIn(".group-hint", css)
        self.assertIn(".option-item", css)
        self.assertIn(".toggle", css)
        for control in (
            "folderMovies",
            "folderSeries",
            "folderUploaderTag",
            "folderResolutionTag",
            "avoidDvVideo",
        ):
            self.assertIn(f'id="{control}"', html)
        self.assertIn("folder_movies: folderMoviesEl.checked", js)
        self.assertIn("folder_series: folderSeriesEl.checked", js)
        self.assertIn("folder_uploader_tag: folderUploaderEl.checked", js)
        self.assertIn("folder_resolution_tag: folderResolutionEl.checked", js)
        self.assertIn("avoid_dv_video: avoidDvVideoEl.checked", js)
        for key in (
            "options.groupNames",
            "options.groupNamesHelp",
            "options.folderGroup",
            "options.folderGroupHelp",
            "options.folderMovies",
            "options.folderSeries",
            "options.folderNames",
            "options.folderUploaderTag",
            "options.folderResolutionTag",
            "options.folderNamesHelp",
            "options.dvGroup",
            "options.dvGroupHelp",
            "options.avoidDvVideo",
            "options.avoidDvVideoHelp",
            "options.groupStart",
        ):
            self.assertEqual(i18n.count(f"'{key}':"), 3)

    def test_options_use_configurator_studio_layout(self):
        html = app_module.app.test_client().get("/options").get_data(as_text=True)
        js = app_module.STATIC_DIR.joinpath("options.js").read_text(encoding="utf-8")
        css = app_module.STATIC_DIR.joinpath("style.css").read_text(encoding="utf-8")
        i18n = app_module.STATIC_DIR.joinpath("i18n.js").read_text(encoding="utf-8")
        self.assertIn('class="shell options-shell"', html)
        self.assertNotIn('unshackle.yaml', html)
        self.assertNotIn('unshackle.yaml', js)
        self.assertNotIn('unshackle.yaml', i18n.lower())
        self.assertIn('class="panel options-studio"', html)
        self.assertIn('class="config-sidebar"', html)
        self.assertIn('id="yamlSectionNav"', html)
        self.assertIn('id="appSearch"', html)
        self.assertIn('id="yamlSearch"', html)
        self.assertIn('id="yamlSectionTitle"', html)
        self.assertNotIn('id="yamlStatus"', html)
        self.assertIn('id="yamlSecretDismiss"', html)
        self.assertIn('id="yamlAdvanced"', html)
        self.assertIn('id="yamlAddBackdrop"', html)
        self.assertIn('id="yamlAddBlocks"', html)
        self.assertIn('id="yamlAddControl"', html)
        self.assertIn('options.yamlAdvanced', html)
        self.assertIn('crisperfx.yamlSecretNoticeDismissed', js)
        self.assertIn('yaml-heading-desc', js)
        self.assertIn('yamlEffectiveWidget', js)
        self.assertIn('yamlOptionValues', js)
        self.assertIn('option === value', js)
        self.assertIn('yamlResetButton', js)
        self.assertIn('pathMove', js)
        self.assertIn('yamlComboboxControl', js)
        self.assertIn('yamlNumberControl', js)
        self.assertIn('yamlUrlControl', js)
        self.assertIn('yamlTemplateControl', js)
        self.assertIn('openYamlAddModal', js)
        self.assertIn('yamlAddValueControl', js)
        self.assertIn('yamlAvailableBlocks', js)
        self.assertIn('yamlEnsurePath', js)
        self.assertIn('yamlRenderBlockList', js)
        self.assertNotIn("window.prompt(T('options.yamlKeyPrompt')", js)
        self.assertIn("yamlAdvanced = localStorage.getItem('crisperfx.yamlAdvanced')", js)
        self.assertIn('return yamlPasswordControl(value, path)', js)
        self.assertIn("yamlDescriptionText(full)", js)
        self.assertIn("row.classList.add('has-delete')", js)
        self.assertIn('.yaml-field-row.has-delete', css)
        self.assertIn('.yaml-advanced', css)
        self.assertIn('.yaml-list-actions', css)
        self.assertIn('.yaml-unit', css)
        self.assertIn('.yaml-combo', css)
        self.assertIn('.yaml-modal', css)
        self.assertIn('.yaml-block-item', css)
        self.assertIn('.yaml-note', css)
        self.assertIn("field.append(row);\n  const description = yamlDescription(full)", js)
        self.assertLess(html.index('id="yamlSearch"'), html.index('id="yamlWorkspace"'))
        self.assertNotIn('id="appStats"', html)
        self.assertNotIn('id="yamlStats"', html)
        self.assertNotIn('config-stats', html)
        self.assertNotIn('data-count=', html)
        self.assertIn('data-i18n="options.unshackleHint">Edit the CDM config</p>', html)
        self.assertNotIn('importBtn', html)
        self.assertNotIn('fileInput', html)
        self.assertIn(".options-studio", css)
        self.assertIn(".config-sidebar", css)
        self.assertNotIn(".config-stats", css)
        self.assertIn(".section-head", css)
        self.assertIn(".yaml-secret", css)
        self.assertIn("function renderYamlNav()", js)
        self.assertIn("yamlSectionTitle", js)
        self.assertNotIn("function renderYamlStats()", js)
        self.assertNotIn("function renderAppStats()", js)
        self.assertIn("function filterAppOptions()", js)
        self.assertIn("secretKey = /(api[_-]?key|token|secret|password|passwd|credential|username|client[_-]?id)/i", js)
        for key in (
            "options.configStudio",
            "options.configNav",
            "options.yamlLinked",
            "options.configIntro",
            "options.searchSettings",
            "options.countValues",
            "options.yamlSecretNotice",
            "options.yamlSearch",
            "options.yamlOverview",
            "options.yamlSearchResults",
            "options.yamlUnsaved",
            "options.yamlAdvanced",
            "options.yamlType",
            "options.yamlOptions",
            "options.yamlDefault",
            "options.yamlWidget",
            "options.yamlReset",
            "options.yamlInvalidUrl",
            "options.yamlAddTitle",
            "options.yamlValue",
            "options.yamlNoBlocks",
            "options.yamlEmptyContainer",
            "options.unshackleHint",
        ):
            self.assertEqual(i18n.count(f"'{key}':"), 3)
        self.assertIn("'options.unshackleHint': 'Edit the CDM config'", i18n)

    def test_docker_uses_ffmpeg9_for_dovi(self):
        root = Path(app_module.__file__).resolve().parent
        dockerfile = root.joinpath("Dockerfile").read_text(encoding="utf-8")
        self.assertIn("ARG FFMPEG_RELEASE=autobuild-2026-12-18-12-47", dockerfile)
        self.assertIn("ARG FFMPEG_BUILD=ffmpeg-n9.1-55-g7b14643730", dockerfile)
        self.assertIn(
            "${FFMPEG_BUILD}-${ffarch}-${FFMPEG_VARIANT}.tar.xz", dockerfile
        )
        self.assertIn("amd64) ffarch=linux64 ;; arm64) ffarch=linuxarm64", dockerfile)
        self.assertIn("FFMPEG_BINARY=/usr/bin/ffmpeg", dockerfile)
        self.assertIn("mkvtoolnix", dockerfile)
        self.assertIn("ARG DENO_VERSION=2.9.8", dockerfile)
        self.assertIn("deno-${denoarch}-unknown-linux-gnu.zip", dockerfile)
        self.assertIn("amd64) denoarch=x86_64 ;; arm64) denoarch=aarch64", dockerfile)
        requirements = root.joinpath("requirements.txt").read_text(encoding="utf-8")
        self.assertIn("yt-dlp[default,curl-cffi]", requirements)
        source = Path(app_module.__file__).read_text(encoding="utf-8")
        self.assertIn("muxer=mkvmerge", source)
        self.assertIn("ln -sf /usr/local/bin/ffmpeg /usr/bin/ffmpeg", dockerfile)
        self.assertIn("/usr/bin/ffmpeg -version", dockerfile)
        self.assertNotIn("unzip ffmpeg libstdc++6", dockerfile)

    def test_file_list_includes_mp4_and_audio_outputs(self):
        with tempfile.TemporaryDirectory(dir=app_module.DOWNLOAD_DIR) as directory:
            root = Path(directory)
            for name in ("movie.mp4", "clip.mkv", "track.m4a"):
                (root / name).write_bytes(b"x")
            (root / "notes.txt").write_text("x", encoding="utf-8")
            (root / ".hidden.mp4").write_bytes(b"x")
            with mock.patch.object(app_module, "DOWNLOAD_DIR", root):
                response = app_module.app.test_client().get("/api/files")
        self.assertEqual(response.status_code, 200)
        names = {item["name"] for item in response.get_json()}
        self.assertEqual(names, {"movie.mp4", "clip.mkv", "track.m4a"})

    def test_file_list_tags_youtube_outputs_for_videohub_tab(self):
        with tempfile.TemporaryDirectory(dir=app_module.DOWNLOAD_DIR) as directory:
            root = Path(directory)
            logs = root / ".logs"
            logs.mkdir()
            (root / "streamhub.mkv").write_bytes(b"x")
            (root / "videohub.mkv").write_bytes(b"x")
            command = shlex.join(
                [
                    "yt-dlp",
                    "--output",
                    str(root / "videohub.%(ext)s"),
                    "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                ]
            )
            info = {
                "id": "abc123abc123",
                "kind": "youtube",
                "status": "done",
                "command": command,
            }
            (logs / "abc123abc123.json").write_text(
                json.dumps(info), encoding="utf-8"
            )
            with mock.patch.object(app_module, "DOWNLOAD_DIR", root), mock.patch.object(
                app_module, "LOG_DIR", logs
            ):
                response = app_module.app.test_client().get("/api/files")
        self.assertEqual(response.status_code, 200)
        kinds = {item["name"]: item["kind"] for item in response.get_json()}
        self.assertEqual(kinds, {"streamhub.mkv": "ndl", "videohub.mkv": "youtube"})


class DolbyVisionAvoidanceTests(unittest.TestCase):
    MPD_WITH_ALTERNATIVE = """
    <MPD>
      <Period id="main">
        <AdaptationSet mimeType="video/mp4">
          <Representation codecs="dvh1.05.02.06,ec-3" />
          <Representation codecs="avc1.640028,mp4a.40.2" />
        </AdaptationSet>
      </Period>
    </MPD>
    """
    MPD_DV_ONLY = """
    <MPD>
      <Period id="main">
        <AdaptationSet mimeType="video/mp4">
          <Representation codecs="dvh1.05.02.06,ec-3" />
        </AdaptationSet>
      </Period>
    </MPD>
    """
    HLS_WITH_ALTERNATIVE = """
    #EXTM3U
    #EXT-X-STREAM-INF:BANDWIDTH=4307499,CODECS="dvh1.05.06,ec-3",RESOLUTION=1920x1080
    video_dv.m3u8
    #EXT-X-STREAM-INF:BANDWIDTH=8573426,CODECS="hvc1.2.4.L150,ec-3",RESOLUTION=1920x1080
    video_hdr.m3u8
    #EXT-X-STREAM-INF:BANDWIDTH=8444487,CODECS="avc1.640028,mp4a.40.2",RESOLUTION=1920x1080
    video_sdr.m3u8
    """

    def test_manifest_video_codecs_detects_dv_and_normal_video(self):
        codecs = app_module.manifest_video_codecs(self.MPD_WITH_ALTERNATIVE)
        self.assertEqual(codecs["dvh1"], {"dvh1"})
        self.assertEqual(codecs["other"], {"avc1"})

    def test_manifest_video_codecs_detects_hls_dv_codec(self):
        codecs = app_module.manifest_video_codecs(
            '#EXT-X-STREAM-INF:CODECS="dvh1.05.02,mp4a.40.2"'
        )
        self.assertEqual(codecs["dvh1"], {"dvh1"})
        self.assertEqual(codecs["other"], set())

    def test_drop_dv_video_when_normal_alternative_exists(self):
        args = ["https://example.com/index.mpd"]
        with (
            mock.patch.object(
                app_module, "fetch_manifest_text", return_value=self.MPD_WITH_ALTERNATIVE
            ),
            mock.patch.object(
                app_module,
                "load_settings",
                return_value=dict(app_module.DEFAULT_SETTINGS),
            ),
        ):
            result = app_module.drop_dv_video_if_alternative(args)
        self.assertEqual(
            result,
            args + ["-dv", "codecs=^(dvh1|dvhe|dva1|dvav)"],
        )

    def test_drop_dv_video_keeps_dv_only_manifest(self):
        args = ["https://example.com/index.mpd"]
        with (
            mock.patch.object(
                app_module, "fetch_manifest_text", return_value=self.MPD_DV_ONLY
            ),
            mock.patch.object(
                app_module,
                "load_settings",
                return_value=dict(app_module.DEFAULT_SETTINGS),
            ),
        ):
            result = app_module.drop_dv_video_if_alternative(args)
        self.assertEqual(result, args)

    def test_drop_dv_video_detects_hls_alternative(self):
        args = ["https://example.com/index.m3u8"]
        with (
            mock.patch.object(
                app_module, "fetch_manifest_text", return_value=self.HLS_WITH_ALTERNATIVE
            ),
            mock.patch.object(
                app_module,
                "load_settings",
                return_value=dict(app_module.DEFAULT_SETTINGS),
            ),
        ):
            result = app_module.drop_dv_video_if_alternative(args)
        self.assertEqual(
            result,
            args + ["-dv", "codecs=^(dvh1|dvhe|dva1|dvav)"],
        )

    def test_drop_dv_video_can_be_disabled(self):
        args = ["https://example.com/index.mpd"]
        settings = dict(app_module.DEFAULT_SETTINGS)
        settings["avoid_dv_video"] = False
        with (
            mock.patch.object(
                app_module, "fetch_manifest_text", return_value=self.MPD_WITH_ALTERNATIVE
            ),
            mock.patch.object(app_module, "load_settings", return_value=settings),
        ):
            result = app_module.drop_dv_video_if_alternative(args)
        self.assertEqual(result, args)

    def test_drop_dv_video_respects_existing_video_filters(self):
        for args in (
            ["https://example.com/index.mpd", "-dv", "role=main"],
            ["https://example.com/index.mpd", "-sv", "id=^(1|2)$:for=all"],
        ):
            with self.subTest(args=args):
                with (
                    mock.patch.object(
                        app_module,
                        "fetch_manifest_text",
                        return_value=self.MPD_WITH_ALTERNATIVE,
                    ),
                    mock.patch.object(
                        app_module,
                        "load_settings",
                        return_value=dict(app_module.DEFAULT_SETTINGS),
                    ),
                ):
                    result = app_module.drop_dv_video_if_alternative(args)
                self.assertEqual(result, args)

    def test_parse_command_adds_dv_drop_filter(self):
        command = (
            'N_m3u8DL-RE.exe "https://example.com/index.mpd" '
            '"-sv" "res=^720x:for=best"'
        )
        with (
            mock.patch.object(
                app_module, "fetch_manifest_text", return_value=self.MPD_WITH_ALTERNATIVE
            ),
            mock.patch.object(
                app_module,
                "load_settings",
                return_value=dict(app_module.DEFAULT_SETTINGS),
            ),
        ):
            argv = app_module.parse_command(command)
        self.assertIn("-dv", argv)
        self.assertIn("codecs=^(dvh1|dvhe|dva1|dvav)", argv)

    def test_find_manifest_input_reads_nested_manifest_url(self):
        wrapper = (
            "https://api.svt.se/ditto/api/v3/manifest?"
            "manifestUrl=https%3A%2F%2Fsvt-vod-4r.akamaized.net%2Fd0%2Fworld%2F"
            "20261117%2Fbcf8fd2c-7d22-4362-b735-3dc64999bea8%2Fdash-full.mpd"
            "&platform=Windows%3B10%2CChrome%3B159"
        )
        inner = (
            "https://svt-vod-4r.akamaized.net/d0/world/20261117/"
            "bcf8fd2c-7d22-4362-b735-3dc64999bea8/dash-full.mpd"
        )
        tokens = [wrapper]
        self.assertTrue(app_module.is_dash_input(tokens))
        self.assertEqual(app_module.find_manifest_input(tokens), wrapper)
        self.assertIn(inner, list(app_module.manifest_urls(tokens)))

    def test_drop_dv_video_uses_nested_manifest_url(self):
        wrapper = (
            "https://api.svt.se/ditto/api/v3/manifest?"
            "manifestUrl=https%3A%2F%2Fsvt-vod-4r.akamaized.net%2Fd0%2Fworld%2F"
            "20261117%2Fbcf8fd2c-7d22-4362-b735-3dc64999bea8%2Fdash-full.mpd"
        )
        inner = (
            "https://svt-vod-4r.akamaized.net/d0/world/20261117/"
            "bcf8fd2c-7d22-4362-b735-3dc64999bea8/dash-full.mpd"
        )
        seen = []

        def fake_fetch(url, headers):
            seen.append(url)
            return self.MPD_WITH_ALTERNATIVE

        with (
            mock.patch.object(app_module, "fetch_manifest_text", side_effect=fake_fetch),
            mock.patch.object(
                app_module,
                "load_settings",
                return_value=dict(app_module.DEFAULT_SETTINGS),
            ),
        ):
            result = app_module.drop_dv_video_if_alternative([wrapper])
        self.assertEqual(seen, [inner])
        self.assertEqual(result[-2:], ["-dv", "codecs=^(dvh1|dvhe|dva1|dvav)"])

    def test_prefer_non_dv_selectors_swaps_selected_dv_track(self):
        streams = [
            app_module.parse_stream_line(line)
            for line in (
                "Vid Original | 1280x720 | 4528 Kbps | 1 | dvh1.05.02 | 358 Segments | Main | ~22m52s",
                "Vid Original | 1280x720 | 3579 Kbps | 11 | avc1.4d401f | 358 Segments | Main | ~22m52s",
                "Vid Original | 1280x720 | 2989 Kbps | 6 | hvc1.2.4.L123.90 | 358 Segments | Main | ~22m52s",
            )
        ]
        result = app_module.prefer_non_dv_selectors(
            {"video": "id=^(1)$:for=all"}, streams
        )
        self.assertEqual(result["video"], "id=^(11)$:for=all")

    def test_prefer_non_dv_selectors_swaps_probe_selection_without_id(self):
        streams = [
            app_module.parse_stream_line(line)
            for line in (
                "Vid Original | 1280x720 | 4528 Kbps | 1 | dvh1.05.02 | 358 Segments | Main | ~22m52s",
                "Vid Original | 1280x720 | 3579 Kbps | 11 | avc1.4d401f | 358 Segments | Main | ~22m52s",
            )
        ]
        result = app_module.prefer_non_dv_selectors(
            {"video": "res=^1280x:for=best"}, streams, streams[:1]
        )
        self.assertEqual(result["video"], "id=^(11)$:for=all")

    def test_prefer_non_dv_selectors_respects_explicit_dv_codec(self):
        streams = [
            app_module.parse_stream_line(
                "Vid Original | 1280x720 | 4528 Kbps | 1 | dvh1.05.02 | 358 Segments | Main | ~22m52s"
            )
        ]
        selectors = {"video": "codecs=dvh1:for=best"}
        self.assertEqual(app_module.prefer_non_dv_selectors(selectors, streams), selectors)

    def test_update_streams_swaps_explicit_dv_track(self):
        command = 'N_m3u8DL-RE.exe "https://example.com/index.mpd"'
        argv = app_module.parse_command(command)
        job = app_module.Job(command, argv)
        self.addCleanup(job.close_log)
        job.status = "needs_selection"
        job.streams.video = [
            app_module.parse_stream_line(line)
            for line in (
                "Vid Original | 1280x720 | 4528 Kbps | 1 | dvh1.05.02 | 358 Segments | Main | ~22m52s",
                "Vid Original | 1280x720 | 3579 Kbps | 11 | avc1.4d401f | 358 Segments | Main | ~22m52s",
            )
        ]
        with (
            mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
            mock.patch.object(
                app_module,
                "load_settings",
                return_value=dict(app_module.DEFAULT_SETTINGS),
            ),
        ):
            job.update_streams({"video": "id=^(1)$:for=all"})
        self.assertIn("id=^(11)$:for=all", job.argv)
        self.assertNotIn("id=^(1)$:for=all", job.argv)

    def test_update_streams_swaps_dv_from_available_probe_log(self):
        command = 'N_m3u8DL-RE.exe "https://example.com/index.mpd"'
        argv = app_module.parse_command(command)
        job = app_module.Job(command, argv)
        self.addCleanup(job.close_log)
        job.status = "needs_selection"
        job.streams.feed(
            "22:50:30.001 INFO : Vid Original | 1280x720 | 4528 Kbps | 1 | dvh1.05.02 | 358 Segments | Main | ~22m52s\n"
            "22:50:30.002 INFO : Vid Original | 1280x720 | 3579 Kbps | 11 | avc1.4d401f | 358 Segments | Main | ~22m52s\n"
            "22:50:31.885 INFO : Selected streams:\n"
            "22:50:31.886 INFO : Vid Original | 1280x720 | 4528 Kbps | 1 | dvh1.05.02 | 358 Segments | Main | ~22m52s\n"
            "22:50:31.887 WARN : Writing meta json\n"
        )
        with (
            mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
            mock.patch.object(
                app_module,
                "load_settings",
                return_value=dict(app_module.DEFAULT_SETTINGS),
            ),
        ):
            job.update_streams({"video": "res=^1280x:for=best"})
        self.assertIn("id=^(11)$:for=all", job.argv)
        self.assertIn(
            "DV-video vervangen",
            Path(app_module.log_file_path(job.id)).read_text(encoding="utf-8"),
        )


class ManifestFetchTests(unittest.TestCase):
    class Response:
        def __init__(self, body, headers=None):
            self.body = body
            self.headers = headers or {}

        def read(self, size):
            self.last_read_size = size
            return self.body[:size]

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    def setUp(self):
        app_module._manifest_cache.clear()

    def tearDown(self):
        app_module._manifest_cache.clear()

    def test_forces_identity_accept_encoding(self):
        with mock.patch.object(
            app_module.urllib.request,
            "urlopen",
            return_value=self.Response(b"<MPD/>"),
        ) as urlopen:
            text = app_module.fetch_manifest_text(
                "https://example.com/identity.mpd",
                {"Accept-Encoding": "gzip, deflate, br, zstd", "Cookie": "a=b"},
            )
        self.assertEqual(text, "<MPD/>")
        request = urlopen.call_args.args[0]
        headers = {key.lower(): value for key, value in request.header_items()}
        self.assertEqual(headers["accept-encoding"], "identity")
        self.assertEqual(headers["cookie"], "a=b")

    def test_reads_manifest_up_to_large_limit(self):
        response = self.Response(b"<MPD/>")
        with mock.patch.object(
            app_module.urllib.request, "urlopen", return_value=response
        ):
            text = app_module.fetch_manifest_text(
                "https://example.com/large.mpd", {}
            )
        self.assertEqual(text, "<MPD/>")
        self.assertEqual(response.last_read_size, app_module.MANIFEST_MAX_BYTES)

    def test_decodes_gzip_response(self):
        manifest = "<MPD><Period/></MPD>"
        with mock.patch.object(
            app_module.urllib.request,
            "urlopen",
            return_value=self.Response(
                gzip.compress(manifest.encode()), {"Content-Encoding": "gzip"}
            ),
        ):
            text = app_module.fetch_manifest_text(
                "https://example.com/gzip.mpd", {}
            )
        self.assertEqual(text, manifest)

    def test_decodes_deflate_response(self):
        manifest = "<MPD><Period/></MPD>"
        with mock.patch.object(
            app_module.urllib.request,
            "urlopen",
            return_value=self.Response(
                zlib.compress(manifest.encode()), {"Content-Encoding": "deflate"}
            ),
        ):
            text = app_module.fetch_manifest_text(
                "https://example.com/deflate.mpd", {}
            )
        self.assertEqual(text, manifest)

    def test_fresh_bypasses_cached_manifest(self):
        url = "https://example.com/rotating.mpd"
        with mock.patch.object(
            app_module.urllib.request,
            "urlopen",
            side_effect=[
                self.Response(b"<MPD id='old'/>"),
                self.Response(b"<MPD id='new'/>"),
            ],
        ) as urlopen:
            first = app_module.fetch_manifest_text(url, {})
            second = app_module.fetch_manifest_text(url, {})
            fresh = app_module.fetch_manifest_text(url, {}, fresh=True)
        self.assertEqual(first, "<MPD id='old'/>")
        self.assertEqual(second, first)
        self.assertEqual(fresh, "<MPD id='new'/>")
        self.assertEqual(urlopen.call_count, 2)


class ManifestUrlNormalizationTests(unittest.TestCase):
    LOCKED = (
        "https://vod-ftc-eu-west-1.media.dssott.com/dvt3=abc~kid=k02~hmac=def"
        "/ps01/disney/id/una-ctr-all-id.m3u8?r=720&v=1&hash=78ff5ab1"
    )

    def test_strips_disney_resolution_lock_query(self):
        url = self.LOCKED.replace("?r=", "?a=3&r=")
        cleaned = app_module._clean_manifest_url(url)
        self.assertNotIn("r=720", cleaned)
        self.assertNotIn("v=1", cleaned)
        self.assertNotIn("hash=78ff5ab1", cleaned)
        self.assertNotIn("a=3", cleaned)
        self.assertIn("una-ctr-all-id.m3u8", cleaned)

    def test_keeps_unrelated_query_params(self):
        url = self.LOCKED + "&foo=bar"
        cleaned = app_module._clean_manifest_url(url)
        self.assertNotIn("r=720", cleaned)
        self.assertIn("foo=bar", cleaned)

    def test_keeps_unrelated_query_params_without_lock(self):
        url = self.LOCKED.replace("?r=720&v=1&hash=78ff5ab1", "?token=abc")
        self.assertEqual(app_module._clean_manifest_url(url), url)

    def test_ignores_non_disney_hosts(self):
        url = "https://cdn.example.com/movie.m3u8?r=720&v=1&hash=abc"
        self.assertEqual(app_module._clean_manifest_url(url), url)

    def test_normalizes_url_in_command_and_leaves_headers(self):
        command = (
            'N_m3u8DL-RE "'
            + self.LOCKED
            + '" --save-name "Home" -H "Referer: https://www.disneyplus.com/" '
            "-M format=mkv"
        )
        cleaned = app_module.normalize_manifest_urls_in_command(command)
        self.assertNotIn("r=720", cleaned)
        self.assertNotIn("v=1", cleaned)
        self.assertNotIn("hash=78ff5ab1", cleaned)
        self.assertIn('una-ctr-all-id.m3u8"', cleaned)
        self.assertIn("Referer: https://www.disneyplus.com/", cleaned)


class NetflixResolverTests(unittest.TestCase):
    KID = "2d4a8b6c9f0e4d7b8a1c3e5f60718293"
    KEY = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
    TITLE = "81234567"

    def test_dockerfile_copies_netflix_module(self):
        from pathlib import Path

        dockerfile = Path(__file__).with_name("Dockerfile").read_text(encoding="utf-8")
        self.assertIn("COPY netflix_drm.py ./", dockerfile)
        self.assertIn("COPY netflix_esn.py ./", dockerfile)
        self.assertIn("COPY netflix_otp.py ./", dockerfile)

    def test_bundle_does_not_register_netflix_eme_scripts(self):
        from pathlib import Path

        root = Path(__file__).parent / "extension" / "src"
        bundle = (root / "library" / "background" / "bundle.min.js").read_text(
            encoding="utf-8"
        )
        capture = (root / "library" / "background" / "license-capture.js").read_text(
            encoding="utf-8"
        )
        auth = (root / "ui" / "license-auth.js").read_text(encoding="utf-8")
        self.assertNotIn('id:"WVP2_NETFLIX_MAIN"', bundle)
        self.assertNotIn('id:"WVP2_NETFLIX_ISOLATED"', bundle)
        self.assertIn("*://*.netflix.com/*playapi*", capture)
        self.assertIn("chrome.tabs.onUpdated", capture)
        self.assertIn("wp2NetflixEntry", capture)
        self.assertIn("isNetflixPageUrl", auth)

    def test_detect_title_id_and_pssh_builders(self):
        import netflix_drm

        from pyplayready.system.pssh import PSSH as PlayReadyPSSH
        from pywidevine.pssh import PSSH as WidevinePSSH

        self.assertEqual(
            netflix_drm.detect_title_id("https://www.netflix.com/watch/81234567?jbv=81234567"),
            self.TITLE,
        )
        self.assertEqual(
            netflix_drm.detect_title_id(
                "https://www.netflix.com/watch/81989718?trackId=1&tctx=Video%3A81983578%2C"
            ),
            "81983578",
        )
        self.assertTrue(
            netflix_drm.is_netflix_license_url(
                "https://www.netflix.com/msl/playapi/cadmium/licensedmanifest/1"
            )
        )
        widevine = WidevinePSSH(netflix_drm._make_wv_pssh(self.KID))
        playready = PlayReadyPSSH(netflix_drm._make_pr_pssh(self.KID))
        self.assertEqual(widevine.init_data, bytes.fromhex("1210") + uuid.UUID(hex=self.KID).bytes)
        self.assertEqual(len(playready.wrm_headers), 1)

    def test_phone_esn_generation_uses_device_certificate(self):
        import hashlib
        import hmac
        import netflix_esn

        def varint(value):
            out = bytearray()
            while value > 0x7F:
                out.append((value & 0x7F) | 0x80)
                value >>= 7
            out.append(value)
            return bytes(out)

        def field(number, wire, value):
            tag = varint((number << 3) | wire)
            if wire == 0:
                return tag + varint(value)
            return tag + varint(len(value)) + value

        serial = b"\x01\x23\x45\x67"
        certificate = field(2, 2, serial) + field(5, 0, 123)
        token = field(1, 2, certificate)
        company = field(1, 2, b"company_name") + field(2, 2, b"Acme Electronics")
        blob = field(2, 2, token) + field(3, 2, company)
        esn = netflix_esn.generate_esn(blob)
        spoid = hashlib.sha256(serial.hex().upper().encode() + b"com.netflix.samurai").digest()
        suffix = hmac.new(b"20MNetflix2010", spoid, hashlib.sha256).hexdigest().upper()
        self.assertEqual(esn, f"NFANDROID1-PRV-P-ACME-DEVICE-123-{suffix}")

    def test_license_error_extracts_display_and_code(self):
        import netflix_drm

        payload = [{
            "error": {"display": "Nope", "detail": "Bad (E3-123)", "code": "E3"},
            "errorParams": {"code": "X"},
        }]
        self.assertEqual(netflix_drm._license_error(payload), "Nope [E3]")

    def test_service_certificate_prefers_netflix_value(self):
        import netflix_drm

        with mock.patch.dict(
            os.environ,
            {
                "NETFLIX_SERVICE_CERTIFICATE": "a2V5",
                "WIDEVINE_SERVICE_CERTIFICATE": "b3RoZXI=",
            },
        ):
            self.assertEqual(netflix_drm._service_cert(), b"key")
        with mock.patch.dict(
            os.environ,
            {
                "NETFLIX_SERVICE_CERTIFICATE": "",
                "WIDEVINE_SERVICE_CERTIFICATE": "",
            },
        ):
            self.assertEqual(
                netflix_drm._service_cert({"certificate": "a2V5"}), b"key"
            )

    def test_otp_cache_roundtrip_and_expiry(self):
        import pathlib
        import time
        import netflix_drm

        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "netflix_otp_cache.json"
            future = int((time.time() + 3600) * 1000)
            cookies = {
                "NetflixId": "a",
                "SecureNetflixId": f"v%3D3%26dt%3D{future}",
                "nfvdid": "device",
            }
            netflix_drm._otp_cache_save(path, "esn-1", cookies)
            loaded = netflix_drm._otp_cache_load(path, "esn-1")
            self.assertEqual(loaded.get("NetflixId"), "a")
            self.assertEqual(loaded.get("nfvdid"), "device")
            self.assertEqual(netflix_drm._otp_cache_load(path, "esn-2"), {})
            expired = int((time.time() - 3600) * 1000)
            netflix_drm._otp_cache_save(
                path,
                "esn-1",
                {
                    "NetflixId": "a",
                    "SecureNetflixId": f"v%3D3%26dt%3D{expired}",
                },
            )
            self.assertEqual(
                netflix_drm._otp_cache_load(path, "esn-1").get("NetflixId"), "a"
            )

    def test_decode_license_response_finds_nested_blob(self):
        import netflix_drm

        payload = {"result": [{"nested": {"licenseResponseBase64": "a2V5"}}]}
        self.assertEqual(netflix_drm._decode_license_response(payload), b"key")
        nested = {"result": ['{"licenseResponseBase64":"a2V5"}']}
        self.assertEqual(netflix_drm._decode_license_response(nested), b"key")

    def test_phone_find_key_falls_back_to_matching_kid(self):
        import netflix_drm

        class Key:
            kid = uuid.UUID(hex="00112233445566778899aabbccddeeff")
            type = "OPERATOR_SESSION"
            permissions = []
            key = b"k" * 16

        found = netflix_drm._phone_find_key(
            [Key()], Key.kid.bytes, ["AllowEncrypt", "AllowDecrypt"]
        )
        self.assertEqual(found, b"k" * 16)

    def test_select_esn_prefers_captured_header(self):
        import netflix_drm

        with mock.patch.dict(os.environ, {"NETFLIX_ESN": ""}):
            self.assertEqual(
                netflix_drm._select_esn(
                    "widevine",
                    {},
                    {"x-netflix-client-ftl-esn": "NFCDIE-03-CAPTURED"},
                ),
                "NFCDIE-03-CAPTURED",
            )

    def test_select_esn_filters_android_esn_for_browser_msl(self):
        import netflix_drm

        with tempfile.TemporaryDirectory() as tmp:
            wvd = Path(tmp) / "chrome.wvd"
            wvd.write_bytes(b"")
            (Path(tmp) / "wvd-esp.txt").write_text(
                "chrome.wvd -> NFANDROID1-PRV-P-SAMSUSM-F711N-12063-ABCDEF\n",
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {"NETFLIX_ESN": ""}):
                esn = netflix_drm._select_esn("widevine", {}, {}, device_path=str(wvd))
        self.assertTrue(esn.startswith("NFCDIE-03-"), esn)

    def test_merge_cookie_text_preserves_extra_cookies(self):
        self.assertEqual(
            app_module._merge_cookie_text(
                "NetflixId=old; nfvdid=abc; gsid=def",
                "NetflixId=new; SecureNetflixId=secure",
            ),
            "NetflixId=new; nfvdid=abc; gsid=def; SecureNetflixId=secure",
        )

    def test_phone_user_auth_prefers_credentials(self):
        import netflix_drm

        cookies = {"NetflixId": "a", "SecureNetflixId": "b"}
        with mock.patch.dict(
            os.environ, {"NETFLIX_EMAIL": "user@example.com", "NETFLIX_PASSWORD": "pw"}
        ):
            auth = netflix_drm._phone_user_auth(cookies, {})
        self.assertEqual(auth, {"email": "user@example.com", "password": "pw"})
        with mock.patch.dict(
            os.environ, {"NETFLIX_EMAIL": "", "NETFLIX_PASSWORD": ""}
        ):
            auth = netflix_drm._phone_user_auth(cookies, {})
        self.assertEqual(auth, cookies)

    def test_msl_client_can_use_email_password_auth(self):
        import base64
        import json
        import netflix_drm

        token = base64.b64encode(b'{"sequencenumber":1}').decode()
        client = netflix_drm.MSLClient(
            None,
            "https://example.invalid",
            "NFANDROID1-PRV-P-TEST",
            None,
            {"tokendata": token},
            b"k" * 16,
            b"s" * 32,
            user_auth={"email": "user@example.com", "password": "pw"},
        )
        header = json.loads(client._header(False))
        self.assertEqual(header["userauthdata"]["scheme"], "EMAIL_PASSWORD")
        self.assertEqual(
            header["userauthdata"]["authdata"],
            {"email": "user@example.com", "password": "pw"},
        )

    def test_resolve_netflix_defaults_to_browser_without_credentials(self):
        import netflix_drm

        class Auth:
            headers = {"cookie": "NetflixId=a; SecureNetflixId=b"}

        with mock.patch.object(
            netflix_drm, "_load_config", return_value={}
        ), mock.patch.dict(
            os.environ,
            {
                "NETFLIX_FLOW": "auto",
                "NETFLIX_EMAIL": "",
                "NETFLIX_PASSWORD": "",
                "NETFLIX_BROWSER": "chrome",
            },
        ), mock.patch.object(
            netflix_drm, "_resolve_phone_keys"
        ) as phone, mock.patch.object(
            netflix_drm, "_handshake", side_effect=RuntimeError("stop")
        ):
            with self.assertRaises(RuntimeError) as raised:
                netflix_drm.resolve_netflix_keys(
                    "https://www.netflix.com/watch/81234567",
                    Auth(),
                    "device.wvd",
                    None,
                )
        phone.assert_not_called()
        self.assertIn("Netflix MSL handshake failed", str(raised.exception))
        self.assertTrue(netflix_drm._random_esn("widevine").startswith("NFCDIE-03-"))

    def test_phone_esn_prefers_captured_browser_identity(self):
        import netflix_drm

        self.assertEqual(
            netflix_drm._phone_esn(
                None, {"x-netflix-client-ftl-esn": "NFCDCH-02-ABC123"}
            ),
            "NFCDCH-02-ABC123",
        )
        self.assertEqual(netflix_drm._esn_prefix("NFCDCH-02-ABC123"), "NFCDCH-02-")
        self.assertEqual(
            netflix_drm._esn_prefix("NFANDROID1-PRV-P-ACME-DEVICE-123-SUFFIX"),
            "NFANDROID1-PRV-P-",
        )

    def test_phone_find_key_uses_permissions_when_kid_differs(self):
        import netflix_drm

        class Key:
            def __init__(self, kid, permissions, value):
                self.kid = uuid.UUID(hex=kid)
                self.type = "OPERATOR_SESSION"
                self.permissions = permissions
                self.key = value

        encrypt = Key(
            "00000000111122223333444455556666",
            ["allow_encrypt", "allow_decrypt"],
            b"e" * 16,
        )
        sign = Key(
            "00000000aaaabbbbccccddddeeeeffff",
            ["allow_sign", "allow_signature_verify"],
            b"s" * 16,
        )
        unknown = bytes.fromhex("ffeeddccbbaa99887766554433221100")
        self.assertEqual(
            netflix_drm._phone_find_key(
                [sign, encrypt], unknown, ["AllowEncrypt", "AllowDecrypt"]
            ),
            b"e" * 16,
        )
        self.assertEqual(
            netflix_drm._phone_find_key(
                [encrypt, sign], unknown, ["AllowSign", "AllowSignatureVerify"]
            ),
            b"s" * 16,
        )

    def test_parse_cookies_reads_dict_headers(self):
        import netflix_drm

        cookies = netflix_drm._parse_cookies(
            {"headers": {"cookie": "NetflixId=a; SecureNetflixId=b"}}
        )
        self.assertEqual(cookies.get("NetflixId"), "a")
        self.assertEqual(cookies.get("SecureNetflixId"), "b")

    def test_phone_headers_and_manifest_payload(self):
        import netflix_drm

        esn = "NFANDROID1-PRV-P-TEST"
        headers = netflix_drm._phone_headers("licensedManifest", esn, self.TITLE)
        self.assertEqual(headers["x-netflix.esn"], esn)
        self.assertEqual(headers["x-netflix.client.ftl.esn"], esn)
        self.assertEqual(headers["x-netflix.playback.main-content-viewable-id"], self.TITLE)
        self.assertEqual(headers["Content-Encoding"], "msl_v1")
        with mock.patch.dict(os.environ, {"NETFLIX_PHONE_MODE": "android"}, clear=False):
            payload = netflix_drm._phone_manifest_payload(self.TITLE, esn, {})
        self.assertEqual(payload["url"], "/licensedManifest")
        self.assertEqual(payload["params"]["manifestVersion"], "v4")
        self.assertEqual(payload["params"]["viewableId"], self.TITLE)
        self.assertEqual(payload["params"]["drmType"], "widevine")
        self.assertIn("hevc-main10-L30-dash-cenc", payload["params"]["profiles"])
        self.assertIn("playready-h264bpl30-dash", payload["params"]["profiles"])

        with mock.patch.dict(os.environ, {"NETFLIX_PHONE_MODE": "cadmium"}, clear=False):
            cadmium = netflix_drm._phone_manifest_payload(self.TITLE, esn, {})
        self.assertEqual(cadmium["url"], "/manifest")
        self.assertEqual(cadmium["params"]["manifestVersion"], "v2")
        self.assertEqual(cadmium["params"]["viewableId"], self.TITLE)
        self.assertTrue(cadmium["params"]["showAllSubDubTracks"])
        self.assertIn("ddplus-5.1hq-dash", cadmium["params"]["profiles"])

    def test_browser_manifest_defaults_to_unshackle_profile(self):
        import netflix_drm

        with mock.patch.dict(
            os.environ,
            {"NETFLIX_BROWSER_MODE": "", "NETFLIX_MANIFEST_MODE": ""},
            clear=False,
        ):
            self.assertEqual(netflix_drm._browser_manifest_mode(), "unshackle")
        with mock.patch.dict(os.environ, {"NETFLIX_BROWSER_MODE": "legacy"}, clear=False):
            self.assertEqual(netflix_drm._browser_manifest_mode(), "legacy")

        data = netflix_drm._unshackle_manifest_application_data(
            self.TITLE, "NFCDIE-03-ABC", "widevine", {}, "challenge-value"
        )
        self.assertEqual(data["url"], "manifest")
        self.assertEqual(data["esn"], "NFCDIE-03-ABC")
        self.assertEqual(data["params"]["manifestVersion"], "v2")
        self.assertEqual(data["params"]["challenge"], "challenge-value")
        self.assertEqual(data["params"]["challanges"]["default"], "challenge-value")
        self.assertEqual(data["params"]["profilesGroups"][0]["name"], "default")
        self.assertFalse(data["params"]["titleSpecificData"][self.TITLE]["unletterboxed"])
        self.assertEqual(
            netflix_drm._unshackle_manifest_query(),
            {"reqAttempt": 1, "reqPriority": 10, "reqName": "manifest"},
        )

    def test_browser_manifest_endpoint_matches_unshackle(self):
        import netflix_drm

        config = netflix_drm._merge_defaults({})
        self.assertEqual(
            config["endpoints"]["manifest"],
            "https://www.netflix.com/msl/playapi/cadmium/licensedmanifest/1",
        )

    def test_fetch_manifest_uses_unshackle_query_by_default(self):
        import netflix_drm

        class FakeClient:
            def __init__(self):
                self.calls = []

            def send(self, endpoint, params, application_data):
                self.calls.append((endpoint, params, application_data))
                return {}, {"ok": True}

        client = FakeClient()
        with mock.patch.dict(
            os.environ,
            {"NETFLIX_BROWSER_MODE": "", "NETFLIX_MANIFEST_MODE": ""},
            clear=False,
        ):
            result = netflix_drm._fetch_manifest(
                client, self.TITLE, "NFCDIE-03-ABC", "widevine", {}, ""
            )
        self.assertEqual(result, {"ok": True})
        endpoint, params, application_data = client.calls[0]
        self.assertEqual(
            endpoint,
            "https://www.netflix.com/msl/playapi/cadmium/licensedmanifest/1",
        )
        self.assertEqual(params, {"reqAttempt": 1, "reqPriority": 10, "reqName": "manifest"})
        self.assertEqual(application_data["url"], "manifest")

    def test_phone_track_kid_comes_from_widevine_pssh(self):
        import netflix_drm

        manifest = {
            "videoTracks": [{
                "streams": [{
                    "urls": [{"url": "https://cdn.example.com/video.mpd"}],
                    "drmHeaderId": "00000000000000000000000000000000",
                    "drmHeader": {"bytes": netflix_drm._make_wv_pssh(self.KID)},
                }],
            }],
        }
        tracks = netflix_drm._extract_tracks(manifest, "widevine", require_kid=False)
        self.assertEqual(tracks[0]["kid"], self.KID)

    def test_phone_tracks_allow_missing_drm_header_id(self):
        import base64
        import netflix_drm

        pssh = base64.b64encode(b"\x08\x01").decode()
        manifest = {
            "videoTracks": [{
                "streams": [{
                    "urls": [{"url": "https://cdn.example.com/video.mpd"}],
                    "drmHeader": {"bytes": pssh},
                    "resH": 1080,
                    "bitrate": 5000000,
                }],
            }],
        }
        tracks = netflix_drm._extract_tracks(manifest, "widevine", require_kid=False)
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0]["kid"], "")
        self.assertEqual(tracks[0]["pssh"], pssh)
        self.assertEqual(tracks[0]["resH"], 1080)
        self.assertEqual(netflix_drm._extract_tracks(manifest, "widevine"), [])

    def test_msl_client_adds_netflix_auth_only_to_normal_requests(self):
        import base64
        import json
        import netflix_drm

        token = base64.b64encode(b'{"sequencenumber":1}').decode()
        client = netflix_drm.MSLClient(
            None,
            "https://example.invalid",
            "NFANDROID1-PRV-P-TEST",
            None,
            {"tokendata": token},
            b"k" * 16,
            b"s" * 32,
            user_auth={"NetflixId": "a", "SecureNetflixId": "b"},
        )
        normal = json.loads(client._header(False))
        handshake = json.loads(client._header(True))
        self.assertEqual(normal["userauthdata"]["scheme"], "NETFLIXID")
        self.assertEqual(normal["userauthdata"]["authdata"]["netflixid"], "a")
        self.assertEqual(normal["userauthdata"]["authdata"]["securenetflixid"], "b")
        self.assertNotIn("userauthdata", handshake)

    def test_resolve_netflix_uses_phone_flow_by_default(self):
        import netflix_drm

        class Auth:
            headers = {"cookie": "NetflixId=a; SecureNetflixId=b"}

        with mock.patch.object(
            netflix_drm, "_load_config", return_value={}
        ), mock.patch.dict(os.environ, {"NETFLIX_FLOW": "phone"}), mock.patch.object(
            netflix_drm, "_resolve_phone_keys", return_value={"ok": True}
        ) as phone:
            result = netflix_drm.resolve_netflix_keys(
                "https://www.netflix.com/watch/81234567",
                Auth(),
                "device.wvd",
                None,
            )
        self.assertEqual(result, {"ok": True})
        phone.assert_called_once()
        self.assertEqual(phone.call_args.args[0], self.TITLE)
        self.assertEqual(phone.call_args.args[1], "device.wvd")

    def test_netflix_requested_detects_page_and_license_auth(self):
        self.assertTrue(
            app_module.netflix_requested(
                'N_m3u8DL-RE "https://www.netflix.com/title/81234567"'
            )
        )
        self.assertTrue(
            app_module.netflix_requested(
                "N_m3u8DL-RE placeholder",
                {
                    "url": "https://www.netflix.com/msl/playapi/cadmium/licensedmanifest/1",
                    "headers": {"cookie": "NetflixId=a; SecureNetflixId=b"},
                },
            )
        )
        self.assertFalse(
            app_module.netflix_requested('N_m3u8DL-RE "https://example.com/a.mpd"')
        )

    def test_normalize_license_auth_keeps_netflix_fields(self):
        result = app_module.normalize_license_auth(
            {
                "url": "https://www.netflix.com/msl/playapi/router",
                "headers": {"cookie": "NetflixId=a"},
                "pageUrl": " https://www.netflix.com/watch/81234567 ",
                "titleId": " 81234567 ",
                "drmSystem": "playready",
            }
        )
        self.assertEqual(result["pageUrl"], "https://www.netflix.com/watch/81234567")
        self.assertEqual(result["titleId"], "81234567")
        self.assertEqual(result["drmSystem"], "playready")

    def test_augment_rewrites_netflix_input_and_adds_keys(self):
        command = (
            'N_m3u8DL-RE "https://www.netflix.com/title/81234567" '
            '-H "Cookie: NetflixId=a; SecureNetflixId=b"'
        )
        license_auth = {
            "url": "https://www.netflix.com/msl/playapi/cadmium/licensedmanifest/1",
            "headers": {"cookie": "NetflixId=a; SecureNetflixId=b"},
            "pageUrl": "https://www.netflix.com/title/81234567",
        }
        resolution = {
            "failures": [],
            "tracks": [{"kid": self.KID}],
            "video_url": "https://cdn.example.com/manifest.mpd",
            "drm": "widevine",
            "title_id": self.TITLE,
            "keys": [{"kid": self.KID, "key": self.KEY}],
        }
        with mock.patch.object(
            app_module, "widevine_device_path", return_value="/settings/device.wvd"
        ), mock.patch.object(
            app_module, "playready_device_path", return_value=None
        ), mock.patch.object(
            app_module, "resolve_netflix_keys", return_value=resolution
        ) as resolve:
            result, added, notes = app_module.augment_command_with_playready_keys(
                command, license_auth
            )
        self.assertEqual(added, [self.KID])
        self.assertIn("https://cdn.example.com/manifest.mpd", result)
        self.assertIn(f'--key "{self.KID}:{self.KEY}"', result)
        self.assertNotIn("netflix.com/title", result)
        self.assertEqual(resolve.call_args.args[2], "/settings/device.wvd")
        self.assertTrue(any("Netflix: title=" in note for note in notes))

    def test_augment_netflix_uses_cookie_from_command_headers(self):
        command = (
            'N_m3u8DL-RE "https://www.netflix.com/title/81234567" '
            '-H "Cookie: NetflixId=a; SecureNetflixId=b"'
        )
        license_auth = {
            "url": "https://www.netflix.com/watch/81234567",
            "headers": {"user-agent": "UA"},
            "pageUrl": "https://www.netflix.com/title/81234567",
        }
        resolution = {
            "failures": [],
            "tracks": [{"kid": self.KID}],
            "video_url": "https://cdn.example.com/manifest.mpd",
            "drm": "widevine",
            "title_id": self.TITLE,
            "keys": [{"kid": self.KID, "key": self.KEY}],
        }
        with mock.patch.object(
            app_module, "widevine_device_path", return_value="/settings/device.wvd"
        ), mock.patch.object(
            app_module, "playready_device_path", return_value=None
        ), mock.patch.object(
            app_module, "resolve_netflix_keys", return_value=resolution
        ) as resolve:
            app_module.augment_command_with_playready_keys(command, license_auth)
        auth = resolve.call_args.args[1]
        cookie = next(
            value for name, value in auth["headers"].items() if name.lower() == "cookie"
        )
        self.assertEqual(cookie, "NetflixId=a; SecureNetflixId=b")

    def test_augment_netflix_reports_missing_device(self):
        with mock.patch.object(
            app_module, "widevine_device_path", return_value=None
        ), mock.patch.object(
            app_module, "playready_device_path", return_value=None
        ):
            result, added, notes = app_module.augment_command_with_playready_keys(
                'N_m3u8DL-RE "https://www.netflix.com/title/81234567"'
            )
        self.assertEqual(added, [])
        self.assertEqual(
            result, 'N_m3u8DL-RE "https://www.netflix.com/title/81234567"'
        )
        self.assertTrue(any("geen device gevonden" in note for note in notes))


class UnshackleJobTests(unittest.TestCase):
    def test_build_unshackle_argv_uses_remote_and_local_proxy(self):
        with mock.patch.object(
            app_module, "UNSHACKLE_BINARY", "/usr/local/bin/unshackle"
        ), mock.patch.object(app_module, "DOWNLOAD_DIR", "/downloads"):
            argv = app_module.build_unshackle_argv("NF", "81446288")
        self.assertEqual(
            argv,
            [
                "/usr/local/bin/unshackle",
                "dl",
                "--skip-subtitle-errors",
                "--output",
                "/downloads",
                "NF",
                "81446288",
            ],
        )

    def test_build_unshackle_argv_adds_no_folder_for_series(self):
        with mock.patch.object(
            app_module, "UNSHACKLE_BINARY", "/usr/local/bin/unshackle"
        ), mock.patch.object(app_module, "DOWNLOAD_DIR", "/downloads"):
            argv = app_module.build_unshackle_argv(
                "NF", "81446288", wanted="S02E05"
            )
        self.assertEqual(
            argv,
            [
                "/usr/local/bin/unshackle",
                "dl",
                "-w",
                "S02E05",
                "--no-folder",
                "--skip-subtitle-errors",
                "--output",
                "/downloads",
                "NF",
                "81446288",
            ],
        )

    def test_build_unshackle_argv_local_proxy_forces_remote(self):
        with mock.patch.object(
            app_module, "UNSHACKLE_BINARY", "/usr/local/bin/unshackle"
        ), mock.patch.object(app_module, "DOWNLOAD_DIR", "/downloads"):
            argv = app_module.build_unshackle_argv(
                "NF", "81446288", remote=False, local_proxy=True
            )
        self.assertNotIn("--remote", argv)
        self.assertNotIn("--local-proxy", argv)

    def test_build_unshackle_argv_vrt_local_without_proxy_flags(self):
        url = "https://www.vrt.be/vrtmax/a-z/altijd-welkom/1/altijd-welkom-s1a1/"
        with mock.patch.object(
            app_module, "UNSHACKLE_BINARY", "/usr/local/bin/unshackle"
        ), mock.patch.object(app_module, "DOWNLOAD_DIR", "/downloads"):
            argv = app_module.build_unshackle_argv(
                "VRT",
                url,
                remote=False,
                local_proxy=False,
                wanted="S01E01",
                audio_langs="orig,nl,en,lol",
                subtitle_langs="nl,en,fr",
                quality="720p",
            )
        self.assertEqual(
            argv,
            [
                "/usr/local/bin/unshackle",
                "dl",
                "-w",
                "S01E01",
                "--no-folder",
                "-al",
                "orig,nl,en,lol",
                "--warn-only",
                "-sl",
                "nl,en,fr",
                "-q",
                "720p",
                "--skip-subtitle-errors",
                "--output",
                "/downloads",
                "VRT",
                url,
            ],
        )

    def test_enqueue_vrt_queue_probe_uses_list_without_proxy(self):
        url = "https://www.vrt.be/vrtmax/a-z/altijd-welkom/1/altijd-welkom-s1a1/"
        with (
            mock.patch.object(app_module, "UNSHACKLE_BINARY", "/usr/local/bin/unshackle"),
            mock.patch.object(app_module, "DOWNLOAD_DIR", "/downloads"),
            mock.patch.object(app_module, "load_settings", return_value={"auto_start": False}),
            mock.patch.object(app_module, "write_archived_info"),
            mock.patch.object(app_module.threading, "Thread"),
        ):
            job = app_module.enqueue_unshackle_job(
                "VRT",
                url,
                remote=False,
                local_proxy=False,
                queue=True,
                wanted="S01E01",
                audio_langs="orig,nl,en,lol",
                subtitle_langs="nl,en,fr",
                quality="720p",
            )
        self.assertEqual(job.argv[job.argv.index("dl") + 1], "--list")
        self.assertNotIn("--remote", job.argv)
        self.assertNotIn("--local-proxy", job.argv)
        self.assertIn("-w", job.argv)
        self.assertIn("--skip-subtitle-errors", job.argv)
        self.assertEqual(job.argv[-1], url)
        self.assertTrue(job.list_mode)
        self.assertEqual(job.status, "queued")

    def test_vrt_cookies_service_is_allowed(self):
        with mock.patch.object(
            app_module, "UNSHACKLE_COOKIES_DIR", Path(tempfile.mkdtemp())
        ) as cookie_dir:
            target, count = app_module.save_extension_cookies(
                "VRT", "# Netscape HTTP Cookie File\n.vrt.be\tTRUE\t/\tTRUE\t0\tsid\tabc\n"
            )
        self.assertEqual(count, 1)
        self.assertEqual(target, cookie_dir / "VRT" / "default.txt")

    def test_build_unshackle_argv_rejects_unsafe_title(self):
        with self.assertRaises(ValueError):
            app_module.build_unshackle_argv("NF", "--help")
        with self.assertRaises(ValueError):
            app_module.build_unshackle_argv("NF", "81446288; rm -rf /")

    def test_unshackle_job_endpoint_queues_local_proxy_task(self):
        with mock.patch.object(app_module, "_jobs", {}), mock.patch.object(
            app_module, "load_settings", return_value={"auto_start": True}
        ):
            response = app_module.app.test_client().post(
                "/api/unshackle/jobs",
                json={
                    "service": "NF",
                    "title": "81446288",
                    "remote": True,
                    "local_proxy": True,
                    "queue": True,
                },
            )
        self.assertEqual(response.status_code, 201)
        info = response.get_json()
        self.assertEqual(info["kind"], "ndl")
        self.assertEqual(info["engine"], "unshackle")
        self.assertNotIn("--local-proxy", info["command"])
        self.assertEqual(info["unshackle"]["service"], "NF")

    def test_unshackle_list_job_starts_probe_and_sets_needs_selection(self):
        class FakeStdout:
            def __iter__(self):
                return iter([
                    "Vid *CENC 1920x1080 | 5644 Kbps | 2 | 25 | avc1.640028 | eng | 358 Segments\n",
                    "Aud *CENC 7 | 640 Kbps | 6 | nl | ec-3 | 358 Segments\n",
                    "Aud *CENC 9 | 640 Kbps | 6 | en | ec-3 | 358 Segments\n",
                    "Sub 8 | nld | Nederlands | 358 Segments\n",
                    "Processed all titles in 0m12s\n",
                ])

        class FakeProc:
            stdout = FakeStdout()

            def wait(self):
                return 0

        import time

        with (
            mock.patch.object(app_module, "_jobs", {}),
            mock.patch.object(app_module.subprocess, "Popen", return_value=FakeProc()),
            mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
            mock.patch.object(app_module, "pump_queue_once"),
            mock.patch.object(app_module, "write_archived_info"),
            mock.patch.object(app_module, "load_settings", return_value={"auto_start": True}),
            mock.patch.object(app_module, "pty", None),
            mock.patch.object(app_module, "DOWNLOAD_DIR", Path(_TEST_DOWNLOAD_DIR)),
        ):
            job = app_module.enqueue_unshackle_job(
                "NF", "80218003", remote=True, local_proxy=True, queue=True
            )

            self.addCleanup(job.close_log)
            self.addCleanup(
                lambda: app_module.log_file_path(job.id).unlink(missing_ok=True)
            )

            # Wacht tot de probe-thread klaar is en terugkeert naar de wachtrij
            for _ in range(200):
                if job.finished is not None or job.status == "failed":
                    break
                time.sleep(0.05)

            self.assertEqual(job.status, "queued")
            self.assertEqual(job.phase, "queued")
            self.assertFalse(job.needs_stream_selection)
            self.assertGreater(len(job.streams.available.get("video", [])), 0)
            self.assertGreater(len(job.streams.available.get("audio", [])), 0)
            self.assertNotIn("--skip-dl", job.command)
            self.assertNotIn("--list", job.command)
            self.assertNotIn("--skip-dl", job.argv)

    def test_extension_submit_without_queue_runs_skip_dl_probe_and_returns_to_queued(self):
        import time

        class FakeStdout:
            def __iter__(self):
                return iter([
                    "Vid *CENC 1920x1080 | 5644 Kbps | 2 | 25 | avc1.640028 | eng | 358 Segments\n",
                    "Aud *CENC 7 | 640 Kbps | 6 | nl | ec-3 | 358 Segments\n",
                    "Aud *CENC 9 | 640 Kbps | 6 | en | ec-3 | 358 Segments\n",
                    "Sub 8 | nld | Nederlands | 358 Segments\n",
                    "Processed all titles in 0m12s\n",
                ])

        class FakeProc:
            stdout = FakeStdout()

            def wait(self):
                return 0

        jobs = {}
        with (
            mock.patch.object(app_module, "_jobs", jobs),
            mock.patch.object(app_module.subprocess, "Popen", return_value=FakeProc()),
            mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
            mock.patch.object(app_module, "pump_queue_once"),
            mock.patch.object(app_module, "load_settings", return_value={"auto_start": False}),
            mock.patch.object(app_module, "pty", None),
            mock.patch.object(app_module, "EXT_TOKEN", "token"),
            mock.patch.object(app_module, "DOWNLOAD_DIR", Path(_TEST_DOWNLOAD_DIR)),
        ):
            response = app_module.app.test_client().post(
                "/api/extension/submit",
                json={
                    "token": "token",
                    "kind": "unshackle",
                    "unshackle": {
                        "service": "NF",
                        "title": "80218003",
                        "wanted": "S01E01",
                        "audio_langs": "nl,en",
                        "subtitle_langs": "nl,en",
                        "quality": "720p",
                        "remote": True,
                        "local_proxy": True,
                    },
                },
            )
            self.assertEqual(response.status_code, 201)
            job = jobs[response.get_json()["id"]]
            self.addCleanup(job.close_log)
            self.addCleanup(
                lambda: app_module.log_file_path(job.id).unlink(missing_ok=True)
            )
            self.addCleanup(
                lambda: app_module.metadata_file_path(job.id).unlink(missing_ok=True)
            )
            self.assertEqual(job.argv[job.argv.index("dl") + 1], "--skip-dl")
            self.assertEqual(job.argv[job.argv.index("-al") + 1], "nl,en")
            self.assertEqual(job.argv[job.argv.index("-sl") + 1], "nl,en")
            self.assertEqual(job.argv[job.argv.index("-q") + 1], "720p")
            for _ in range(200):
                if job.finished is not None or job.status == "failed":
                    break
                time.sleep(0.05)
            self.assertEqual(job.status, "queued")
            self.assertEqual(job.phase, "queued")
            self.assertFalse(job.needs_stream_selection)
            self.assertNotIn("--skip-dl", job.command)
            self.assertNotIn("--skip-dl", job.argv)
            self.assertGreater(len(job.streams.available.get("video", [])), 0)
            self.assertGreater(len(job.streams.available.get("audio", [])), 0)
            self.assertEqual(
                app_module.app.test_client().get(f"/api/jobs/{job.id}").get_json()["phase"],
                "queued",
            )

    def test_cancel_and_delete_live_job_with_archived_metadata(self):
        argv = ["/usr/local/bin/unshackle", "dl", "https://example.com/watch"]
        job = app_module.Job("unshackle dl https://example.com/watch", argv)
        job.status = "running"
        job.phase = "downloaden"
        with (
            mock.patch.object(app_module, "_jobs", {job.id: job}),
            mock.patch.object(app_module, "pump_queue_once"),
        ):
            app_module.write_archived_info(job)
            client = app_module.app.test_client()
            self.assertEqual(
                client.post(f"/api/jobs/{job.id}/cancel").status_code, 200
            )
            self.assertEqual(job.status, "cancelled")
            self.assertEqual(
                client.delete(f"/api/jobs/{job.id}").status_code, 200
            )
            self.assertNotIn(job.id, app_module._jobs)

    def test_index_has_no_separate_unshackle_tab(self):
        html = app_module.app.test_client().get("/").get_data(as_text=True)
        js = app_module.STATIC_DIR.joinpath("app.js").read_text(encoding="utf-8")
        i18n = app_module.STATIC_DIR.joinpath("i18n.js").read_text(encoding="utf-8")
        self.assertNotIn('data-tab="unshackle"', html)
        self.assertNotIn('id="panel-unshackle"', html)
        self.assertNotIn("panel-unshackle", js)
        self.assertNotIn("submitUnshackle", js)
        self.assertNotIn("'tab.unshackle'", i18n)
        self.assertNotIn("'unshackle.localProxy'", i18n)
        self.assertIn("unshackle dl", html)
        self.assertIn("unshackle dl", i18n)
        self.assertIn("await api('/api/jobs'", js)

    def test_parse_unshackle_command_from_streamhub(self):
        options = app_module.parse_unshackle_command(
            'unshackle dl -q 720p -al nl -sl en,nl,fr --skip-subtitle-errors -w S02E05 --display-name "Percy Jackson S01E01 The Lightning Thief" NF 80218003'
        )
        self.assertEqual(
            options,
            {
                "service": "NF",
                "title": "80218003",
                "remote": None,
                "local_proxy": None,
                "wanted": "S02E05",
                "audio_langs": "nl",
                "subtitle_langs": "en,nl,fr",
                "quality": "720p",
                "display_title": "Percy Jackson S01E01 The Lightning Thief",
            },
        )

    def test_parse_unshackle_command_rejects_unknown_option(self):
        with self.assertRaises(ValueError):
            app_module.parse_unshackle_command("unshackle dl --dangerous NF 80218003")

    def test_display_title_from_netflix_meta(self):
        title = app_module.display_title_from_meta(
            {
                "title": "Percy Jackson and the Olympians: The Lightning Thief | Netflix",
                "show_title": "Percy Jackson and the Olympians",
                "episode_title": "The Lightning Thief",
                "season": "01",
                "episode": "01",
            }
        )
        self.assertEqual(title, "Percy Jackson and the Olympians S01E01 The Lightning Thief")
        self.assertEqual(app_module.display_title_from_meta(None), "")

    def test_streamhub_jobs_endpoint_routes_unshackle_command(self):
        with (
            mock.patch.object(app_module, "_jobs", {}),
            mock.patch.object(app_module, "load_settings", return_value={"auto_start": True}),
            mock.patch.object(app_module, "enqueue_unshackle_job") as enqueue,
        ):
            enqueue.return_value.info.return_value = {
                "id": "abc",
                "kind": "ndl",
                "engine": "unshackle",
            }
            response = app_module.app.test_client().post(
                "/api/jobs",
                json={
                    "command": "unshackle dl -q 720p -al nl -sl en,nl,fr -w S02E05 NF 80218003"
                },
            )
        self.assertEqual(response.status_code, 201)
        enqueue.assert_called_once_with(
            queue=None,
            service="NF",
            title="80218003",
            remote=None,
            local_proxy=None,
            wanted="S02E05",
            audio_langs="nl",
            subtitle_langs="en,nl,fr",
            quality="720p",
            display_title=None,
        )

    def test_unshackle_detects_netflix_tv_otp(self):
        with (
            mock.patch.object(app_module, "UNSHACKLE_BINARY", "/usr/local/bin/unshackle"),
            mock.patch.object(app_module, "DOWNLOAD_DIR", "/downloads"),
        ):
            argv = app_module.build_unshackle_argv("NF", "80218003")
            job = app_module.UnshackleJob(argv, "NF", "80218003", True, True)
        job.observe_unshackle("+ Go to: https://www.netflix.com/tv2")
        otp = job.info()["otp"]
        self.assertTrue(otp["required"])
        self.assertIsNone(otp["code"])
        job.observe_unshackle("+ Enter code: 1371-6201")
        otp = job.info()["otp"]
        self.assertTrue(otp["required"])
        self.assertEqual(otp["code"], "1371-6201")
        self.assertEqual(otp["url"], "https://www.netflix.com/tv2")
        self.assertIsNotNone(otp["detected_at"])

    def test_unshackle_otp_requires_full_code(self):
        with (
            mock.patch.object(app_module, "UNSHACKLE_BINARY", "/usr/local/bin/unshackle"),
            mock.patch.object(app_module, "DOWNLOAD_DIR", "/downloads"),
        ):
            argv = app_module.build_unshackle_argv("NF", "80218003")
            job = app_module.UnshackleJob(argv, "NF", "80218003", True, True)
        job.observe_unshackle("Enter code: 1234")
        self.assertIsNone(job.info()["otp"])

    def test_unshackle_job_exposes_active_stream(self):
        with (
            mock.patch.object(app_module, "UNSHACKLE_BINARY", "/usr/local/bin/unshackle"),
            mock.patch.object(app_module, "DOWNLOAD_DIR", "/downloads"),
        ):
            argv = app_module.build_unshackle_argv("NF", "80218003", wanted="S02E05")
            job = app_module.UnshackleJob(argv, "NF", "80218003", True, True, wanted="S02E05")
        job.observe_unshackle("Downloading 47% of video")
        self.assertEqual(job.info()["active_stream"]["percent"], 47)
        self.assertEqual(job.info()["active_stream"]["kind"], "video")
        self.assertEqual(job.title, "NF 80218003 S02E05")

    def test_unshackle_ignores_standalone_percent_lines(self):
        with (
            mock.patch.object(app_module, "UNSHACKLE_BINARY", "/usr/local/bin/unshackle"),
            mock.patch.object(app_module, "DOWNLOAD_DIR", "/downloads"),
        ):
            argv = app_module.build_unshackle_argv("NF", "80218003")
            job = app_module.UnshackleJob(argv, "NF", "80218003", True, True)
        job.observe_unshackle("100%")
        self.assertEqual(job.info()["progress_streams"]["video"], [])
        self.assertIsNone(job.info()["active_stream"])

    def test_unshackle_discovered_kid_key_pairs_are_exposed(self):
        with (
            mock.patch.object(app_module, "UNSHACKLE_BINARY", "/usr/local/bin/unshackle"),
            mock.patch.object(app_module, "DOWNLOAD_DIR", "/downloads"),
        ):
            argv = app_module.build_unshackle_argv("NF", "80218003")
            job = app_module.UnshackleJob(argv, "NF", "80218003", True, True)
        pair = "000000000577bf950000000000000000:219bf8464c0a1320d02d43bd776781e1"
        job.observe_unshackle(pair + "\n")
        keys = job.info()["keys"]
        self.assertEqual(len(keys), 1)
        self.assertEqual(keys[0], {"kid": "000000000577bf950000000000000000", "key": "219bf8464c0a1320d02d43bd776781e1"})
        job.observe_unshackle(pair + "\n")
        self.assertEqual(len(job.info()["keys"]), 1)

    def test_unshackle_chapters_and_attachments_are_not_collected(self):
        with (
            mock.patch.object(app_module, "UNSHACKLE_BINARY", "/usr/local/bin/unshackle"),
            mock.patch.object(app_module, "DOWNLOAD_DIR", "/downloads"),
        ):
            argv = app_module.build_unshackle_argv("NF", "80218003")
            job = app_module.UnshackleJob(argv, "NF", "80218003", True, True)
        for line in (
            "Chapters",
            "00:00:00.000",
            "Attachments",
            "thumbnail · image/jpeg · 81181056",
        ):
            job.observe_unshackle(line)
        info = job.info()
        self.assertEqual(info["streams"]["chapter"], [])
        self.assertEqual(info["streams"]["attachment"], [])
        self.assertIsNone(info["active_stream"])

    def test_build_unshackle_argv_with_netflix_flags(self):
        with mock.patch.object(
            app_module, "UNSHACKLE_BINARY", "/usr/local/bin/unshackle"
        ), mock.patch.object(app_module, "DOWNLOAD_DIR", "/downloads"):
            argv = app_module.build_unshackle_argv(
                "NF",
                "81446288",
                remote=True,
                local_proxy=True,
                wanted="S02E05",
                audio_langs="en,nl",
                subtitle_langs="en,nl,fr",
                quality="720p",
            )
        self.assertEqual(
            argv,
            [
                "/usr/local/bin/unshackle",
                "dl",
                "-w",
                "S02E05",
                "--no-folder",
                "-al",
                "en,nl",
                "--warn-only",
                "-sl",
                "en,nl,fr",
                "-q",
                "720p",
                "--skip-subtitle-errors",
                "--output",
                "/downloads",
                "NF",
                "81446288",
            ],
        )

    def test_build_unshackle_argv_warn_only_follows_audio_langs_for_nf_and_amzn(self):
        for service, title in (("NF", "81446288"), ("AMZN", "0G07RY36V46LRCG3YBQ2Q52A2U")):
            with self.subTest(service=service):
                argv = app_module.build_unshackle_argv(
                    service, title, audio_langs="nl,en", subtitle_langs="nl"
                )
                self.assertEqual(
                    argv[argv.index("-al"):argv.index("-al") + 3],
                    ["-al", "nl,en", "--warn-only"],
                )
                self.assertLess(argv.index("--warn-only"), argv.index("-sl"))

    def test_job_log_starts_with_sent_command_and_log_page_has_dev_only(self):
        root = Path(app_module.__file__).resolve().parent
        log_html = (root / "templates" / "log.html").read_text(encoding="utf-8")
        log_js = (root / "static" / "log.js").read_text(encoding="utf-8")
        self.assertIn('id="devOnly"', log_html)
        self.assertIn('id="jobCommand"', log_html)
        self.assertIn('data-i18n="log.devOnly"', log_html)
        self.assertIn("jobCommand.textContent = command", log_js)
        with mock.patch.object(app_module, "log_file_path") as path_for:
            handle = io.StringIO()
            path_for.return_value.open.return_value = handle
            job = app_module.Job("unshackle dl -al nl --warn-only NF 81446288",
                                 ["unshackle", "--debug", "dl", "-al", "nl", "--warn-only", "NF", "81446288"])
            job.append_log("[webserver] Commando: " + job.command + "\n")
        self.assertTrue(handle.getvalue().startswith("[webserver] Commando: unshackle dl -al nl --warn-only NF 81446288\n"))
        source = inspect.getsource(app_module.Job._run)
        self.assertIn('self.append_log(f"[webserver] Commando: {command_text}\\n")', source)

    def test_build_unshackle_argv_accepts_original_audio_lang(self):
        with mock.patch.object(
            app_module, "UNSHACKLE_BINARY", "/usr/local/bin/unshackle"
        ), mock.patch.object(app_module, "DOWNLOAD_DIR", "/downloads"):
            argv = app_module.build_unshackle_argv(
                "NF", "81446288", audio_langs="orig,en"
            )
        self.assertEqual(argv[argv.index("-al") + 1], "orig,en")

    def test_build_unshackle_argv_rejects_unsafe_option(self):
        with self.assertRaises(ValueError):
            app_module.build_unshackle_argv("NF", "81446288", wanted="S01E01; rm -rf /")

    def test_extension_submit_unshackle(self):
        with (
            mock.patch.object(app_module, "EXT_TOKEN", "token"),
            mock.patch.object(app_module, "enqueue_unshackle_job") as enqueue,
        ):
            enqueue.return_value.id = "abc"
            response = app_module.app.test_client().post(
                "/api/extension/submit",
                json={
                    "token": "token",
                    "kind": "unshackle",
                    "unshackle": {
                        "service": "NF",
                        "title": "80218003",
                        "wanted": "S02E05",
                        "audio_langs": "en,nl",
                        "subtitle_langs": "en,nl,fr",
                        "quality": "720p",
                        "remote": True,
                        "local_proxy": True,
                    },
                    "queue": True,
                },
            )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.get_json(), {"ok": True, "id": "abc", "kind": "unshackle"}
        )
        enqueue.assert_called_once_with(
            "NF",
            "80218003",
            remote=True,
            local_proxy=True,
            queue=True,
            wanted="S02E05",
            audio_langs="en,nl",
            subtitle_langs="en,nl,fr",
            quality="720p",
            video_bitrate=None,
            display_title="",
            play_config=None,
        )

    def test_netflix_extension_submits_page_details(self):
        root = Path(app_module.__file__).resolve().parent / "extension" / "src"
        netflix = root.joinpath("ui/netflix.js").read_text(encoding="utf-8")
        popup = root.joinpath("ui/popup.html").read_text(encoding="utf-8")
        i18n = root.joinpath("ui/i18n.js").read_text(encoding="utf-8")
        options_js = root.joinpath("ui/options.js").read_text(encoding="utf-8")
        options_html = root.joinpath("ui/options.html").read_text(encoding="utf-8")
        manifest = json.loads(root.joinpath("manifest.json").read_text(encoding="utf-8"))
        self.assertIn('id="select_audio_lang_orig"', options_html)
        self.assertIn('orig: ["orig"], ...LANG_CODES', options_js)
        self.assertIn('if (/^orig$/i.test(raw)) return "orig";', netflix)
        self.assertIn('"options.original":', i18n)
        self.assertIn('kind: "unshackle"', netflix)
        self.assertIn("titleIdFromUrl(tab && tab.url)", netflix)
        self.assertIn("episodeLabel", netflix)
        self.assertIn('audio_langs: langCodes(cfg.select_audio).join(",")', netflix)
        self.assertIn('subtitle_langs: langCodes(cfg.select_subtitle).join(",")', netflix)
        self.assertIn("quality: qualityFromSelection(cfg.select_video)", netflix)
        self.assertIn("display_title: meta.displayTitle || \"\"", netflix)
        self.assertIn("getVideoMetadataByVideoId", netflix)
        self.assertIn('[data-uia="video-title"]', netflix)
        self.assertIn('[data-uia="episode-pane-item-now-playing"]', netflix)
        self.assertIn('[data-uia="selector-episode-header"]', netflix)
        self.assertIn('"nl-be": "nl-be"', netflix)
        self.assertIn('LANG_ALIASES[base] || base', netflix)
        self.assertIn('id="netflix-unshackle" class="kv-copy" data-i18n="netflix.action"', popup)
        self.assertIn('<script src="netflix.js"></script>', popup)
        self.assertIn('"netflix.action":', i18n)
        self.assertIn("getReleaseYear", netflix)
        self.assertIn("validYear(pageTitle)", netflix)
        self.assertIn('year: meta.year || ""', netflix)
        self.assertEqual(manifest["version"], "2.0.3.49")

    def test_prime_video_extension_submits_amzn_service(self):
        root = Path(app_module.__file__).resolve().parent / "extension" / "src"
        prime = root.joinpath("ui/prime.js").read_text(encoding="utf-8")
        popup = root.joinpath("ui/popup.html").read_text(encoding="utf-8")
        i18n = root.joinpath("ui/i18n.js").read_text(encoding="utf-8")
        self.assertEqual(app_module.detect_provider(service="AMZN"), "prime-video")
        argv = app_module.build_unshackle_argv(
            "AMZN",
            "0I0258N0JSO48PRVKX72QNRVVS",
            remote=False,
            local_proxy=False,
        )
        self.assertEqual(
            argv,
            [
                app_module.UNSHACKLE_BINARY,
                "dl",
                "--skip-subtitle-errors",
                "--output",
                str(app_module.DOWNLOAD_DIR),
                "AMZN",
                "0I0258N0JSO48PRVKX72QNRVVS",
            ],
        )
        self.assertIn("service: \"AMZN\"", prime)
        self.assertIn('provider: meta.provider || "prime-video"', prime)
        self.assertIn('[data-automation-id="release-year-badge"]', prime)
        self.assertIn('validYear(badge.getAttribute("aria-label") || "")', prime)
        self.assertEqual(
            app_module.display_title_from_meta(
                {
                    "title": "Prime Video: De film",
                    "provider": "prime-video",
                    "is_episodic": False,
                    "show_title": "De film",
                    "year": "2018",
                }
            ),
            "De film (2018)",
        )
        self.assertIn("titleIdFromUrl(tab && tab.url)", prime)
        self.assertIn('/detail\\/([A-Za-z0-9]{10,})/i', prime)
        self.assertIn('kind: "unshackle"', prime)
        self.assertIn('audio_langs: langCodes(cfg.select_audio).join(",")', prime)
        self.assertIn("quality: qualityFromSelection(cfg.select_video)", prime)
        self.assertIn('id="prime-section"', popup)
        self.assertIn('id="prime-unshackle" class="kv-copy" data-i18n="prime.action"', popup)
        self.assertIn('<script src="prime.js"></script>', popup)
        self.assertIn(
            'querySelectorAll(".kv-copy:not([data-i18n])").forEach(t=>{t.textContent=wp2Label(e.button_action)})',
            root.joinpath("ui/popup.min.js").read_text(encoding="utf-8"),
        )
        self.assertEqual(i18n.count('"popup.prime": "Prime Video"'), 3)
        self.assertEqual(i18n.count('"prime.action":'), 3)
        self.assertIn('"prime.action": "Verzend Prime Video"', i18n)
        self.assertIn('"prime.action": "Send Prime Video"', i18n)
        self.assertIn('"prime.action": "Envoyer Prime Video"', i18n)
        self.assertIn('"netflix.action": "Verzend Netflix"', i18n)
        self.assertIn('"netflix.action": "Send Netflix"', i18n)
        self.assertIn('"netflix.action": "Envoyer Netflix"', i18n)
        self.assertEqual(i18n.count('"prime.titleId":'), 3)
        self.assertIn('id="prime-save-cookies"', popup)
        self.assertIn('<script src="cookies.js"></script>', popup)
        self.assertEqual(i18n.count('"prime.saveCookies":'), 3)
        self.assertIn('id="prime-preview"', popup)
        self.assertIn('id="netflix-preview"', popup)
        self.assertIn('clean(base + " (" + year + ")")', prime)
        self.assertLess(popup.index('id="netflix-section"'), popup.index('id="key-container"'))
        self.assertLess(popup.index('id="prime-section"'), popup.index('id="key-container"'))
        hook = root.joinpath("library/content/amazon-customer-hook.js").read_text(encoding="utf-8")
        self.assertIn('META_STORE = "__crisperfxPrimeMeta"', hook)
        self.assertIn("/playbackresources/i", hook)
        self.assertIn("storeWidgets(url, data)", hook)
        self.assertIn("storePlayback(url, data, body)", hook)
        self.assertIn("window.__crisperfxPrimeMeta", prime)
        self.assertIn("/gp/video/api/getDetailPage?titleID=", prime)
        self.assertIn("args: [titleId]", prime)
        self.assertIn("function freshExactLabel(meta, currentValue)", prime)

        with (
            mock.patch.object(app_module, "EXT_TOKEN", "token"),
            mock.patch.object(app_module, "enqueue_unshackle_job") as enqueue,
        ):
            enqueue.return_value.id = "amzn-job"
            response = app_module.app.test_client().post(
                "/api/extension/submit",
                json={
                    "token": "token",
                    "kind": "unshackle",
                    "unshackle": {
                        "service": "AMZN",
                        "title": "0I0258N0JSO48PRVKX72QNRVVS",
                    },
                },
            )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json(), {"ok": True, "id": "amzn-job", "kind": "unshackle"})
        enqueue.assert_called_once_with(
            "AMZN",
            "0I0258N0JSO48PRVKX72QNRVVS",
            remote=None,
            local_proxy=None,
            queue=None,
            wanted=None,
            audio_langs=None,
            subtitle_langs=None,
            quality=None,
            video_bitrate=None,
            display_title="",
            play_config=None,
        )

    def test_vrt_extension_submits_local_url_without_proxy(self):
        root = Path(app_module.__file__).resolve().parent / "extension" / "src"
        vrt = root.joinpath("ui/vrt.js").read_text(encoding="utf-8")
        popup = root.joinpath("ui/popup.html").read_text(encoding="utf-8")
        cookies = root.joinpath("ui/cookies.js").read_text(encoding="utf-8")
        i18n = root.joinpath("ui/i18n.js").read_text(encoding="utf-8")
        url = "https://www.vrt.be/vrtmax/a-z/altijd-welkom/1/altijd-welkom-s1a1/"
        self.assertIn('id="vrt-section"', popup)
        self.assertIn('id="vrt-title"', popup)
        self.assertIn('id="vrt-episode"', popup)
        self.assertIn('id="vrt-unshackle" class="kv-copy" data-i18n="vrt.action"', popup)
        self.assertIn('id="vrt-save-cookies"', popup)
        self.assertIn('id="vrt-status"', popup)
        self.assertIn('<script src="vrt.js"></script>', popup)
        self.assertLess(popup.index('id="vrt-section"'), popup.index('id="key-container"'))
        self.assertIn('VRT: /(^|\\.)(?:[a-z0-9-]+\\.)*vrt\\.be$/i', cookies)
        self.assertIn('["VRT", "vrt-save-cookies", "vrt-status"]', cookies)
        self.assertIn('service: "VRT"', vrt)
        self.assertIn("remote: false,", vrt)
        self.assertIn("local_proxy: false", vrt)
        self.assertIn("parts.parsed.origin + path", vrt)
        self.assertIn("/s(\\d+)a(\\d+)/i", vrt)
        self.assertIn('audio_langs: langCodes(cfg.select_audio).join(",")', vrt)
        self.assertIn('subtitle_langs: langCodes(cfg.select_subtitle).join(",")', vrt)
        self.assertIn("quality: qualityFromSelection(cfg.select_video)", vrt)
        self.assertEqual(i18n.count('"popup.vrt": "VRT MAX"'), 3)
        self.assertEqual(i18n.count('"vrt.action":'), 3)
        with (
            mock.patch.object(app_module, "EXT_TOKEN", "token"),
            mock.patch.object(app_module, "enqueue_unshackle_job") as enqueue,
        ):
            enqueue.return_value.id = "vrt-job"
            response = app_module.app.test_client().post(
                "/api/extension/submit",
                json={
                    "token": "token",
                    "kind": "unshackle",
                    "unshackle": {
                        "service": "VRT",
                        "title": url,
                        "wanted": "S01E01",
                        "remote": False,
                        "local_proxy": False,
                    },
                },
            )
        self.assertEqual(response.status_code, 201)
        enqueue.assert_called_once_with(
            "VRT",
            url,
            remote=False,
            local_proxy=False,
            queue=None,
            wanted="S01E01",
            audio_langs=None,
            subtitle_langs=None,
            quality=None,
            video_bitrate=None,
            display_title="",
            play_config=None,
        )

    def test_extension_submit_uses_meta_display_title(self):
        with (
            mock.patch.object(app_module, "EXT_TOKEN", "token"),
            mock.patch.object(app_module, "enqueue_unshackle_job") as enqueue,
        ):
            enqueue.return_value.id = "abc"
            response = app_module.app.test_client().post(
                "/api/extension/submit",
                json={
                    "token": "token",
                    "kind": "unshackle",
                    "unshackle": {
                        "service": "NF",
                        "title": "83164625",
                        "wanted": "S01E01",
                    },
                    "meta": {
                        "title": "Percy Jackson and the Olympians: The Lightning Thief | Netflix",
                        "show_title": "Percy Jackson and the Olympians",
                        "episode_title": "The Lightning Thief",
                        "season": "01",
                        "episode": "01",
                    },
                },
            )
        self.assertEqual(response.status_code, 201)
        enqueue.assert_called_once_with(
            "NF",
            "83164625",
            remote=None,
            local_proxy=None,
            queue=None,
            wanted="S01E01",
            audio_langs=None,
            subtitle_langs=None,
            quality=None,
            video_bitrate=None,
            display_title="Percy Jackson and the Olympians S01E01 The Lightning Thief",
            play_config=None,
        )

    def test_extension_submit_meta_year_wins_over_short_display_title(self):
        with (
            mock.patch.object(app_module, "EXT_TOKEN", "token"),
            mock.patch.object(app_module, "enqueue_unshackle_job") as enqueue,
        ):
            enqueue.return_value.id = "amzn-movie"
            response = app_module.app.test_client().post(
                "/api/extension/submit",
                json={
                    "token": "token",
                    "kind": "unshackle",
                    "unshackle": {
                        "service": "AMZN",
                        "title": "0QBSDFLIXCPQXJBBI08YUSE4ST",
                        "display_title": "De film",
                    },
                    "meta": {
                        "title": "Prime Video: De film",
                        "provider": "prime-video",
                        "is_episodic": False,
                        "show_title": "De film",
                        "year": "2018",
                        "season": "",
                        "episode": "",
                        "wanted": "",
                        "pageUrl": "https://www.primevideo.com/region/eu/detail/0QBSDFLIXCPQXJBBI08YUSE4ST",
                    },
                },
            )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(enqueue.call_args.kwargs["display_title"], "De film (2018)")

    def test_parse_unshackle_stream_line(self):
        parsed = app_module.parse_unshackle_stream_line(
            "├── [DD+] | nl | 5.1 | 640 kb/s | Dutch", "audio"
        )
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["kind"], "audio")
        self.assertEqual(parsed["language_code"], "nl")
        self.assertEqual(parsed["language"], "Nederlands")
        self.assertIn("[DD+]", parsed["details"])
        self.assertIn("640 kb/s", parsed["details"])

    def test_ansi_bar_percent_uses_styled_fill(self):
        raw = (
            "\x1b[31m" + "━" * 20 + "\x1b[90m" + "━" * 20 + "\x1b[0m"
            " • 00:10 • 1.2 MB/s"
        )
        self.assertEqual(app_module.ansi_bar_percent(raw), 50.0)
        plain = "━" * 20 + " " * 20 + " • 00:10 • 1.2 MB/s"
        self.assertEqual(app_module.ansi_bar_percent(plain), 50.0)

    def test_unshackle_job_tracks_each_download_part(self):
        with (
            mock.patch.object(app_module, "UNSHACKLE_BINARY", "/usr/local/bin/unshackle"),
            mock.patch.object(app_module, "DOWNLOAD_DIR", "/downloads"),
        ):
            argv = app_module.build_unshackle_argv("NF", "80218003", wanted="S02E05")
            job = app_module.UnshackleJob(argv, "NF", "80218003", True, True, wanted="S02E05")
        job.observe_unshackle("1 Video")
        job.observe_unshackle(
            "└── [H.264, SDR] | en | 1280x720 @ 1452 kb/s, 23.976 FPS | playready-h264mpl31-dash"
        )
        job.observe_unshackle(
            "\x1b[31m" + "━" * 20 + "\x1b[90m" + "━" * 20 + "\x1b[0m"
            " • 00:10 • 1.2 MB/s"
        )
        job.observe_unshackle("2 Audio")
        job.observe_unshackle("├── [DD+] | nl | 5.1 | 640 kb/s | Dutch")
        job.observe_unshackle("7 Subtitles")
        job.observe_unshackle("├── [VTT] | nl | Dutch (Dubbing)")
        job.observe_unshackle("2 Chapters")
        job.observe_unshackle("└── 00:56:54.000 | Credits")
        job.observe_unshackle("1 Attachment")
        job.observe_unshackle("└── thumbnail | image/jpeg | 81677446")
        info = job.info()
        self.assertEqual(info["streams"]["video"][0]["resolution"], "1280x720")
        self.assertEqual(info["streams"]["audio"][0]["language_code"], "nl")
        self.assertEqual(len(info["streams"]["subtitle"]), 1)
        self.assertEqual(info["streams"]["chapter"], [])
        self.assertEqual(info["streams"]["attachment"], [])
        self.assertEqual(info["progress_streams"]["video"][0]["percent"], 50.0)
        self.assertEqual(info["active_stream"]["tail"], "1.2 MB/s")
        self.assertEqual(info["phase"], "downloaden")

    def test_unshackle_job_applies_uploader_tag_after_success(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "WHISKY BUSINESS [NF]"
            folder.mkdir()
            (folder / "WHISKY BUSINESS [NF].mkv").write_bytes(b"video")
            with (
                mock.patch.object(app_module, "UNSHACKLE_BINARY", "/usr/local/bin/unshackle"),
                mock.patch.object(app_module, "DOWNLOAD_DIR", root),
                mock.patch.object(
                    app_module, "load_settings", return_value={"uploader_tag": "YTS"}
                ),
            ):
                argv = app_module.build_unshackle_argv("NF", "80218003")
                job = app_module.UnshackleJob(argv, "NF", "80218003", True, True)
                job._before_paths = set()
                job.apply_unshackle_tags()
            tagged = root / "WHISKY BUSINESS [NF] YTS"
            self.assertTrue((tagged / "WHISKY BUSINESS [NF] YTS.mkv").exists())
            self.assertEqual(job.title, "NF 80218003 YTS")
            self.assertEqual(job.save_dir, tagged)
            self.assertEqual(job.folder_name, tagged.name)

    def test_progress_blocks_are_rendered_for_every_provider(self):
        js = app_module.STATIC_DIR.joinpath("app.js").read_text(encoding="utf-8")
        streams = app_module.STATIC_DIR.joinpath("streams.js").read_text(encoding="utf-8")
        i18n = app_module.STATIC_DIR.joinpath("i18n.js").read_text(encoding="utf-8")
        self.assertIn("window.renderStreamProgress(job)", js)
        self.assertIn("const KIND_LABELS = {", streams)
        self.assertIn("kind.className = 'stream-kind';", streams)
        self.assertIn("top.append(kind, text, pct);", streams)
        self.assertNotIn("job.kind === 'youtube' || job.engine === 'unshackle'", js)
        self.assertNotIn("['chapter', 'stream.chapter']", streams)
        self.assertNotIn("['attachment', 'stream.attachment']", streams)
        self.assertIn("'stream.chapter':", i18n)
        self.assertIn("'stream.attachment':", i18n)

    def test_unshackle_live_lines_are_detected(self):
        self.assertTrue(app_module.is_unshackle_live_line("1 Video"))
        self.assertTrue(app_module.is_unshackle_live_line("└── [DD+] | nl | 5.1 | 640 kb/s | Dutch"))
        self.assertTrue(app_module.is_unshackle_live_line("━" * 40 + " • 00:35 • Downloaded"))
        self.assertFalse(app_module.is_unshackle_live_line("Using server CDM (PlayReady); no local CDM required"))

    def test_unshackle_status_lines_are_detected(self):
        self.assertTrue(app_module.is_unshackle_status_line("⠋ Loading Service Config..."))
        self.assertTrue(app_module.is_unshackle_status_line("\x1b[97mPreparing Remote Service Session..."))
        self.assertTrue(app_module.is_unshackle_status_line("ESN: NFCDIE-03-TEST"))
        self.assertTrue(app_module.is_unshackle_status_line("Using server CDM (PlayReady); no local CDM required"))
        self.assertTrue(app_module.is_unshackle_status_line("playready-h264mpl31-dash from Local SQLite"))
        self.assertTrue(app_module.is_unshackle_status_line("playready-h264mpl31-dash"))
        self.assertTrue(app_module.is_unshackle_status_line("from vault API"))
        self.assertTrue(app_module.is_unshackle_status_line("from Local SQLite"))
        self.assertTrue(app_module.is_unshackle_status_line("using vault API"))
        self.assertFalse(app_module.is_unshackle_live_line("playready-h264mpl31-dash"))
        self.assertFalse(app_module.is_unshackle_live_line("from vault API"))

    def test_unshackle_job_uses_pty_for_live_progress(self):
        source = Path(app_module.__file__).read_text(encoding="utf-8")
        self.assertIn("pty.openpty()", source)
        self.assertIn("is_unshackle_live_line(line)", source)
        self.assertIn("parts.pop() if parts else combined", source)
        self.assertIn("self.append_log(cleaned + \"\\n\")", source)
        self.assertIn("nonlocal last_logged", source)

    def test_unshackle_live_output_is_saved_to_job_log(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            read_fd, write_fd = os.pipe()
            os.write(
                write_fd,
                (
                    "\r⠋ Loading Service Config...\r"
                    "\r⠙ Loading Service Config...\r"
                    "ESN: NFCDIE-03-TEST\n"
                    "Using server CDM (PlayReady); no local CDM required\n"
                    "1 Video\n"
                    "└── [H.264, SDR] | en | 1280x720 @ 1452 kb/s\n"
                    + "━" * 30 + " • 00:10 • 1.2 MB/s\r"
                    + "━" * 40 + " • 00:10 • Downloaded\r"
                    "Multiplexing to output.mkv\n"
                    "Processed all titles\n"
                ).encode("utf-8"),
            )
            os.close(write_fd)

            class FakeProc:
                def __init__(self, fd):
                    self.stdout = mock.Mock()
                    self.stdout.fileno.return_value = fd

                def wait(self):
                    return 0

            with (
                mock.patch.object(app_module, "pty", None),
                mock.patch.object(app_module, "DOWNLOAD_DIR", root),
                mock.patch.object(app_module, "LOG_DIR", root),
                mock.patch.object(app_module, "load_settings", return_value={}),
                mock.patch.object(
                    app_module.subprocess, "Popen", side_effect=lambda *a, **kw: FakeProc(read_fd)
                ),
            ):
                job = app_module.UnshackleJob(
                    ["/usr/local/bin/unshackle", "--debug", "dl", "NF", "80218003"], "NF", "80218003", True, True
                )
                job._run()
            os.close(read_fd)
            text = (root / f"{job.id}.log").read_text(encoding="utf-8")
            self.assertIn("Loading Service Config...\n", text)
            self.assertIn("Using server CDM (PlayReady); no local CDM required\n", text)
            self.assertIn("1 Video\n", text)
            self.assertIn("└── [H.264, SDR] | en | 1280x720 @ 1452 kb/s\n", text)
            self.assertIn("00:10 • Downloaded\n", text)
            self.assertIn("Multiplexing to output.mkv\n", text)
            self.assertIn("Processed all titles\n", text)
            self.assertEqual(text.count("Loading Service Config..."), 1)
            self.assertNotIn("ESN:", text)
            self.assertNotIn("1.2 MB/s", text)

    def test_unshackle_spinner_frames_and_repeated_status_blocks_are_not_logged(self):
        block = (
            "from vault API\n"
            "1 Video\n"
            "└── [H.264, SDR] | it | 1280x720 @ 1824 kb/s | playready-h264mpl31-dash\n"
            + "━" * 30 + " • 00:00 • Downloaded\n"
            "2 Audio\n"
            "├── [DD+] | it | 5.1, Atmos, JOC 16 | 768 kb/s | Italian\n"
            + "━" * 30 + " • 00:58 • Downloaded\n"
            "7 Subtitles\n"
            "├── [VTT] | nl | Dutch\n"
            + "━" * 30 + " • 01:08 • Downloaded\n"
            "2 Chapters\n"
            "├── 00:00:00.000\n"
            "└── 01:40:33.000 | Credits\n"
            "1 Attachment\n"
            "└── thumbnail | image/jpeg | 81978595\n"
            "└── 000000000a6c63450000000000000000:7c9250bbc12f4d0365d0b984b48dbb46\n"
        )
        spin = "".join(
            f"Multiplexing... {ch} {'━' * 40} • {eta} •\r"
            for ch, eta in (
                ("⠋", "--:--"), ("⠙", "--:--"), ("⠹", "00:12"),
                ("⠸", "00:10"), ("⠼", "00:10"), ("⠴", "00:10"),
            )
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            read_fd, write_fd = os.pipe()
            os.write(write_fd, (block * 3 + spin + "Multiplexing to output.mkv\nProcessed all titles\n").encode("utf-8"))
            os.close(write_fd)

            class FakeProc:
                def __init__(self, fd):
                    self.stdout = mock.Mock()
                    self.stdout.fileno.return_value = fd

                def wait(self):
                    return 0

            with (
                mock.patch.object(app_module, "pty", None),
                mock.patch.object(app_module, "DOWNLOAD_DIR", root),
                mock.patch.object(app_module, "LOG_DIR", root),
                mock.patch.object(app_module, "load_settings", return_value={}),
                mock.patch.object(
                    app_module.subprocess, "Popen", side_effect=lambda *a, **kw: FakeProc(read_fd)
                ),
            ):
                job = app_module.UnshackleJob(
                    ["/usr/local/bin/unshackle", "--debug", "dl", "NF", "80218003"], "NF", "80218003", True, True
                )
                job._run()
            os.close(read_fd)
            text = (root / f"{job.id}.log").read_text(encoding="utf-8")
            self.assertEqual(text.count("from vault API"), 1)
            self.assertEqual(text.count("1 Video"), 1)
            self.assertEqual(text.count("01:08 • Downloaded"), 1)
            self.assertEqual(text.count("└── thumbnail | image/jpeg | 81978595"), 1)
            self.assertNotIn("Multiplexing...", text)
            self.assertNotIn("00:12", text)
            self.assertNotIn("--:--", text)
            self.assertIn("Multiplexing to output.mkv\n", text)
            self.assertIn("Processed all titles\n", text)


if __name__ == "__main__":
    unittest.main()

class UnshackleConfigTests(unittest.TestCase):
    def test_unshackle_config_endpoints(self):
        import yaml

        with tempfile.TemporaryDirectory() as directory:
            cfg = Path(directory) / "unshackle.yaml"
            with mock.patch.object(app_module, "UNSHACKLE_CONFIG_FILE", cfg):
                client = app_module.app.test_client()
                response = client.get("/api/unshackle/config")
                self.assertEqual(response.status_code, 200)
                data = response.get_json()
                self.assertFalse(data["exists"])
                self.assertEqual(data["data"], {})

                payload = {"data": {"services": {"NETFLIX": {"enabled": True, "username": "u"}}, "count": 2}}
                response = client.post("/api/unshackle/config", json=payload)
                self.assertEqual(response.status_code, 200)
                saved = response.get_json()
                self.assertTrue(saved["exists"])
                self.assertEqual(saved["data"]["services"]["NETFLIX"]["username"], "u")

                response = client.get("/api/unshackle/config")
                data = response.get_json()
                self.assertTrue(data["exists"])
                self.assertEqual(data["data"]["count"], 2)
                self.assertEqual(
                    yaml.safe_load(cfg.read_text(encoding="utf-8"))["services"]["NETFLIX"]["enabled"],
                    True,
                )

    def test_unshackle_section_heads_and_descriptions(self):
        import yaml

        with tempfile.TemporaryDirectory() as directory:
            cfg = Path(directory) / "unshackle.yaml"
            cfg.write_text(
                "# ====================================================================\n"
                "# 01 | GENERAL SETTINGS\n"
                "# ====================================================================\n"
                "# De uploader-tag die achter de titel komt\n"
                "tag: CrFX\n"
                "tag_group_name: CrFX\n"
                "\n"
                "# ====================================================================\n"
                "# 02 | DOWNLOAD SETTINGS\n"
                "# ====================================================================\n"
                "output_dir: /downloads\n",
                encoding="utf-8",
            )
            with mock.patch.object(app_module, "UNSHACKLE_CONFIG_FILE", cfg):
                data = app_module.load_unshackle_config()
        self.assertEqual(
            data["sections"],
            [
                {"title": "01 | GENERAL SETTINGS", "keys": ["tag", "tag_group_name"]},
                {"title": "02 | DOWNLOAD SETTINGS", "keys": ["output_dir"]},
            ],
        )
        self.assertEqual(
            data["descriptions"],
            {"tag": "De uploader-tag die achter de titel komt"},
        )

    def test_unshackle_metadata_blocks_and_hidden_status(self):
        with tempfile.TemporaryDirectory() as directory:
            cfg = Path(directory) / "unshackle.yaml"
            cfg.write_text(
                "# ====================================================================\n"
                "# 01 | DOWNLOAD SETTINGS\n"
                "# ====================================================================\n"
                "# Description: Convert subtitles to a preferred format.\n"
                "# Type: string\n"
                "# Options: [\"original\", \"srt\", \"vtt\", \"ass\", \"ssa\", \"ttml\", \"smi\", \"sub\", \"mpl2\", \"tmp\"]\n"
                "# Default: unset\n"
                "# Widget: select\n"
                "# Note: Names/aliases are case-insensitive.\n"
                "# Status: experimental\n"
                "sub_format: srt\n"
                "\n"
                "# Description: SDH/CC cue handling.\n"
                "# Type: boolean | string\n"
                "# Options: [true, false, \"replace\"]\n"
                "# Default: true\n"
                "# Widget: select\n"
                "# Note: Forced tracks are retained.\n"
                "# Status: beta\n"
                "strip_sdh: true\n"
                "\n"
                "# Description: Sensitive login data.\n"
                "# Type: string | list | mapping\n"
                "# Options: username:password[:extra]\n"
                "# Widget: password\n"
                "# Sensitive: true\n"
                "# Status: secret\n"
                "credentials:\n"
                "  # Description: CR login data.\n"
                "  # Type: string | list | mapping\n"
                "  # Options: username:password[:extra]\n"
                "  # Widget: password\n"
                "  # Sensitive: true\n"
                "  # Status: secret\n"
                "  CR: username:password\n",
                encoding="utf-8",
            )
            with mock.patch.object(app_module, "UNSHACKLE_CONFIG_FILE", cfg):
                data = app_module.load_unshackle_config()
        self.assertEqual(data["descriptions"]["sub_format"], "Convert subtitles to a preferred format.")
        self.assertEqual(data["metadata"]["sub_format"]["type"], "string")
        self.assertEqual(data["metadata"]["sub_format"]["widget"], "select")
        self.assertEqual(data["metadata"]["strip_sdh"]["type"], "boolean | string")
        self.assertEqual(data["metadata"]["strip_sdh"]["widget"], "select")
        self.assertEqual(data["metadata"]["credentials.CR"]["widget"], "password")
        self.assertTrue(data["metadata"]["credentials.CR"]["sensitive"])
        self.assertEqual(data["metadata"]["credentials.CR"]["description"], "CR login data.")
        for entry in (
            data["metadata"]["sub_format"],
            data["metadata"]["strip_sdh"],
            data["metadata"]["credentials.CR"],
        ):
            self.assertNotIn("status", json.dumps(entry, ensure_ascii=False).lower())
        self.assertNotIn("experimental", json.dumps(data["descriptions"], ensure_ascii=False))

    def test_unshackle_metadata_typed_options_and_extra_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            cfg = Path(directory) / "unshackle.yaml"
            cfg.write_text(
                "# Description: SDH handling.\n"
                "# Type: boolean | string\n"
                "# Options: [true, false, \"replace\"]\n"
                "# Default: true\n"
                "# Widget: select\n"
                "# Examples: replace, blur\n"
                "# Min: 0\n"
                "# Max: 2\n"
                "# Unit: tracks\n"
                "# Placeholders: {id}, {language}\n"
                "# Source: https://example.com/docs\n"
                "strip_sdh: replace\n",
                encoding="utf-8",
            )
            with mock.patch.object(app_module, "UNSHACKLE_CONFIG_FILE", cfg):
                data = app_module.load_unshackle_config()
        meta = data["metadata"]["strip_sdh"]
        self.assertEqual(meta["options_list"], [True, False, "replace"])
        self.assertIsInstance(meta["options_list"][0], bool)
        self.assertIsInstance(meta["options_list"][1], bool)
        self.assertIsInstance(meta["options_list"][2], str)
        self.assertEqual(meta["examples"], "replace, blur")
        self.assertEqual(meta["min"], "0")
        self.assertEqual(meta["max"], "2")
        self.assertEqual(meta["unit"], "tracks")
        self.assertEqual(meta["placeholders"], "{id}, {language}")
        self.assertEqual(meta["source"], "https://example.com/docs")

    def test_unshackle_nested_descriptions_and_blank_line_reset(self):
        with tempfile.TemporaryDirectory() as directory:
            cfg = Path(directory) / "unshackle.yaml"
            cfg.write_text(
                "# ====================================================================\n"
                "# 01 | GENERAL SETTINGS\n"
                "# ====================================================================\n"
                "# Directories\n"
                "directories:\n"
                "  # Cache folder\n"
                "  cache: /cache/\n"
                "\n"
                "# Stale comment\n"
                "\n"
                "dl:\n"
                "  # Subtitle format\n"
                "  sub_format: srt\n",
                encoding="utf-8",
            )
            with mock.patch.object(app_module, "UNSHACKLE_CONFIG_FILE", cfg):
                data = app_module.load_unshackle_config()
        self.assertEqual(
            data["descriptions"],
            {
                "directories": "Directories",
                "directories.cache": "Cache folder",
                "dl.sub_format": "Subtitle format",
            },
        )
        self.assertNotIn("====", " ".join(data["descriptions"].values()))


class ExtensionCookieSyncTests(unittest.TestCase):
    def test_cookie_sync_writes_default_txt_per_service(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            cookies = (
                "# Netscape HTTP Cookie File\n"
                ".netflix.com\tTRUE\t/\tTRUE\t1893456000\tsession\tABC123\n"
            )
            with mock.patch.object(app_module, "EXT_TOKEN", "token"), mock.patch.object(
                app_module, "UNSHACKLE_COOKIES_DIR", base
            ):
                client = app_module.app.test_client()
                response = client.post(
                    "/api/extension/cookies",
                    json={"token": "bad", "service": "NF", "cookies": cookies},
                )
                self.assertEqual(response.status_code, 401)
                response = client.post(
                    "/api/extension/cookies",
                    json={"token": "token", "service": "EVIL", "cookies": cookies},
                )
                self.assertEqual(response.status_code, 400)
                for service, text in (
                    ("NF", cookies),
                    ("AMZN", ".primevideo.com\tTRUE\t/\tTRUE\t1893456000\tubid-main\tXYZ789\n"),
                ):
                    response = client.post(
                        "/api/extension/cookies",
                        json={"token": "token", "service": service, "cookies": text},
                    )
                    self.assertEqual(response.status_code, 200)
                    body = response.get_json()
                    self.assertTrue(body["ok"])
                    self.assertEqual(body["count"], 1)
                    target = base / service / "default.txt"
                    self.assertEqual(Path(body["path"]), target)
                    self.assertIn(text.strip(), target.read_text(encoding="utf-8"))

    def test_cookie_sync_rejects_malformed_lines(self):
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(app_module, "EXT_TOKEN", "token"), mock.patch.object(
                app_module, "UNSHACKLE_COOKIES_DIR", Path(directory)
            ):
                client = app_module.app.test_client()
                response = client.post(
                    "/api/extension/cookies",
                    json={"token": "token", "service": "AMZN", "cookies": "not a cookie\n"},
                )
                self.assertEqual(response.status_code, 400)
                self.assertFalse(list(Path(directory).glob("**/default.txt")))

    def test_vtmgo_extension_and_cookies(self):
        root = Path(app_module.__file__).resolve().parent / "extension" / "src"
        vtmgo = root.joinpath("ui/vtmgo.js").read_text(encoding="utf-8")
        popup = root.joinpath("ui/popup.html").read_text(encoding="utf-8")
        cookies_js = root.joinpath("ui/cookies.js").read_text(encoding="utf-8")
        i18n = root.joinpath("ui/i18n.js").read_text(encoding="utf-8")
        manifest = json.loads(root.joinpath("manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["version"], "2.0.3.49")
        self.assertEqual(app_module.detect_provider(service="VTMGO"), "vtm-go")
        self.assertEqual(app_module.detect_provider(meta={"provider": "vtm-go"}), "vtm-go")
        self.assertIn("VTMGO", app_module.UNSHACKLE_COOKIE_SERVICES)
        url = "https://www.vtmgo.be/vtmgo/afspelen/bbcf0e0e-dcc5-4c79-9198-9f4a92d606be"
        argv = app_module.build_unshackle_argv(
            "VTMGO",
            url,
            remote=False,
            local_proxy=False,
            wanted="",
        )
        self.assertEqual(
            argv,
            [
                app_module.UNSHACKLE_BINARY,
                "dl",
                "--skip-subtitle-errors",
                "--output",
                str(app_module.DOWNLOAD_DIR),
                "VTMGO",
                url,
            ],
        )
        enqueue_src = inspect.getsource(app_module.enqueue_unshackle_job)
        self.assertIn('elif service_upper in ("NF", "AMZN", "VTMGO", "STRMZ"):', enqueue_src)
        self.assertIn('service: "VTMGO"', vtmgo)
        self.assertIn('kind: "unshackle"', vtmgo)
        self.assertIn("titleIdFromUrl(tab && tab.url)", vtmgo)
        self.assertIn('wanted: ""', vtmgo)
        self.assertIn('provider: "vtm-go"', vtmgo)
        self.assertIn("vtmgo\\.be", cookies_js)
        self.assertIn('["VTMGO", "vtmgo-save-cookies", "vtmgo-status"]', cookies_js)
        self.assertIn('id="vtmgo-section"', popup)
        self.assertIn('id="vtmgo-unshackle" class="kv-copy" data-i18n="vtmgo.action"', popup)
        self.assertIn('id="vtmgo-save-cookies" class="kv-copy subtle" data-i18n="vtmgo.saveCookies"', popup)
        self.assertIn('<script src="vtmgo.js"></script>', popup)
        self.assertEqual(i18n.count('"popup.vtmgo": "VTM GO"'), 3)
        self.assertEqual(i18n.count('"vtmgo.action":'), 3)
        self.assertIn('"vtmgo.action": "Verzend VTM GO"', i18n)
        self.assertIn('"vtmgo.action": "Send VTM GO"', i18n)
        self.assertIn('"vtmgo.action": "Envoyer VTM GO"', i18n)

        # STRMZ extension assertions (mirror VTMGO)
        strmz = root.joinpath("ui/strmz.js").read_text(encoding="utf-8")
        self.assertIn('tr("strmz.action"', strmz)
        self.assertIn('titleIdFromUrl(tab && tab.url)', strmz)
        self.assertIn('provider: "streamz"', strmz)
        self.assertIn("streamz\\.be", cookies_js)
        self.assertIn('["STRMZ", "strmz-save-cookies", "strmz-status"]', cookies_js)
        self.assertIn('id="strmz-section"', popup)
        self.assertIn('id="strmz-unshackle" class="kv-copy" data-i18n="strmz.action"', popup)
        self.assertIn('id="strmz-save-cookies" class="kv-copy subtle" data-i18n="strmz.saveCookies"', popup)
        self.assertIn('<script src="strmz.js"></script>', popup)
        self.assertEqual(i18n.count('"popup.strmz": "Streamz"'), 3)
        self.assertEqual(i18n.count('"strmz.action":'), 3)
        self.assertIn('"strmz.action": "Verzend Streamz"', i18n)
        self.assertIn('"strmz.action": "Send Streamz"', i18n)

        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            text = (
                ".streamz.be\tTRUE\t/\tTRUE\t1893456000\tlfvp_streamz_auth\tTOK123\n"
                "www.streamz.be\tFALSE\t/\tTRUE\t1893456000\tlfvp_device_id\tDEV456\n"
            )
            with mock.patch.object(app_module, "EXT_TOKEN", "token"), mock.patch.object(
                app_module, "UNSHACKLE_COOKIES_DIR", base
            ):
                client = app_module.app.test_client()
                response = client.post(
                    "/api/extension/cookies",
                    json={"token": "token", "service": "STRMZ", "cookies": text},
                )
                self.assertEqual(response.status_code, 200)
                body = response.get_json()
                self.assertTrue(body["ok"])
                self.assertEqual(body["count"], 2)
                target = base / "STRMZ" / "default.txt"
                orig = base / "STRMZ" / "default.orig.txt"
                self.assertEqual(Path(body["path"]), target)
                self.assertTrue(target.exists())
                self.assertTrue(orig.exists())
                saved = target.read_text(encoding="utf-8")
                self.assertIn("lfvp_streamz_auth\tTOK123", saved)
                self.assertEqual(saved, orig.read_text(encoding="utf-8"))
                target.write_text("stale\n", encoding="utf-8")
                app_module.restore_extension_cookies("STRMZ")
                self.assertEqual(
                    target.read_text(encoding="utf-8"),
                    orig.read_text(encoding="utf-8"),
                )

        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            text = (
                ".vtmgo.be\tTRUE\t/\tTRUE\t1893456000\tdpg-component-at\tTOK123\n"
                "www.vtmgo.be\tFALSE\t/\tTRUE\t1893456000\tlfvp_device_id\tDEV456\n"
            )
            with mock.patch.object(app_module, "EXT_TOKEN", "token"), mock.patch.object(
                app_module, "UNSHACKLE_COOKIES_DIR", base
            ):
                client = app_module.app.test_client()
                bad = client.post(
                    "/api/extension/cookies",
                    json={"token": "token", "service": "VTMGO", "cookies": "not a cookie\n"},
                )
                self.assertEqual(bad.status_code, 400)
                response = client.post(
                    "/api/extension/cookies",
                    json={"token": "token", "service": "VTMGO", "cookies": text},
                )
                self.assertEqual(response.status_code, 200)
                body = response.get_json()
                self.assertTrue(body["ok"])
                self.assertEqual(body["count"], 2)
                target = base / "VTMGO" / "default.txt"
                orig = base / "VTMGO" / "default.orig.txt"
                self.assertEqual(Path(body["path"]), target)
                self.assertTrue(target.exists())
                self.assertTrue(orig.exists())
                saved = target.read_text(encoding="utf-8")
                self.assertIn("dpg-component-at\tTOK123", saved)
                self.assertEqual(saved, orig.read_text(encoding="utf-8"))
                target.write_text("stale\n", encoding="utf-8")
                app_module.restore_extension_cookies("VTMGO")
                self.assertEqual(
                    target.read_text(encoding="utf-8"),
                    orig.read_text(encoding="utf-8"),
                )


class UnshackleProbeFlowTests(unittest.TestCase):
    SKIP_DL_OUTPUT = [
        "Vid *CENC 1920x1080 | 5644 Kbps | 2 | 25 | avc1.640028 | eng | 358 Segments\n",
        "Aud *CENC 7 | 640 Kbps | 6 | nl | ec-3 | 358 Segments\n",
        "Aud *CENC 9 | 640 Kbps | 6 | en | ec-3 | 358 Segments\n",
        "Sub 8 | nld | Nederlands | 358 Segments\n",
        "Processed all titles in 0m12s\n",
    ]
    LIST_OUTPUT = [
        "│ 7 Videos │\n",
        "│ ├── [H.264, SDR] | en | 1280x720 @ 1705 kb/s, 23.976 FPS | │\n",
        "│ 27 Audio │\n",
        "│ ├── [DD+] | en | 5.1 | 640 kb/s | English │\n",
        "│ ├── [DD+] | nl | 5.1 | 640 kb/s | Dutch │\n",
        "│ 8 Subtitles │\n",
        "│ ├── [VTT] | nl | Dutch │\n",
        "│ 2 Chapters │\n",
        "│ 1 Attachment │\n",
        "Processed all titles in 0m4s\n",
        "+ Original language: en\n",
    ]

    @staticmethod
    def _fake_popen(lines):
        class FakeStdout:
            def __iter__(self):
                return iter(lines)

        class FakeProc:
            stdout = FakeStdout()

            def wait(self):
                return 0

        return FakeProc()

    def _wait(self, job, wanted=("queued", "needs_selection", "failed")):
        import time

        for _ in range(200):
            if job.status in wanted and job.finished is not None and job.log_file is None:
                return
            time.sleep(0.05)
        self.fail(f"job bleef in {job.status} ({job.phase})")

    def test_queue_add_uses_skip_dl_and_parses_selected_streams(self):
        import time

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (
                mock.patch.object(app_module, "_jobs", {}),
                mock.patch.object(app_module, "DOWNLOAD_DIR", root),
                mock.patch.object(app_module, "LOG_DIR", root),
                mock.patch.object(
                    app_module.subprocess,
                    "Popen",
                    return_value=self._fake_popen(self.SKIP_DL_OUTPUT),
                ),
                mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
                mock.patch.object(app_module, "pump_queue_once"),
                mock.patch.object(app_module, "write_archived_info"),
                mock.patch.object(app_module, "load_settings", return_value={"auto_start": False}),
                mock.patch.object(app_module, "pty", None),
            ):
                job = app_module.enqueue_unshackle_job(
                    "NF",
                    "81666228",
                    remote=True,
                    local_proxy=True,
                    wanted="S04E05",
                    audio_langs="orig,nl-be,en,lol",
                    subtitle_langs="nl,en",
                    quality="720p",
                    video_bitrate="0-2500",
                )
                self.addCleanup(job.close_log)
                self.assertEqual(job.argv[job.argv.index("dl") + 1], "--skip-dl")
                self.assertNotIn("--list", job.argv)
                self.assertEqual(job.argv[job.argv.index("-al") + 1], "orig,nl-be,en,lol")
                self.assertEqual(job.argv[job.argv.index("-sl") + 1], "nl,en")
                self.assertEqual(job.argv[job.argv.index("-q") + 1], "720p")
                self.assertEqual(job.argv[job.argv.index("-vb-range") + 1], "0-2500")
                self._wait(job)
                self.assertEqual(job.status, "queued")
                self.assertEqual(job.phase, "queued")
                self.assertEqual(job.progress, None)
                self.assertFalse(job.needs_stream_selection)
                self.assertNotIn("--skip-dl", job.argv)
                self.assertNotIn("--skip-dl", job.command)
                self.assertEqual(job.argv[job.argv.index("dl") + 1], "-w")
                info = job.info()
                streams = info["streams"]
                self.assertEqual([item["track"] for item in streams["video"]], ["2"])
                self.assertEqual([item["track"] for item in streams["audio"]], ["7", "9"])
                self.assertEqual([item["track"] for item in streams["subtitle"]], ["8"])
                self.assertEqual(
                    [item["track"] for item in info["streams"]["available_streams"]["video"]],
                    ["2"],
                )
                self.assertEqual(
                    info["progress_streams"], {"video": [], "audio": [], "subtitle": []}
                )
                self.assertIsNone(info["active_stream"])
                job.close_log()

    def test_skip_dl_probe_can_start_queue_without_saving(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (
                mock.patch.object(app_module, "_jobs", {}),
                mock.patch.object(app_module, "_queue_pump_active", {"ndl": False, "youtube": False}),
                mock.patch.object(app_module, "DOWNLOAD_DIR", root),
                mock.patch.object(app_module, "LOG_DIR", root),
                mock.patch.object(
                    app_module.subprocess,
                    "Popen",
                    return_value=self._fake_popen(self.SKIP_DL_OUTPUT),
                ),
                mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
                mock.patch.object(app_module, "write_archived_info"),
                mock.patch.object(app_module, "load_settings", return_value={"auto_start": False}),
                mock.patch.object(app_module, "pty", None),
            ):
                job = app_module.enqueue_unshackle_job(
                    "NF",
                    "81666228",
                    remote=True,
                    local_proxy=True,
                    wanted="S04E05",
                    audio_langs="orig,nl-be,en,lol",
                    subtitle_langs="nl,en",
                    quality="720p",
                    video_bitrate="0-2500",
                )
                self.addCleanup(job.close_log)
                self._wait(job)
                self.assertEqual(job.status, "queued")
                self.assertEqual(job.argv[job.argv.index("-al") + 1], "orig,nl-be,en,lol")
                self.assertEqual(job.argv[job.argv.index("-sl") + 1], "nl,en")
                self.assertEqual(job.argv[job.argv.index("-q") + 1], "720p")
                self.assertEqual(job.argv[job.argv.index("-vb-range") + 1], "0-2500")
                with mock.patch.object(job, "launch") as launch:
                    started, remaining = app_module.activate_queue("ndl")
                    self.assertEqual(started, 1)
                    self.assertEqual(remaining, 0)
                    launch.assert_called_once()
                self.assertEqual(job.status, "running")
                self.assertNotIn("--skip-dl", job.argv)
                self.assertNotIn("--list", job.argv)
                job.status = "cancelled"
                job.close_log()

    def test_skip_dl_save_removes_probe_flags_and_runs_real_download(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (
                mock.patch.object(app_module, "_jobs", {}),
                mock.patch.object(app_module, "_queue_pump_active", {"ndl": False, "youtube": False}),
                mock.patch.object(app_module, "DOWNLOAD_DIR", root),
                mock.patch.object(app_module, "LOG_DIR", root),
                mock.patch.object(
                    app_module.subprocess,
                    "Popen",
                    return_value=self._fake_popen(self.SKIP_DL_OUTPUT),
                ),
                mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
                mock.patch.object(app_module, "write_archived_info"),
                mock.patch.object(app_module, "load_settings", return_value={"auto_start": False}),
                mock.patch.object(app_module, "pty", None),
            ):
                job = app_module.enqueue_unshackle_job(
                    "NF",
                    "81666228",
                    remote=True,
                    local_proxy=True,
                    wanted="S04E05",
                    audio_langs="nl,en",
                    subtitle_langs="nl",
                    quality="720p",
                )
                self.addCleanup(job.close_log)
                self._wait(job)
                client = app_module.app.test_client()
                response = client.post(
                    f"/api/jobs/{job.id}/streams",
                    json={"tracks": {"video": ["2"], "audio": ["7"], "subtitle": ["8"]}},
                )
                self.assertEqual(response.status_code, 200)
                info = response.get_json()
                self.assertEqual(info["status"], "queued")
                self.assertEqual(info["phase"], "queued")
                self.assertFalse(info["needs_stream_selection"])
                self.assertEqual(
                    info["progress_streams"], {"video": [], "audio": [], "subtitle": []}
                )
                self.assertIsNone(info["active_stream"])
                for flag in ("--list", "--skip-dl", "--skip-download"):
                    self.assertNotIn(flag, info["command"])
                    self.assertNotIn(flag, job.argv)
                self.assertEqual(job.argv[job.argv.index("-al") + 1], "nl")
                self.assertEqual(job.argv[job.argv.index("-sl") + 1], "nld")
                self.assertEqual(job.argv[job.argv.index("-q") + 1], "1080")
                self.assertEqual(job.argv[job.argv.index("-ab") + 1], "640")
                self.assertEqual(job.argv[job.argv.index("-c") + 1], "6")
                self.assertNotIn("--debug", job.argv)
                with mock.patch.object(job, "launch") as launch:
                    started, remaining = app_module.activate_queue("ndl")
                    self.assertEqual(started, 1)
                    self.assertEqual(remaining, 0)
                    launch.assert_called_once()
                self.assertNotIn("--skip-dl", job.argv)
                self.assertNotIn("--list", job.argv)
                job.status = "cancelled"
                job.close_log()

    def test_more_streams_strips_languages_and_uses_list(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (
                mock.patch.object(app_module, "_jobs", {}),
                mock.patch.object(app_module, "_queue_pump_active", {"ndl": False, "youtube": False}),
                mock.patch.object(app_module, "DOWNLOAD_DIR", root),
                mock.patch.object(app_module, "LOG_DIR", root),
                mock.patch.object(
                    app_module.subprocess,
                    "Popen",
                    return_value=self._fake_popen(self.LIST_OUTPUT),
                ),
                mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
                mock.patch.object(app_module, "write_archived_info"),
                mock.patch.object(app_module, "load_settings", return_value={"auto_start": False}),
                mock.patch.object(app_module, "pty", None),
            ):
                job = app_module.enqueue_unshackle_job(
                    "NF",
                    "81666228",
                    remote=True,
                    local_proxy=True,
                    wanted="S04E05",
                    audio_langs="orig,nl-be,en,lol",
                    subtitle_langs="nl,en",
                    quality="720p",
                    video_bitrate="0-2500",
                )
                self.addCleanup(job.close_log)
                self._wait(job)
                client = app_module.app.test_client()
                response = client.post(f"/api/jobs/{job.id}/more-streams")
                self.assertEqual(response.status_code, 200)
                for flag in (
                    "-l", "--lang", "-vl", "-al", "-sl", "-fsl", "--forced-s-lang",
                    "--require-audio", "--require-video", "--require-subs",
                    "-q", "--quality", "-vb-range", "-ab", "-c", "-fs", "-fso",
                    "--skip-dl", "--skip-download",
                ):
                    self.assertNotIn(flag, job.argv, flag)
                self.assertEqual(job.argv[job.argv.index("dl") + 1], "--list")
                self.assertEqual(job.argv[-2:], ["NF", "81666228"])
                self.assertNotIn("--debug", job.argv)
                self.assertNotIn("--remote", job.argv)
                self.assertNotIn("--local-proxy", job.argv)
                self.assertEqual(job.phase, "streams controleren")
                self._wait(job)
                self.assertEqual(job.status, "needs_selection")
                self.assertEqual(job.phase, "queued")
                info = job.info()
                available = info["streams"]["available_streams"]
                self.assertEqual(len(available["video"]), 1)
                self.assertEqual(len(available["audio"]), 2)
                self.assertEqual(len(available["subtitle"]), 1)
                self.assertEqual(available["video"][0]["track"], "v1")
                self.assertEqual(available["audio"][0]["track"], "a1")
                self.assertEqual(available["subtitle"][0]["track"], "s1")
                self.assertEqual(info["streams"]["audio"], [])
                self.assertEqual(info["streams"]["subtitle"], [])
                self.assertEqual(
                    info["progress_streams"], {"video": [], "audio": [], "subtitle": []}
                )
                self.assertIsNone(info["active_stream"])
                self.assertEqual(job._unshackle_original_language, "en")
                self.assertEqual(
                    job.list_track_map["audio"]["a1"]["language_code"], "en"
                )

                save = client.post(
                    f"/api/jobs/{job.id}/streams",
                    json={"tracks": {"video": ["v1"], "audio": ["a1"], "subtitle": ["s1"]}},
                )
                self.assertEqual(save.status_code, 200)
                saved = save.get_json()
                self.assertEqual(saved["status"], "queued")
                self.assertEqual(saved["phase"], "queued")
                self.assertFalse(saved["needs_stream_selection"])
                self.assertNotIn("--list", job.command)
                self.assertNotIn("--skip-dl", job.command)
                self.assertEqual(job.argv[job.argv.index("-al") + 1], "en")
                self.assertEqual(job.argv[job.argv.index("-sl") + 1], "nl")
                self.assertEqual(job.argv[job.argv.index("-q") + 1], "720")
                self.assertEqual(job.argv[job.argv.index("-vb") + 1], "1705")
                self.assertEqual(job.argv[job.argv.index("-ab") + 1], "640")
                self.assertEqual(job.argv[job.argv.index("-c") + 1], "5.1")
                self.assertEqual(job.argv[-2:], ["NF", "81666228"])
                with mock.patch.object(job, "launch") as launch:
                    started, remaining = app_module.activate_queue("ndl")
                    self.assertEqual(started, 1)
                    self.assertEqual(remaining, 0)
                    launch.assert_called_once()
                job.status = "cancelled"
                job.close_log()

    def test_skip_dl_rich_tree_redraws_do_not_duplicate_tracks(self):
        frame = [
            "1 Video\n",
            "└── [H.264, SDR] | en | 1280x720 @ 1705 kb/s, 23.976 FPS |\n",
            "playready-h264mpl31-dash\n",
            "1 Audio\n",
            "└── [DD+] | en | 5.1 | 640 kb/s | English\n",
            "2 Subtitles\n",
            "├── [VTT] | nl | Dutch\n",
            "└── [VTT] | en | English\n",
            "2 Chapters\n",
            "├── 00:00:00.000\n",
            "└── 00:42:25.000 | Credits\n",
            "1 Attachment\n",
            "└── thumbnail | image/jpeg | 81666228\n",
            "00:01 • SKIPPED\n",
        ]
        variant = [
            ("│   " + line if line.startswith(("├", "└")) else line).replace("\n", " │\n")
            if line.startswith(("├", "└")) else line
            for line in frame
        ]
        output = frame * 9 + variant * 2 + [
            "Skipped downloads as --skip-dl was used...\n",
            "Processed all titles in 0m6s\n",
        ]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (
                mock.patch.object(app_module, "_jobs", {}),
                mock.patch.object(app_module, "_queue_pump_active", {"ndl": False, "youtube": False}),
                mock.patch.object(app_module, "DOWNLOAD_DIR", root),
                mock.patch.object(app_module, "LOG_DIR", root),
                mock.patch.object(
                    app_module.subprocess,
                    "Popen",
                    return_value=self._fake_popen(output),
                ),
                mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
                mock.patch.object(app_module, "pump_queue_once"),
                mock.patch.object(app_module, "write_archived_info"),
                mock.patch.object(app_module, "load_settings", return_value={"auto_start": False}),
                mock.patch.object(app_module, "pty", None),
            ):
                job = app_module.enqueue_unshackle_job(
                    "NF",
                    "81666228",
                    remote=True,
                    local_proxy=True,
                    wanted="S04E05",
                    audio_langs="orig,nl-be,en,lol",
                    subtitle_langs="nl,en",
                    quality="720p",
                    video_bitrate="0-2500",
                )
                self.addCleanup(job.close_log)
                self._wait(job)
                info = job.info()
                self.assertEqual(
                    [item["track"] for item in info["streams"]["video"]], ["v1"]
                )
                self.assertEqual(
                    [item["track"] for item in info["streams"]["audio"]], ["a1"]
                )
                self.assertEqual(
                    [item["track"] for item in info["streams"]["subtitle"]], ["s1", "s2"]
                )
                available = info["streams"]["available_streams"]
                self.assertEqual([item["track"] for item in available["video"]], ["v1"])
                self.assertEqual([item["track"] for item in available["audio"]], ["a1"])
                self.assertEqual(
                    [item["track"] for item in available["subtitle"]], ["s1", "s2"]
                )
                self.assertEqual(job.list_track_map["audio"]["a1"]["bitrate"], 640.0)
                self.assertEqual(
                    info["progress_streams"], {"video": [], "audio": [], "subtitle": []}
                )
                self.assertIsNone(info["active_stream"])
                client = app_module.app.test_client()
                response = client.post(
                    f"/api/jobs/{job.id}/streams",
                    json={"tracks": {"video": ["v1"], "audio": ["a1"], "subtitle": ["s1", "s2"]}},
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(job.argv[job.argv.index("-q") + 1], "720")
                self.assertEqual(job.argv[job.argv.index("-al") + 1], "en")
                self.assertEqual(job.argv[job.argv.index("-sl") + 1], "nl,en")
                self.assertEqual(job.argv[job.argv.index("-ab") + 1], "640")
                self.assertEqual(job.argv[job.argv.index("-c") + 1], "5.1")
                job.close_log()

    def test_amzn_key_pair_branch_is_not_parsed_as_audio_stream(self):
        frame = [
            "1 Video\n",
            "└── [H.264, SDR] | nl | 640x480 @ 2000 kb/s, 23.976 FPS\n",
            "1 Audio\n",
            "└── [AAC] | nl | 2.0 | 128 kb/s | Dutch\n",
            "00:03 • SKIPPED\n",
            "AGgAdAB0AHAAOgAvAC8AcwBjAGgAZQBtAGEAcwAuAG0AaQBjAHIAbwBzAG8AZgB0AC4AYw\n",
            "└── 9a4e53ab34d943b49e9044d7b9514858:862f54675741e1dfd6b3e50d2e58cb81\n",
            "from vault API\n",
            "Skipped downloads as --skip-dl was used...\n",
            "Processed all titles in 0m11s \n",
        ]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (
                mock.patch.object(app_module, "_jobs", {}),
                mock.patch.object(app_module, "DOWNLOAD_DIR", root),
                mock.patch.object(app_module, "LOG_DIR", root),
                mock.patch.object(
                    app_module.subprocess,
                    "Popen",
                    return_value=self._fake_popen(frame * 3),
                ),
                mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
                mock.patch.object(app_module, "write_archived_info"),
                mock.patch.object(app_module, "pump_queue_once"),
                mock.patch.object(app_module, "load_settings", return_value={"auto_start": False}),
                mock.patch.object(app_module, "pty", None),
            ):
                job = app_module.enqueue_unshackle_job(
                    "AMZN",
                    "0OWMXTUQYUJ377LA3BK7F2QGJ2",
                    remote=True,
                    local_proxy=True,
                    wanted="S01E10",
                    audio_langs="orig,nl-be,en,lol",
                    subtitle_langs="nl,en",
                    quality="720p",
                    video_bitrate="0-2500",
                )
                self.addCleanup(job.close_log)
                self._wait(job)
                info = job.info()
                self.assertEqual(
                    [item["track"] for item in info["streams"]["video"]], ["v1"]
                )
                self.assertEqual(
                    [item["track"] for item in info["streams"]["audio"]], ["a1"]
                )
                self.assertEqual(
                    [
                        item["track"]
                        for item in info["streams"]["subtitle"]
                        if item["track"] is not None
                    ],
                    [],
                )
                self.assertEqual(
                    [item["track"] for item in info["streams"]["available_streams"]["audio"]],
                    ["a1"],
                )
                self.assertEqual(
                    job.decryption_keys.get("9a4e53ab34d943b49e9044d7b9514858"),
                    "862f54675741e1dfd6b3e50d2e58cb81",
                )
                job.close_log()

    def test_vrt_list_probe_applies_stored_selection_flags(self):
        url = "https://www.vrt.be/vrtmax/a-z/altijd-welkom/1/altijd-welkom-s1a5/"
        argv = [
            "/usr/local/bin/unshackle", "dl", "--list",
            "-w", "S01E05", "--no-folder",
            "-al", "orig,nl-be,en,lol", "--warn-only",
            "-sl", "nl,en", "-q", "720p", "-vb-range", "0-2500",
            "--skip-subtitle-errors", "--output", "/downloads", "VRT", url,
        ]
        output = [
            "│ 6 Videos                                                           │\n",
            "│ ├── [H.264, SDR] | nl | 1920x1080 @ 4995 kb/s, 50.000 FPS          │\n",
            "│ ├── [H.264, SDR] | nl | 1280x720 @ 3298 kb/s, 50.000 FPS           │\n",
            "│ ├── [H.264, SDR] | nl | 960x540 @ 2196 kb/s, 25.000 FPS            │\n",
            "│ ├── [H.264, SDR] | nl | 768x432 @ 1299 kb/s, 25.000 FPS            │\n",
            "│ ├── [H.264, SDR] | nl | 640x360 @ 899 kb/s, 25.000 FPS             │\n",
            "│ └── [H.264, SDR] | nl | 480x270 @ 550 kb/s, 25.000 FPS             │\n",
            "│ 2 Audio                                                            │\n",
            "│ ├── [AAC] | nl | 2.0 | 96 kb/s | Dutch                             │\n",
            "│ └── [AAC] | nl | 2.0 | 96 kb/s | Dutch (Descriptive)               │\n",
            "│ 1 Subtitle                                                         │\n",
            "│ └── [STPP] | nl | Dutch                                            │\n",
            "Nothing was exported\n",
            "Processed all titles in 0m1s\n",
        ]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (
                mock.patch.object(app_module, "_jobs", {}),
                mock.patch.object(app_module, "DOWNLOAD_DIR", root),
                mock.patch.object(app_module, "LOG_DIR", root),
                mock.patch.object(
                    app_module.subprocess,
                    "Popen",
                    return_value=self._fake_popen(output * 3),
                ) as popen,
                mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
                mock.patch.object(app_module, "write_archived_info"),
                mock.patch.object(app_module, "pump_queue_once"),
                mock.patch.object(app_module, "load_settings", return_value={"auto_start": False}),
                mock.patch.object(app_module, "pty", None),
            ):
                job = app_module.UnshackleJob(
                    argv, "VRT", url, False, False,
                    wanted="S01E05", audio_langs="orig,nl-be,en,lol",
                    subtitle_langs="nl,en", quality="720p",
                    video_bitrate="0-2500", list_mode=True,
                )
                self.addCleanup(job.close_log)
                job.run_probe()
                self._wait(job, wanted=("needs_selection", "failed"))
                self.assertEqual(job.status, "needs_selection")
                info = job.info()
                streams = info["streams"]
                available = streams["available_streams"]
                run_argv = popen.call_args.args[0]
                self.assertEqual(run_argv[run_argv.index("dl") + 1], "--list")
                self.assertEqual(run_argv[run_argv.index("-w") + 1], "S01E05")
                self.assertNotIn("--debug", run_argv)
                self.assertEqual(run_argv[-2:], ["VRT", url])
                self.assertEqual(len(available["video"]), 6)
                self.assertEqual([item["track"] for item in available["audio"]], ["a1", "a2"])
                self.assertEqual([item["track"] for item in available["subtitle"]], ["s1"])
                self.assertEqual([item["track"] for item in streams["video"]], ["v3"])
                self.assertEqual([item["track"] for item in streams["audio"]], ["a1"])
                self.assertEqual([item["track"] for item in streams["subtitle"]], ["s1"])
                self.assertTrue(streams["list_selection"])
                job.close_log()

    def test_box_drawing_corner_is_not_parsed_as_stream(self):
        for line in ("│ └── ┘", "└──┘", "│ └── │", "┘"):
            self.assertIsNone(app_module.parse_unshackle_stream_line(line, "subtitle", "s2"))

    def test_finished_and_cancelled_unshackle_jobs_clear_progress_state(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (
                mock.patch.object(app_module, "_jobs", {}),
                mock.patch.object(app_module, "DOWNLOAD_DIR", root),
                mock.patch.object(app_module, "LOG_DIR", root),
                mock.patch.object(
                    app_module.subprocess,
                    "Popen",
                    return_value=self._fake_popen(self.SKIP_DL_OUTPUT),
                ),
                mock.patch.object(app_module, "fetch_manifest_text", return_value=None),
                mock.patch.object(app_module, "write_archived_info"),
                mock.patch.object(app_module, "pump_queue_once"),
                mock.patch.object(app_module, "pty", None),
            ):
                job = app_module.UnshackleJob(
                    ["unshackle", "dl", "NF", "81666228"],
                    "NF",
                    "81666228",
                    True,
                    True,
                )
                self.addCleanup(job.close_log)
                job._run()
                self.assertEqual(job.status, "done")
                info = job.info()
                self.assertEqual(
                    info["progress_streams"], {"video": [], "audio": [], "subtitle": []}
                )
                self.assertIsNone(info["active_stream"])

                item = {"kind": "video", "label": "720p", "percent": 15.0}
                job.active_stream = dict(item)
                job.progress_streams["video"] = [dict(item)]
                job.status = "running"
                job.proc = None
                job.cancel()
                info = job.info()
                self.assertEqual(info["status"], "cancelled")
                self.assertEqual(
                    info["progress_streams"], {"video": [], "audio": [], "subtitle": []}
                )
                self.assertIsNone(info["active_stream"])
                job.close_log()

    def test_frontend_more_streams_button_uses_endpoint_for_unshackle(self):
        js = app_module.STATIC_DIR.joinpath("app.js").read_text(encoding="utf-8")
        self.assertIn("job.engine === 'unshackle'", js)
        self.assertIn("`/api/jobs/${job.id}/more-streams`", js)
        self.assertIn("T('action.moreStreams')", js)
