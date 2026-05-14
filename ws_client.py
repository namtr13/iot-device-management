import json
import threading
from typing import Callable, Optional

from websocket import WebSocketApp
from utilities import DEFAULT_COMMANDS


class WebSocketManager:
    def __init__(
        self,
        logger,
        on_message: Optional[Callable[[str], None]] = None,
        on_status_change: Optional[Callable[[bool], None]] = None,
    ) -> None:
        self.logger = logger
        self.on_message = on_message
        self.on_status_change = on_status_change
        self.ws_app = None
        self.ws_thread = None
        self.connected = False
        self.handshake_acknowledged = False
        self.last_sent_action = None

    def connect(self, ws_url: str) -> None:
        if self.connected:
            self.logger.log("WebSocket is already connected.")
            return

        if not ws_url:
            self.logger.log("WebSocket URL is empty.")
            return

        self.logger.log(f"Connecting to WebSocket: {ws_url}")

        def run_ws() -> None:
            self.ws_app = WebSocketApp(
                ws_url,
                on_open=self._on_open,
                on_message=self._on_message,
                on_error=self._on_error,
                on_close=self._on_close,
            )
            try:
                self.ws_app.run_forever()
            except Exception as exc:
                self.logger.log(f"WebSocket run_forever exception: {exc}")

        self.ws_thread = threading.Thread(target=run_ws, daemon=True)
        self.ws_thread.start()

    def disconnect(self) -> None:
        if self.ws_app is None:
            self.logger.log("No active WebSocket connection.")
            return

        self.logger.log("Disconnecting WebSocket...")
        try:
            self.ws_app.close()
        except Exception as exc:
            self.logger.log(f"Disconnect error: {exc}")

    def send_json(self, payload: dict) -> None:
        if not self.connected or self.ws_app is None:
            self.logger.log("Cannot send via WebSocket: not connected.")
            return

        # Validate handshake message
        if payload.get("action") == "handshake":
            if not self._validate_handshake(payload):
                self.logger.log("Handshake validation failed. Not sending.")
                return

        try:
            raw_payload = json.dumps(payload)
            self.ws_app.send(raw_payload)
            self.logger.log(f"Sent WebSocket message: {raw_payload}")
            self.last_sent_action = payload.get("action")
        except Exception as exc:
            self.logger.log(f"WebSocket send error: {exc}")

    def _set_connected(self, value: bool) -> None:
        self.connected = value
        if self.on_status_change:
            self.on_status_change(value)

    def _on_open(self, _ws) -> None:
        self._set_connected(True)
        self.logger.log("WebSocket connected.")
        # Send handshake after connection
        handshake_cmd = next((cmd for cmd in DEFAULT_COMMANDS if cmd["name"] == "Handshake"), None)
        if handshake_cmd:
            self.send_json(handshake_cmd["payload"])
            self.handshake_acknowledged = False

    def _on_message(self, _ws, message: str) -> None:
        if self.last_sent_action == "handshake":
            self.handshake_acknowledged = True
            self.logger.log(f"Handshake response received: {message}")
            self.last_sent_action = None

        if self.on_message:
            self.on_message(message)
        else:
            self.logger.log(f"WebSocket received: {message}")

    def _on_error(self, _ws, error) -> None:
        self.logger.log(f"WebSocket error: {error}")

    def _validate_handshake(self, payload: dict) -> bool:
        required_keys = ["action", "clientCapabilities", "sessionMetadata", "authenticationContext"]
        for key in required_keys:
            if key not in payload:
                self.logger.log(f"Handshake missing required field: {key}")
                return False
        if not isinstance(payload["clientCapabilities"], list):
            self.logger.log("Handshake clientCapabilities must be a list")
            return False
        if not isinstance(payload["sessionMetadata"], dict):
            self.logger.log("Handshake sessionMetadata must be a dict")
            return False
        if not isinstance(payload["authenticationContext"], dict):
            self.logger.log("Handshake authenticationContext must be a dict")
            return False
        return True
