"""Tests for the settings API routes."""

import pytest
import responses
from sqlalchemy import select

from app.database import AsyncSessionLocal
from app.models.settings import Settings


class TestHealth:
    async def test_health_check(self, client):
        resp = await client.get("/api/health")
        assert resp.status_code == 200
        assert resp.json() == {"status": "healthy"}


class TestReadSettings:
    async def test_defaults_after_seed(self, client):
        resp = await client.get("/api/settings")
        assert resp.status_code == 200
        data = resp.json()
        assert data["immich_api_base"] == ""
        assert data["immich_api_key_set"] is False
        assert data["immich_allow_insecure_ssl"] is False
        assert data["asset_types"] == "IMAGE,VIDEO"
        assert data["concurrency"] == 2
        assert data["convert_image_formats"] == "jpg,png,webp,heic,avif,tiff,gif,bmp"
        assert data["image_target_format"] == "jxl"
        assert data["image_jxl_effort"] == 7
        assert data["image_quality_heic"] == 80
        assert data["image_quality_avif"] == 75
        assert data["output_mode"] == "upload"
        assert data["local_output_dir"] == "/app/output"
        assert data["local_keep_originals"] is False
        assert data["convert_live_photo_videos"] is True
        assert data["video_target_codec"] == "av1"
        assert (
            data["convert_video_codecs"]
            == "h264,hevc,av1,vp9,vp8,mpeg4,mjpeg,prores,other"
        )
        assert data["video_crf_hevc"] == 26
        assert data["video_crf_hevc_retry"] == 30
        assert data["video_preset_hevc"] == "slow"
        assert data["upload_external_assets"] is False
        assert data["image_cjxl_args"] == ""
        assert data["image_magick_args"] == ""
        assert data["video_ffmpeg_args"] == ""


