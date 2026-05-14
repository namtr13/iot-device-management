import json
import os

CONFIG_FILE = "config.json"

DEFAULT_CONFIG = {
    "clientId": "demo-client",
    "token": "demo-token",
    "version": "1.0"
}

def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, 'r') as f:
            return json.load(f)
    return DEFAULT_CONFIG.copy()

def save_config(config):
    with open(CONFIG_FILE, 'w') as f:
        json.dump(config, f, indent=2)

config = load_config()