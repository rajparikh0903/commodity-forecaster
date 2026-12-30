"""The ensemble price model and the volatility model behind the price range.

The ensemble runs next to LightGBM ("shadow"): its forecasts are saved and scored,
but LightGBM stays the main forecast.
"""
import mlflow.sklearn
import numpy as np
from mlflow import MlflowClient
from mlflow.exceptions import MlflowException
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import ExtraTreesRegressor, VotingRegressor
from sklearn.linear_model import RidgeCV
from sklearn.neighbors import KNeighborsRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

# our own scikit-learn models; MLflow asks us to name the types it does not know
TRUSTED_TYPES = ["sklearn.metrics._dist_metrics.EuclideanDistance64",
                 "sklearn.neighbors._kd_tree.KDTree",
                 "sklearn.tree._tree.Tree", "sklearn.utils._bunch.Bunch"]


def extra_trees():
    return ExtraTreesRegressor(200, min_samples_leaf=50, max_features=0.6, random_state=0)


def neighbours():
    return make_pipeline(StandardScaler(), KNeighborsRegressor(150))


def make_price_model():
    """Predicts the 5-day move: Extra Trees, kNN and half the average move, one third each."""
    return VotingRegressor(
        [("extra_trees", extra_trees()), ("neighbours", neighbours()),
         ("average_move", DummyRegressor()),
         ("no_move", DummyRegressor(strategy="constant", constant=0.0))],
        weights=[2, 2, 1, 1])


def make_volatility_model():
    """Predicts the log of how much the price will jump around over the next 5 days."""
    ridge = make_pipeline(StandardScaler(), RidgeCV(np.logspace(0, 5, 20)))
    return VotingRegressor([("ridge", ridge), ("extra_trees", extra_trees()),
                            ("neighbours", neighbours())])


def champion_version(name):
    """The version in use, or None if this model was never trained."""
    try:
        return MlflowClient().get_model_version_by_alias(name, "champion")
    except MlflowException as e:
        if e.error_code in ("RESOURCE_DOES_NOT_EXIST", "INVALID_PARAMETER_VALUE"):
            return None
        raise


def save_model(model, name, tags):
    info = mlflow.sklearn.log_model(model, name=name, registered_model_name=name,
                                    skops_trusted_types=TRUSTED_TYPES)
    client, version = MlflowClient(), info.registered_model_version
    for key, value in tags.items():
        client.set_model_version_tag(name, version, key, value)
    client.set_registered_model_alias(name, "champion", version)
    return version


def load_model(name):
    return mlflow.sklearn.load_model(f"models:/{name}@champion")


def range_width(errors, volatility, level):
    """Half-width of the range, as a share of the price.

    errors: past forecast errors, each divided by the volatility predicted that day.
    The width is wide enough to have held for `level` of them.
    """
    return float(np.quantile(errors, level) * volatility)
