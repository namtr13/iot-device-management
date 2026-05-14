import json
import os

import pytest

import config as config_module
from utilities import DEFAULT_COMMANDS
from ws_client import WebSocketManager


class DummyLogger:
    def __init__(self):
        self.messages = []

    def log(self, message: str) -> None:
        self.messages.append(message)


class DummyWSApp:
    def __init__(self):
        self.sent = []

    def send(self, payload):
        self.sent.append(payload)

    def close(self):
        pass


def test_default_commands_contains_handshake():
    handshake_cmd = next((cmd for cmd in DEFAULT_COMMANDS if cmd["name"] == "Handshake"), None)
    assert handshake_cmd is not None

    payload = handshake_cmd["payload"]
    assert payload["action"] == "handshake"
    assert payload["clientCapabilities"] == ["websocket", "json"]
    assert isinstance(payload["sessionMetadata"], dict)
    assert "clientId" in payload["sessionMetadata"]
    assert "version" in payload["sessionMetadata"]
    assert isinstance(payload["authenticationContext"], dict)
    assert "token" in payload["authenticationContext"]


def test_config_load_defaults_when_missing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    config_path = tmp_path / config_module.CONFIG_FILE
    if config_path.exists():
        config_path.unlink()

    loaded = config_module.load_config()
    assert loaded == config_module.DEFAULT_CONFIG
    assert loaded is not config_module.DEFAULT_CONFIG


