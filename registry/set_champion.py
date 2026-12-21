import sys, mlflow
from mlflow import MlflowClient

mlflow.set_tracking_uri("sqlite:///mlflow.db")
client = MlflowClient()

version = sys.argv[1]   # the version number you type after the script name
client.set_registered_model_alias("gold_5d", "champion", version)
print(f"champion -> gold_5d version {version}")