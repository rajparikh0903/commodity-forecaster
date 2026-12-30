import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

from commodities import arguments
from common import TRACKING_URI
import mlflow
from mlflow import MlflowClient

parser = arguments("Choose the model version that makes the forecasts.")
parser.add_argument("version")
args = parser.parse_args()
name, version = args.commodity.model_name, args.version

mlflow.set_tracking_uri(TRACKING_URI)
client = MlflowClient()

client.set_registered_model_alias(name, "champion", version)
print(f"champion -> {name} version {version}")