def test_config_save_and_load(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    expected = {
        "clientId": "test-client",
        "token": "test-token",
        "version": "2.0",
    }
    config_module.save_config(expected)

    config_path = tmp_path / config_module.CONFIG_FILE
    assert config_path.exists()

    reloaded = config_module.load_config()
    assert reloaded == expected


def test_on_open_sends_handshake():
    logger = DummyLogger()
    manager = WebSocketManager(logger)
    manager.ws_app = DummyWSApp()

    manager._on_open(None)

    assert manager.connected is True
    assert any("WebSocket connected." in msg for msg in logger.messages)
    assert manager.ws_app.sent, "Handshake should be sent on open"

    sent_payload = json.loads(manager.ws_app.sent[0])
    assert sent_payload["action"] == "handshake"
    assert sent_payload["clientCapabilities"] == ["websocket", "json"]
    assert isinstance(sent_payload["sessionMetadata"], dict)
    assert isinstance(sent_payload["authenticationContext"], dict)


def test_validate_handshake_accepts_valid_payload():
    logger = DummyLogger()
    manager = WebSocketManager(logger)

    valid_payload = {
        "action": "handshake",
        "clientCapabilities": ["websocket", "json"],
        "sessionMetadata": {"clientId": "demo-client", "version": "1.0"},
        "authenticationContext": {"token": "demo-token"},
    }

    assert manager._validate_handshake(valid_payload) is True
    assert logger.messages == []


@pytest.mark.parametrize(
    "payload, expected_substring",
    [
        (
            {"clientCapabilities": ["websocket", "json"], "sessionMetadata": {}, "authenticationContext": {}},
            "Handshake missing required field: action",
        ),
        (
            {"action": "handshake", "clientCapabilities": "websocket", "sessionMetadata": {}, "authenticationContext": {}},
            "Handshake clientCapabilities must be a list",
        ),
        (
            {"action": "handshake", "clientCapabilities": [], "sessionMetadata": "bad", "authenticationContext": {}},
            "Handshake sessionMetadata must be a dict",
        ),
        (
            {"action": "handshake", "clientCapabilities": [], "sessionMetadata": {}, "authenticationContext": "bad"},
            "Handshake authenticationContext must be a dict",
        ),
    ],
)
def test_validate_handshake_rejects_invalid_payloads(payload, expected_substring):
    logger = DummyLogger()
    manager = WebSocketManager(logger)

    assert manager._validate_handshake(payload) is False
    assert any(expected_substring in message for message in logger.messages)


def test_send_json_rejects_malformed_handshake():
    logger = DummyLogger()
    manager = WebSocketManager(logger)
    manager.connected = True
    manager.ws_app = DummyWSApp()

    malformed_payload = {
        "action": "handshake",
        "clientCapabilities": "websocket",
        "sessionMetadata": {"clientId": "demo-client", "version": "1.0"},
        "authenticationContext": {"token": "demo-token"},
    }

    manager.send_json(malformed_payload)

    assert manager.ws_app.sent == []
    assert any("Handshake validation failed. Not sending." in message for message in logger.messages)


def test_send_json_rejects_when_not_connected():
    logger = DummyLogger()
    manager = WebSocketManager(logger)

    manager.send_json({"action": "ping"})

    assert any("Cannot send via WebSocket: not connected." in message for message in logger.messages)


def test_full_handshake_flow_logs_response():
    received = []

    def on_message(message: str) -> None:
        received.append(message)

    logger = DummyLogger()
    manager = WebSocketManager(logger, on_message=on_message)
    manager.ws_app = DummyWSApp()

    manager._on_open(None)
    assert manager.ws_app.sent
    assert any("WebSocket connected." in msg for msg in logger.messages)

    manager._on_message(None, '{"status":"ok","message":"handshake accepted"}')
    assert received == ['{"status":"ok","message":"handshake accepted"}']


def test_initial_state():
    logger = DummyLogger()
    manager = WebSocketManager(logger)
    assert manager.handshake_acknowledged is False
    assert manager.last_sent_action is None


def test_send_json_sets_last_sent_action():
    logger = DummyLogger()
    manager = WebSocketManager(logger)
    manager.connected = True
    manager.ws_app = DummyWSApp()

    manager.send_json({"action": "ping"})
    assert manager.last_sent_action == "ping"

    manager.send_json({"action": "handshake", "clientCapabilities": ["websocket"], "sessionMetadata": {}, "authenticationContext": {}})
    assert manager.last_sent_action == "handshake"


def test_on_open_resets_handshake_acknowledged():
    logger = DummyLogger()
    manager = WebSocketManager(logger)
    manager.handshake_acknowledged = True  # Simulate previous state
    manager.ws_app = DummyWSApp()

    manager._on_open(None)
    assert manager.handshake_acknowledged is False


def test_on_message_updates_state_for_handshake():
    logger = DummyLogger()
    manager = WebSocketManager(logger)
    manager.last_sent_action = "handshake"

    manager._on_message(None, '{"status":"ok"}')
    assert manager.handshake_acknowledged is True
    assert manager.last_sent_action is None
    assert any("Handshake response received: {\"status\":\"ok\"}" in msg for msg in logger.messages)


def test_on_message_does_not_update_state_for_non_handshake():
    logger = DummyLogger()
    manager = WebSocketManager(logger)
    manager.last_sent_action = "ping"
    manager.handshake_acknowledged = False

    manager._on_message(None, '{"status":"ok"}')
    assert manager.handshake_acknowledged is False
    assert manager.last_sent_action == "ping"  # Not reset
    assert not any("Handshake response received" in msg for msg in logger.messages)


def test_on_message_calls_on_message_callback():
    received = []
    def on_message(message: str) -> None:
        received.append(message)

    logger = DummyLogger()
    manager = WebSocketManager(logger, on_message=on_message)
    manager.last_sent_action = "ping"

    manager._on_message(None, '{"status":"ok"}')
    assert received == ['{"status":"ok"}']


def test_on_message_logs_when_no_callback():
    logger = DummyLogger()
    manager = WebSocketManager(logger)
    manager.last_sent_action = "ping"

    manager._on_message(None, '{"status":"ok"}')
    assert any("WebSocket received: {\"status\":\"ok\"}" in msg for msg in logger.messages)


def test_multiple_sends_updates_last_sent_action():
    logger = DummyLogger()
    manager = WebSocketManager(logger)
    manager.connected = True
    manager.ws_app = DummyWSApp()

    manager.send_json({"action": "ping"})
    assert manager.last_sent_action == "ping"

    manager.send_json({"action": "status"})
    assert manager.last_sent_action == "status"


def test_full_handshake_flow_with_state():
    logger = DummyLogger()
    manager = WebSocketManager(logger)
    manager.ws_app = DummyWSApp()

    # Initial state
    assert manager.handshake_acknowledged is False
    assert manager.last_sent_action is None

    # On open
    manager._on_open(None)
    assert manager.handshake_acknowledged is False
    assert manager.last_sent_action == "handshake"

    # Receive handshake response
    manager._on_message(None, '{"status":"ok"}')
    assert manager.handshake_acknowledged is True
    assert manager.last_sent_action is None
