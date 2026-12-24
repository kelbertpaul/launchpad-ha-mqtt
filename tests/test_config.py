import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from launchpad_bridge.config import (
    ConfigError,
    MqttSettings,
    MqttUnavailable,
    load_mqtt,
    load_settings,
)


def test_defaults(tmp_path):
    settings = load_settings({"DATA_DIR": str(tmp_path)})
    assert settings.topic_prefix == "launchpad_x"
    assert settings.discovery_prefix == "homeassistant"
    assert settings.aftertouch is False and settings.midi_port == "" and settings.rotation == 0


def test_options_then_environment(tmp_path):
    options = {"topic_prefix": "/salon/pad/", "aftertouch": True, "log_level": "debug"}
    options["rotation"] = "90"
    (tmp_path / "options.json").write_text(json.dumps(options))
    env = {"DATA_DIR": str(tmp_path)}
    settings = load_settings(env)
    assert (settings.topic_prefix, settings.aftertouch) == ("salon/pad", True)
    assert settings.rotation == 90
    assert load_settings(env | {"ROTATION": "270"}).rotation == 270
    settings = load_settings(env | {"TOPIC_PREFIX": "bureau", "AFTERTOUCH": "false"})
    assert (settings.topic_prefix, settings.aftertouch) == ("bureau", False)
    assert settings.log_level == "debug"


@pytest.mark.parametrize(
    "env", [{"TOPIC_PREFIX": "a/#"}, {"LOG_LEVEL": "bavard"}, {"ROTATION": "45"}]
)
def test_invalid_settings(tmp_path, env):
    with pytest.raises(ConfigError):
        load_settings({"DATA_DIR": str(tmp_path)} | env)


def test_mqtt_from_environment():
    settings = load_mqtt({"MQTT_HOST": "broker", "MQTT_USERNAME": "u", "MQTT_PASSWORD": "secret"})
    assert settings == MqttSettings("broker", 1883, "u", "secret")
    assert "secret" not in repr(settings)
    assert load_mqtt({"MQTT_HOST": "broker", "MQTT_TLS": "true"}).port == 8883
    with pytest.raises(ConfigError):
        load_mqtt({})


@pytest.fixture
def supervisor():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.server.token = self.headers["Authorization"]
            status, body = self.server.answer
            self.send_response(status)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.url = f"http://127.0.0.1:{server.server_port}/services/mqtt"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def test_mqtt_from_supervisor(supervisor):
    data = {
        "addon": "core_mosquitto",
        "host": "core-mosquitto",
        "port": 1883,
        "ssl": False,
        "protocol": "3.1.1",
        "username": "addons",
        "password": "secret",
    }
    expected = MqttSettings("core-mosquitto", 1883, "addons", "secret")
    supervisor.answer = 200, {"result": "ok", "data": data}
    assert load_mqtt({"SUPERVISOR_TOKEN": "jeton"}, supervisor.url) == expected
    assert supervisor.token == "Bearer jeton"
    supervisor.answer = 200, data  # sans emballage
    assert load_mqtt({"SUPERVISOR_TOKEN": "jeton"}, supervisor.url) == expected


def test_supervisor_without_broker(supervisor):
    supervisor.answer = 400, {"result": "error", "message": "Service not enabled"}
    with pytest.raises(MqttUnavailable, match="Mosquitto"):
        load_mqtt({"SUPERVISOR_TOKEN": "jeton"}, supervisor.url)
    supervisor.answer = 200, {"result": "ok", "data": {}}
    with pytest.raises(MqttUnavailable):
        load_mqtt({"SUPERVISOR_TOKEN": "jeton"}, supervisor.url)
    with pytest.raises(MqttUnavailable):
        load_mqtt({"SUPERVISOR_TOKEN": "jeton"}, "http://127.0.0.1:9/")


@pytest.mark.parametrize("app", ["launchpad_x", "launchpad_x_visuels"])
def test_translations_cover_every_option(app):
    yaml = pytest.importorskip("yaml")
    folder = Path(__file__).parent.parent / app
    options = set(yaml.safe_load((folder / "config.yaml").read_text())["schema"])
    for file in (folder / "translations").glob("*.yaml"):
        assert set(yaml.safe_load(file.read_text())["configuration"]) == options, file.name
