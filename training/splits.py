"""Date splits for evaluating the model on days it has not seen."""
from common import HORIZON


def train_before(df, cutoff):
    """Rows whose target was already known before the cutoff.

    A target needs the close HORIZON trading days later, so the last HORIZON rows
    before the cutoff have answers from the test period. df needs one row per
    trading day, in date order.
    """
    return df[df["date"] < cutoff].iloc[:-HORIZON]
