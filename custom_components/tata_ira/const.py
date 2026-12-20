"""Constants for the Tata iRA integration."""
from datetime import timedelta

DOMAIN = "tata_ira"

# Runtime-provisioned API Gateway keys
AUTH_API_KEY = ""
X_API_KEY = ""

# Config entry keys
CONF_PHONE = "phone"
CONF_COUNTRY_CODE = "country_code"
CONF_DEVICE_ID = "device_id"
CONF_ACCESS_TOKEN = "access_token"
CONF_REFRESH_TOKEN = "refresh_token"
CONF_VIRTUAL_ID = "virtual_id"
CONF_VEHICLE_NAME = "vehicle_name"
CONF_REG = "registration"

DEFAULT_COUNTRY_CODE = "+91"
DEFAULT_SCAN_INTERVAL = timedelta(minutes=5)
APP_VERSION = "26.8.2"
CLIENT_ID = "TML-ANDROID-APP"
CLIENT_SECRET = ""
PVCX_HOST = "https://pvcx.api.tatamotors"

# Remote command types — exact strings confirmed from RCItem.smali in a decompile
# of the official app. Unreachable from the UI: see button.py / README for why.
CMD_LOCK = "LockVehicleCommand"
CMD_UNLOCK = "UnlockVehicleCommand"
CMD_HORN = "RemoteHonkCommand"
CMD_APPROACH_LIGHT = "RemoteApproachOnCommand"   # flash lights ("Approach")
CMD_HAZARD = "RemoteHazardCommandLampOn"
CMD_POSITION = "RemotePositionCommandLampOn"               # find-my-car: horn + lights

CMD_ENGINE_START = "RemoteEngineStartCommand"
CMD_ENGINE_STOP = "RemoteEngineStopCommand"

CONF_API_KEY = "api_key"
CONF_CLIENT_SECRET = "client_secret"
CONF_OTP = "otp"