class TestUpdateSettings:
    async def test_partial_update_only_changes_given_fields(self, client):
        resp = await client.put("/api/settings", json={"video_crf": 30})
        assert resp.status_code == 200
        data = resp.json()
        assert data["video_crf"] == 30
        assert data["video_preset"] == 4  # unchanged

    async def test_update_persists(self, client):
        await client.put("/api/settings", json={"concurrency": 5})
        resp = await client.get("/api/settings")
        assert resp.json()["concurrency"] == 5

    async def test_setting_api_key_reflects_in_key_set_flag(self, client):
        resp = await client.put("/api/settings", json={"immich_api_key": "secret-key"})
        assert resp.json()["immich_api_key_set"] is True
        assert "secret-key" not in resp.text

    async def test_allow_insecure_ssl_persists(self, client):
        resp = await client.put(
            "/api/settings", json={"immich_allow_insecure_ssl": True}
        )
        assert resp.json()["immich_allow_insecure_ssl"] is True

    async def test_out_of_range_video_crf_rejected(self, client):
        resp = await client.put("/api/settings", json={"video_crf": 999})
        assert resp.status_code == 422

    async def test_convert_image_formats_persists(self, client):
        resp = await client.put(
            "/api/settings", json={"convert_image_formats": "jpg,heic"}
        )
        assert resp.json()["convert_image_formats"] == "jpg,heic"

    async def test_image_target_format_and_quality_persist(self, client):
        resp = await client.put(
            "/api/settings",
            json={
                "image_target_format": "avif",
                "image_quality_avif": 65,
                "image_quality_avif_retry": 50,
            },
        )
        data = resp.json()
        assert data["image_target_format"] == "avif"
        assert data["image_quality_avif"] == 65
        assert data["image_quality_avif_retry"] == 50

    async def test_invalid_image_target_format_rejected(self, client):
        resp = await client.put(
            "/api/settings", json={"image_target_format": "<script>"}
        )
        assert resp.status_code == 422

    async def test_out_of_range_image_quality_rejected(self, client):
        resp = await client.put("/api/settings", json={"image_quality_heic": 150})
        assert resp.status_code == 422

    async def test_image_jxl_effort_persists(self, client):
        resp = await client.put("/api/settings", json={"image_jxl_effort": 3})
        assert resp.json()["image_jxl_effort"] == 3

    async def test_image_jxl_effort_accepts_ten(self, client):
        resp = await client.put("/api/settings", json={"image_jxl_effort": 10})
        assert resp.json()["image_jxl_effort"] == 10

    async def test_out_of_range_image_jxl_effort_rejected(self, client):
        resp = await client.put("/api/settings", json={"image_jxl_effort": 11})
        assert resp.status_code == 422

    async def test_output_mode_and_local_dir_persist(self, client):
        resp = await client.put(
            "/api/settings",
            json={
                "output_mode": "local",
                "local_output_dir": "/data/converted",
                "local_keep_originals": True,
            },
        )
        data = resp.json()
        assert data["output_mode"] == "local"
        assert data["local_output_dir"] == "/data/converted"
        assert data["local_keep_originals"] is True

    @pytest.mark.parametrize(
        "payload",
        [
            {"output_mode": "ftp"},
            {"output_mode": ""},
            {"local_output_dir": ""},
            {"local_output_dir": "   "},
            {"local_output_dir": "relative/path"},
            {"local_output_dir": "/data/\x00converted"},
            {"output_mode": "local", "local_output_dir": ""},
            {"output_mode": "local", "local_output_dir": "relative/path"},
        ],
    )
    async def test_invalid_output_settings_rejected(self, client, payload):
        resp = await client.put("/api/settings", json=payload)
        assert resp.status_code == 422

    @pytest.mark.parametrize(
        "payload",
        [
            {"output_mode": "upload"},
            {"output_mode": "local"},
            {"output_mode": "local", "local_output_dir": "/data/converted"},
            {"local_output_dir": "/data/converted"},
            {"asset_types": "IMAGE"},
            {"asset_types": "VIDEO"},
            {"asset_types": "VIDEO,IMAGE"},
            {"convert_image_formats": ""},
            {"convert_image_formats": "jpg,png"},
            {"convert_image_formats": "heic,jpg"},
            {"video_audio_bitrate": "128k"},
            {"video_audio_bitrate": " 128k "},
            {"video_audio_bitrate": "1.5M"},
            {"video_audio_bitrate": "64000"},
        ],
    )
    async def test_valid_output_and_format_settings_accepted(self, client, payload):
        resp = await client.put("/api/settings", json=payload)
        assert resp.status_code == 200

    @pytest.mark.parametrize(
        "payload",
        [
            {"asset_types": "AUDIO"},
            {"asset_types": "IMAGE,AUDIO"},
            {"asset_types": "image"},
            {"asset_types": ""},
            {"asset_types": "IMAGE,"},
            {"asset_types": " IMAGE"},
            {"convert_image_formats": "jpg,exe"},
            {"convert_image_formats": "JPG"},
            {"convert_image_formats": "jpg,png,"},
            {"convert_image_formats": "jpg, png"},
            {"convert_image_formats": " "},
            {"video_audio_bitrate": ""},
            {"video_audio_bitrate": "abc"},
            {"video_audio_bitrate": "64 k"},
            {"video_audio_bitrate": "-64k"},
            {"video_audio_bitrate": "0"},
            {"video_audio_bitrate": "128k; rm -rf /"},
            {"video_audio_bitrate": "64kb"},
        ],
    )
    async def test_invalid_format_and_bitrate_settings_rejected(self, client, payload):
        resp = await client.put("/api/settings", json=payload)
        assert resp.status_code == 422

    async def test_video_audio_bitrate_is_trimmed(self, client):
        resp = await client.put("/api/settings", json={"video_audio_bitrate": " 128k "})
        assert resp.status_code == 200
        data = (await client.get("/api/settings")).json()
        assert data["video_audio_bitrate"] == "128k"

    async def test_explicit_null_leaves_validated_settings_unchanged(self, client):
        updated = await client.put(
            "/api/settings",
            json={
                "asset_types": "VIDEO",
                "convert_image_formats": "jpg,heic",
                "video_audio_bitrate": "128k",
                "output_mode": "local",
                "local_output_dir": "/data/converted",
            },
        )
        assert updated.status_code == 200
        resp = await client.put(
            "/api/settings",
            json={
                "asset_types": None,
                "convert_image_formats": None,
                "video_audio_bitrate": None,
                "output_mode": None,
                "local_output_dir": None,
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["asset_types"] == "VIDEO"
        assert data["convert_image_formats"] == "jpg,heic"
        assert data["video_audio_bitrate"] == "128k"
        assert data["output_mode"] == "local"
        assert data["local_output_dir"] == "/data/converted"

    async def test_local_mode_rejected_with_empty_legacy_dir(self, client):
        async with AsyncSessionLocal() as db:
            row = (
                await db.execute(select(Settings).where(Settings.id == 1))
            ).scalar_one()
            row.local_output_dir = ""
            row.output_mode = "upload"
            await db.commit()
        resp = await client.put("/api/settings", json={"output_mode": "local"})
        assert resp.status_code == 422
        data = (await client.get("/api/settings")).json()
        assert data["output_mode"] == "upload"
        assert data["local_output_dir"] == ""

        fixed = await client.put(
            "/api/settings", json={"output_mode": "local", "local_output_dir": "/data"}
        )
        assert fixed.status_code == 200
        assert fixed.json()["output_mode"] == "local"

    async def test_custom_args_persist(self, client):
        resp = await client.put(
            "/api/settings",
            json={
                "image_cjxl_args": "--faster_decoding=1",
                "image_magick_args": "-strip -set comment 'a b'",
                "video_ffmpeg_args": "-svtav1-params film-grain=8",
            },
        )
        data = resp.json()
        assert data["image_cjxl_args"] == "--faster_decoding=1"
        assert data["image_magick_args"] == "-strip -set comment 'a b'"
        assert data["video_ffmpeg_args"] == "-svtav1-params film-grain=8"

    async def test_custom_args_can_be_cleared(self, client):
        await client.put("/api/settings", json={"video_ffmpeg_args": "-an"})
        resp = await client.put("/api/settings", json={"video_ffmpeg_args": ""})
        assert resp.status_code == 200
        assert resp.json()["video_ffmpeg_args"] == ""

    async def test_explicit_null_leaves_custom_args_unchanged(self, client):
        await client.put("/api/settings", json={"image_magick_args": "-strip"})
        resp = await client.put(
            "/api/settings",
            json={"image_magick_args": None, "video_ffmpeg_args": None},
        )
        assert resp.status_code == 200
        assert resp.json()["image_magick_args"] == "-strip"
        assert resp.json()["video_ffmpeg_args"] == ""

    async def test_explicit_null_leaves_any_setting_unchanged(self, client):
        resp = await client.put("/api/settings", json={"concurrency": None})
        assert resp.status_code == 200
        assert resp.json()["concurrency"] == 2

    async def test_custom_args_with_unbalanced_quote_rejected(self, client):
        resp = await client.put("/api/settings", json={"video_ffmpeg_args": "-x 'oops"})
        assert resp.status_code == 422

    async def test_custom_args_too_long_rejected(self, client):
        resp = await client.put(
            "/api/settings", json={"image_magick_args": "-a " * 1000}
        )
        assert resp.status_code == 422

    async def test_custom_args_with_null_byte_rejected(self, client):
        resp = await client.put("/api/settings", json={"image_cjxl_args": "-a\u0000b"})
        assert resp.status_code == 422

    async def test_api_base_is_trimmed_on_save(self, client):
        resp = await client.put(
            "/api/settings",
            json={"immich_api_base": "  https://photos.example.com/api/  "},
        )
        assert resp.status_code == 200
        assert resp.json()["immich_api_base"] == "https://photos.example.com/api/"

    async def test_changing_api_base_clears_stored_key(self, client):
        await client.put(
            "/api/settings",
            json={
                "immich_api_base": "https://old.example.com/api/",
                "immich_api_key": "secret-key",
            },
        )
        resp = await client.put(
            "/api/settings",
            json={"immich_api_base": "https://new.example.com/api/"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["immich_api_base"] == "https://new.example.com/api/"
        assert data["immich_api_key_set"] is False
        assert data["immich_api_key_cleared"] is True
        assert (await client.get("/api/settings")).json()["immich_api_key_set"] is False

    async def test_trivial_api_base_normalization_keeps_stored_key(self, client):
        await client.put(
            "/api/settings",
            json={
                "immich_api_base": "https://photos.example.com/api/",
                "immich_api_key": "secret-key",
            },
        )
        resp = await client.put(
            "/api/settings",
            json={"immich_api_base": "HTTPS://PHOTOS.EXAMPLE.COM:443/api"},
        )
        assert resp.status_code == 200
        assert resp.json()["immich_api_key_set"] is True
        assert resp.json()["immich_api_key_cleared"] is False

    async def test_changing_api_base_with_new_key_keeps_new_key(self, client):
        await client.put(
            "/api/settings",
            json={
                "immich_api_base": "https://old.example.com/api/",
                "immich_api_key": "old-key",
            },
        )
        resp = await client.put(
            "/api/settings",
            json={
                "immich_api_base": "https://new.example.com/api/",
                "immich_api_key": "new-key",
            },
        )
        assert resp.status_code == 200
        assert resp.json()["immich_api_key_set"] is True
        assert resp.json()["immich_api_key_cleared"] is False

    async def test_changing_api_base_with_empty_key_clears_stored_key(self, client):
        await client.put(
            "/api/settings",
            json={
                "immich_api_base": "https://old.example.com/api/",
                "immich_api_key": "old-key",
            },
        )
        resp = await client.put(
            "/api/settings",
            json={
                "immich_api_base": "https://new.example.com/api/",
                "immich_api_key": "",
            },
        )
        assert resp.status_code == 200
        assert resp.json()["immich_api_key_set"] is False

    async def test_scheme_change_clears_stored_key(self, client):
        await client.put(
            "/api/settings",
            json={
                "immich_api_base": "http://photos.example.com/api/",
                "immich_api_key": "secret-key",
            },
        )
        resp = await client.put(
            "/api/settings",
            json={"immich_api_base": "https://photos.example.com/api/"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["immich_api_key_set"] is False
        assert data["immich_api_key_cleared"] is True

    @pytest.mark.parametrize(
        "api_base",
        [
            "ftp://photos.example.com/api/",
            "file:///etc/passwd",
            "javascript:alert(1)",
            "https://",
            "not a url",
            "http://photos.example.com/api/\nInjected: header",
            "http://evil\\@saved-host/api",
            "http://evil\\@saved-host/api/",
            "https://user:pass@saved-host/api",
            "http://saved-host%40evil.com/api",
            "http://photos.example.com:99999/api",
        ],
    )
    async def test_invalid_api_base_scheme_rejected(self, client, api_base):
        resp = await client.put("/api/settings", json={"immich_api_base": api_base})
        assert resp.status_code == 422

    async def test_rejected_bypass_url_keeps_saved_key(self, client):
        await client.put(
            "/api/settings",
            json={
                "immich_api_base": "https://saved-host/api/",
                "immich_api_key": "secret-key",
            },
        )
        resp = await client.put(
            "/api/settings",
            json={"immich_api_base": "http://evil\\@saved-host/api"},
        )
        assert resp.status_code == 422
        data = (await client.get("/api/settings")).json()
        assert data["immich_api_base"] == "https://saved-host/api/"
        assert data["immich_api_key_set"] is True


class TestConnectionCheck:
    async def test_missing_credentials(self, client):
        resp = await client.post("/api/settings/test-connection", json={})
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is False
        assert "required" in data["error"]

    async def test_insecure_ssl_override_is_passed_to_client(self, client, monkeypatch):
        await client.put(
            "/api/settings",
            json={
                "immich_api_base": "https://saved.example.com/api/",
                "immich_api_key": "key",
                "immich_allow_insecure_ssl": True,
            },
        )
        captured = {}

        class FakeImmichClient:
            def __init__(self, **kwargs):
                captured.update(kwargs)

            def test_connection(self):
                return False, "connection failed"

        monkeypatch.setattr("app.routes.settings.ImmichClient", FakeImmichClient)
        resp = await client.post(
            "/api/settings/test-connection",
            json={"immich_allow_insecure_ssl": False},
        )
        assert resp.json()["ok"] is False
        assert captured["verify_ssl"] is True

    @responses.activate
    async def test_success_reports_server_version(self, client):
        responses.add(
            responses.POST,
            "https://immich.example.com/api/search/metadata",
            json={"assets": {"items": [], "nextCursor": None}},
        )
        responses.add(
            responses.GET,
            "https://immich.example.com/api/server/version",
            json={"major": 3, "minor": 0, "patch": 3},
        )
        resp = await client.post(
            "/api/settings/test-connection",
            json={
                "immich_api_base": "https://immich.example.com/api/",
                "immich_api_key": "key",
            },
        )
        data = resp.json()
        assert data["ok"] is True
        assert data["server_version"] == "3.0.3"

    @responses.activate
    async def test_404_without_api_suffix_hints_at_missing_api_path(self, client):
        responses.add(
            responses.POST,
            "https://immich.example.com/search/metadata",
            status=404,
        )
        resp = await client.post(
            "/api/settings/test-connection",
            json={
                "immich_api_base": "https://immich.example.com/",
                "immich_api_key": "key",
            },
        )
        data = resp.json()
        assert data["ok"] is False
        assert "/api" in data["error"]

    @responses.activate
    async def test_404_with_api_suffix_already_present_has_no_hint(self, client):
        responses.add(
            responses.POST,
            "https://immich.example.com/api/search/metadata",
            status=404,
        )
        resp = await client.post(
            "/api/settings/test-connection",
            json={
                "immich_api_base": "https://immich.example.com/api/",
                "immich_api_key": "key",
            },
        )
        data = resp.json()
        assert data["ok"] is False
        assert data["error"] == "Search failed: HTTP 404"

    @responses.activate
    async def test_old_immich_reports_missing_search_cursor(self, client):
        responses.add(
            responses.POST,
            "https://immich.example.com/api/search/metadata",
            json={"assets": {"items": [], "nextPage": "2"}},
        )
        resp = await client.post(
            "/api/settings/test-connection",
            json={
                "immich_api_base": "https://immich.example.com/api/",
                "immich_api_key": "key",
            },
        )
        data = resp.json()
        assert data["ok"] is False
        assert "did not return a search cursor" in data["error"]
        assert "v3.2.0 or newer" in data["error"]

    @responses.activate
    async def test_uses_saved_credentials_when_override_omitted(self, client):
        await client.put(
            "/api/settings",
            json={
                "immich_api_base": "https://saved.example.com/api/",
                "immich_api_key": "saved-key",
            },
        )
        responses.add(
            responses.POST,
            "https://saved.example.com/api/search/metadata",
            json={"assets": {"items": [], "nextCursor": None}},
        )
        resp = await client.post("/api/settings/test-connection", json={})
        assert resp.json()["ok"] is True

    async def test_different_api_base_requires_key_in_request(
        self, client, monkeypatch
    ):
        await client.put(
            "/api/settings",
            json={
                "immich_api_base": "https://saved.example.com/api/",
                "immich_api_key": "saved-key",
            },
        )
        called = False

        class FakeImmichClient:
            def __init__(self, **kwargs):
                nonlocal called
                called = True

        monkeypatch.setattr("app.routes.settings.ImmichClient", FakeImmichClient)
        resp = await client.post(
            "/api/settings/test-connection",
            json={"immich_api_base": "https://new.example.com/api/"},
        )
        data = resp.json()
        assert data["ok"] is False
        assert "API key is required" in data["error"]
        assert called is False

    @responses.activate
    async def test_different_api_base_uses_supplied_key(self, client):
        await client.put(
            "/api/settings",
            json={
                "immich_api_base": "https://old.example.com/api/",
                "immich_api_key": "old-key",
            },
        )
        responses.add(
            responses.POST,
            "https://new.example.com/api/search/metadata",
            json={"assets": {"items": [], "nextCursor": None}},
        )
        responses.add(
            responses.GET,
            "https://new.example.com/api/server/version",
            json={"major": 4, "minor": 0, "patch": 0},
        )
        resp = await client.post(
            "/api/settings/test-connection",
            json={
                "immich_api_base": "https://new.example.com/api/",
                "immich_api_key": "new-key",
            },
        )
        assert resp.json()["ok"] is True
        assert resp.json()["server_version"] == "4.0.0"
        assert responses.calls[0].request.headers["x-api-key"] == "new-key"

    @responses.activate
    async def test_same_api_base_after_normalization_uses_saved_key(self, client):
        await client.put(
            "/api/settings",
            json={
                "immich_api_base": "https://saved.example.com/api/",
                "immich_api_key": "saved-key",
            },
        )
        responses.add(
            responses.POST,
            "https://saved.example.com/api/search/metadata",
            json={"assets": {"items": [], "nextCursor": None}},
        )
        resp = await client.post(
            "/api/settings/test-connection",
            json={"immich_api_base": "https://saved.example.com/api"},
        )
        assert resp.json()["ok"] is True
        assert responses.calls[0].request.headers["x-api-key"] == "saved-key"

    async def test_http_to_https_change_requires_key(self, client):
        await client.put(
            "/api/settings",
            json={
                "immich_api_base": "http://saved-host/api/",
                "immich_api_key": "saved-key",
            },
        )
        resp = await client.post(
            "/api/settings/test-connection",
            json={"immich_api_base": "https://saved-host/api/"},
        )
        data = resp.json()
        assert data["ok"] is False
        assert "API key is required" in data["error"]

    @pytest.mark.parametrize(
        "api_base",
        [
            "ftp://host/api",
            "file:///etc/passwd",
            "https://",
            "http://evil\\@saved-host/api",
            "http://user@saved-host/api",
            "http://saved-host%40evil.com/api",
        ],
    )
    async def test_invalid_api_base_rejected(self, client, api_base):
        resp = await client.post(
            "/api/settings/test-connection",
            json={"immich_api_base": api_base, "immich_api_key": "key"},
        )
        assert resp.status_code == 422


class TestVideoCodecSettings:
    async def test_hevc_fields_persist(self, client):
        resp = await client.put(
            "/api/settings",
            json={
                "video_target_codec": "hevc",
                "convert_video_codecs": "h264,vp9",
                "video_crf_hevc": 22,
                "video_crf_hevc_retry": 28,
                "video_preset_hevc": "medium",
            },
        )
        assert resp.status_code == 200
        data = (await client.get("/api/settings")).json()
        assert data["video_target_codec"] == "hevc"
        assert data["convert_video_codecs"] == "h264,vp9"
        assert data["video_crf_hevc"] == 22
        assert data["video_crf_hevc_retry"] == 28
        assert data["video_preset_hevc"] == "medium"

    @pytest.mark.parametrize(
        "payload",
        [
            {"video_target_codec": "vp9"},
            {"video_preset_hevc": "warp"},
            {"video_crf_hevc": 52},
            {"video_crf_hevc_retry": -1},
            {"convert_video_codecs": "h264,divx"},
            {"convert_video_codecs": "h264,"},
            {"convert_video_codecs": ",,"},
            {"convert_video_codecs": ""},
        ],
    )
    async def test_invalid_values_rejected(self, client, payload):
        resp = await client.put("/api/settings", json=payload)
        assert resp.status_code == 422
