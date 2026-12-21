import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

from common import MODEL_NAME, TRACKING_URI
import mlflow
from mlflow import MlflowClient

mlflow.set_tracking_uri(TRACKING_URI)
client = MlflowClient()

version = sys.argv[1]   # the version number you type after the script name
client.set_registered_model_alias(MODEL_NAME, "champion", version)
print(f"champion -> {MODEL_NAME} version {version}")