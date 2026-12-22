"""Find the locker unit closest to a classroom, one request at a time.

A single guardian books for a single pupil, so the closest free compartment is enough;
batch assignment of many orders at once would need a global matching instead.
"""

from .locker_candidate import LockerCandidate
from .locker_proximity import LockerProximity
from .map_point import MapPoint
from .proximity_cost import ProximityCost
from .suggestion import Suggestion

__all__ = ["LockerCandidate", "LockerProximity", "MapPoint", "ProximityCost", "Suggestion"]
