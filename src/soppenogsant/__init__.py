"""soppenogsant — a friendlier client for Norwegian species observation data.

Wraps the Artskart public API (artskart.artsdatabanken.no), which is where the
observations behind artsobservasjoner.no are published.
"""

from .client import ArtskartClient, ObservationFilter
from .models import Observation

__all__ = ["ArtskartClient", "ObservationFilter", "Observation", "__version__"]
__version__ = "0.1.0"
