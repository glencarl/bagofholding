"""Basic tests for service/server.py, the inventory HTTP API + static server."""

import json
import urllib.error
import urllib.request

import pytest


def _get(base_url, path):
    with urllib.request.urlopen(f"{base_url}{path}") as resp:
        return resp.status, json.loads(resp.read())


def _put(base_url, path, payload, method="PUT", headers=None):
    body = json.dumps(payload).encode("utf-8")
    all_headers = {"Content-Type": "application/json"}
    all_headers.update(headers or {})
    req = urllib.request.Request(
        f"{base_url}{path}", data=body, method=method, headers=all_headers
    )
    return urllib.request.urlopen(req)


def _port(base_url):
    return int(base_url.rsplit(":", 1)[1])


class TestApiInventory:
    def test_get_returns_empty_dict_when_no_data_file_exists(self, live_server):
        status, data = _get(live_server, "/api/inventory")
        assert status == 200
        assert data == {}

    def test_get_returns_json_content_type(self, live_server):
        with urllib.request.urlopen(f"{live_server}/api/inventory") as resp:
            assert resp.headers["Content-Type"] == "application/json; charset=utf-8"

    def test_put_then_get_round_trips_data(self, live_server, sample_inventory):
        resp = _put(live_server, "/api/inventory", sample_inventory)
        assert resp.status == 204

        status, data = _get(live_server, "/api/inventory")
        assert status == 200
        assert data == sample_inventory

    def test_put_persists_to_disk(self, live_server, service_module, sample_inventory):
        _put(live_server, "/api/inventory", sample_inventory)
        with open(service_module.DATA_FILE, "r", encoding="utf-8") as f:
            assert json.load(f) == sample_inventory

    def test_put_invalid_json_returns_400(self, live_server):
        req = urllib.request.Request(
            f"{live_server}/api/inventory",
            data=b"not valid json",
            method="PUT",
            headers={"Content-Type": "application/json"},
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(req)
        assert exc_info.value.code == 400

    def test_post_is_accepted_as_alias_for_put(self, live_server, sample_inventory):
        resp = _put(live_server, "/api/inventory", sample_inventory, method="POST")
        assert resp.status == 204

        status, data = _get(live_server, "/api/inventory")
        assert data == sample_inventory

    def test_trailing_slash_is_treated_as_same_endpoint(self, live_server, sample_inventory):
        resp = _put(live_server, "/api/inventory/", sample_inventory)
        assert resp.status == 204

    def test_corrupt_data_file_is_treated_as_empty_inventory(
        self, live_server, service_module, data_file_with
    ):
        data_file_with(service_module, "{not valid json")
        status, data = _get(live_server, "/api/inventory")
        assert status == 200
        assert data == {}


class TestStaticFileFallback:
    def test_non_api_get_serves_static_file(self, live_server):
        with urllib.request.urlopen(f"{live_server}/inventory.html") as resp:
            assert resp.status == 200
            assert b"<html" in resp.read().lower()

    def test_missing_static_file_returns_404(self, live_server):
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(f"{live_server}/does-not-exist.html")
        assert exc_info.value.code == 404


class TestBindAddress:
    def test_defaults_to_localhost(self, service_module, monkeypatch):
        monkeypatch.delenv("BAGOFHOLDING_HOST", raising=False)
        assert service_module.get_bind_address() == ("127.0.0.1", 8000)

    def test_blank_override_falls_back_to_localhost(self, service_module, monkeypatch):
        monkeypatch.setenv("BAGOFHOLDING_HOST", "  ")
        assert service_module.get_bind_address(8123) == ("127.0.0.1", 8123)

    def test_env_var_overrides_host(self, service_module, monkeypatch):
        monkeypatch.setenv("BAGOFHOLDING_HOST", "0.0.0.0")
        assert service_module.get_bind_address(8000) == ("0.0.0.0", 8000)


class TestWriteProtection:
    @pytest.mark.parametrize("method", ["PUT", "POST"])
    def test_foreign_origin_is_rejected(
        self, live_server, service_module, sample_inventory, method
    ):
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            _put(
                live_server,
                "/api/inventory",
                sample_inventory,
                method=method,
                headers={"Origin": "http://example.com"},
            )
        assert exc_info.value.code == 403
        status, data = _get(live_server, "/api/inventory")
        assert data == {}

    def test_localhost_on_other_port_is_rejected(self, live_server, sample_inventory):
        other = _port(live_server) + 1
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            _put(
                live_server,
                "/api/inventory",
                sample_inventory,
                headers={"Origin": f"http://localhost:{other}"},
            )
        assert exc_info.value.code == 403

    @pytest.mark.parametrize("host", ["127.0.0.1", "localhost"])
    def test_own_origin_is_accepted(self, live_server, sample_inventory, host):
        origin = f"http://{host}:{_port(live_server)}"
        resp = _put(
            live_server, "/api/inventory", sample_inventory, headers={"Origin": origin}
        )
        assert resp.status == 204
        status, data = _get(live_server, "/api/inventory")
        assert data == sample_inventory

    def test_json_content_type_with_charset_is_accepted(
        self, live_server, sample_inventory
    ):
        resp = _put(
            live_server,
            "/api/inventory",
            sample_inventory,
            headers={"Content-Type": "application/json; charset=utf-8"},
        )
        assert resp.status == 204

    @pytest.mark.parametrize(
        "content_type", [None, "text/plain", "application/x-www-form-urlencoded"]
    )
    @pytest.mark.parametrize("method", ["PUT", "POST"])
    def test_non_json_content_type_is_rejected(
        self, live_server, sample_inventory, content_type, method
    ):
        req = urllib.request.Request(
            f"{live_server}/api/inventory",
            data=json.dumps(sample_inventory).encode("utf-8"),
            method=method,
        )
        if content_type is not None:
            req.add_header("Content-Type", content_type)
        else:
            # urllib adds a form Content-Type by default; strip it entirely.
            req.unredirected_hdrs["Content-type"] = ""
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(req)
        assert exc_info.value.code == 415
        status, data = _get(live_server, "/api/inventory")
        assert data == {}
