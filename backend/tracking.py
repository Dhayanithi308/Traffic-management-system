import numpy as np
import logging
from typing import List, Dict, Any
from ai.tracker import CentroidTracker

logger = logging.getLogger(__name__)

class TrackingService:
    """
    Tracking Service wrapper integrating vehicle detector results with persistent multi-object tracking.
    """
    def __init__(self):
        self.tracker = CentroidTracker()

    def update_tracks(self, detections: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Assigns persistent tracking IDs to detected vehicles.
        """
        return self.tracker.update(detections)
