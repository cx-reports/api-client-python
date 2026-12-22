# Releases up to 0.0.5 installed the client as a top-level "v1" package. Remove in 1.0.0.
import warnings

from .client import CxReportClientV1

warnings.warn(
    "Importing from 'v1' is deprecated; use 'from cxreports_api_client import CxReportClientV1'.",
    DeprecationWarning,
    stacklevel=2,
)
