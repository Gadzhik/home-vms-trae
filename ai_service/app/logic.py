import numpy as np
from shapely.geometry import Point, Polygon
from collections import defaultdict, deque
import time

class Track:
    def __init__(self, track_id, box, class_id):
        self.id = track_id
        self.box = box # [x1, y1, x2, y2]
        self.class_id = class_id
        self.history = deque(maxlen=30) # Store center points
        self.history.append(self.center)
        self.start_time = time.time()
        self.hits = 1
        self.age = 0
        self.time_since_update = 0
        self.state = "active" # active, lost
        self.zones_entered = set()

    @property
    def center(self):
        return ((self.box[0] + self.box[2]) / 2, (self.box[1] + self.box[3]) / 2)

    def update(self, box):
        self.box = box
        self.history.append(self.center)
        self.hits += 1
        self.time_since_update = 0

    def predict(self):
        self.age += 1
        self.time_since_update += 1
        return self.box

    def is_running(self, fps=1.0):
        if len(self.history) < 2:
            return False
        # Simple speed estimation: distance between last few points
        # Normalized coordinates assumed? No, pixel coordinates usually.
        # Let's assume normalized for simplicity or handle pixel logic outside.
        # If pixels:
        p1 = self.history[-1]
        p2 = self.history[-2]
        dist = np.sqrt((p1[0]-p2[0])**2 + (p1[1]-p2[1])**2)
        # Threshold depends on resolution. Assuming 640x360.
        # 10% of width per second?
        # If FPS is 1, dist is pixels per second.
        # 640 width -> running might be > 100 px/sec
        return dist > 50 # Tuning needed

class SimpleTracker:
    def __init__(self, max_age=5, iou_thresh=0.3):
        self.tracks = []
        self.frame_count = 0
        self.max_age = max_age
        self.iou_thresh = iou_thresh
        self.next_id = 1

    def update(self, detections):
        """
        detections: list of [x1, y1, x2, y2, score, class_id]
        """
        self.frame_count += 1
        
        # Predict (No-op for simple IoU tracker, but placeholder for Kalman)
        for t in self.tracks:
            t.predict()

        # Match
        matched, unmatched_dets, unmatched_tracks = self.associate(self.tracks, detections)

        # Update matched
        for t_idx, d_idx in matched:
            self.tracks[t_idx].update(detections[d_idx][:4])

        # Create new
        for d_idx in unmatched_dets:
            self.tracks.append(Track(self.next_id, detections[d_idx][:4], int(detections[d_idx][5])))
            self.next_id += 1

        # Remove dead
        self.tracks = [t for t in self.tracks if t.time_since_update < self.max_age]
        
        return self.tracks

    def associate(self, tracks, detections):
        if len(tracks) == 0:
            return [], list(range(len(detections))), []
        
        iou_matrix = np.zeros((len(tracks), len(detections)), dtype=np.float32)
        for t, trk in enumerate(tracks):
            for d, det in enumerate(detections):
                iou_matrix[t, d] = self.iou(trk.box, det[:4])

        matched = []
        unmatched_tracks = set(range(len(tracks)))
        unmatched_dets = set(range(len(detections)))

        if min(iou_matrix.shape) > 0:
            # Simple greedy matching
            # In production use scipy.optimize.linear_sum_assignment (Hungarian)
            # But we want minimal deps
            while True:
                if iou_matrix.max() < self.iou_thresh:
                    break
                ind = np.unravel_index(np.argmax(iou_matrix, axis=None), iou_matrix.shape)
                t, d = ind
                if t in unmatched_tracks and d in unmatched_dets:
                    matched.append((t, d))
                    unmatched_tracks.remove(t)
                    unmatched_dets.remove(d)
                    iou_matrix[t, :] = -1 # Suppress
                    iou_matrix[:, d] = -1

        return matched, list(unmatched_dets), list(unmatched_tracks)

    def iou(self, box1, box2):
        x1 = max(box1[0], box2[0])
        y1 = max(box1[1], box2[1])
        x2 = min(box1[2], box2[2])
        y2 = min(box1[3], box2[3])
        
        inter_area = max(0, x2 - x1) * max(0, y2 - y1)
        box1_area = (box1[2] - box1[0]) * (box1[3] - box1[1])
        box2_area = (box2[2] - box2[0]) * (box2[3] - box2[1])
        
        return inter_area / float(box1_area + box2_area - inter_area + 1e-6)

class ZoneMonitor:
    def __init__(self, zones_config):
        """
        zones_config: list of dict {'id': 1, 'name': 'Yard', 'polygon': [[0,0], [1,0]...], 'type': 'intrusion'}
        """
        self.zones = []
        for z in zones_config:
            self.zones.append({
                'id': z['id'],
                'name': z['name'],
                'poly': Polygon(z['polygon']),
                'type': z['type']
            })

    def check(self, track):
        events = []
        center_point = Point(track.center)
        
        for z in self.zones:
            if z['poly'].contains(center_point):
                if z['id'] not in track.zones_entered:
                    track.zones_entered.add(z['id'])
                    events.append({
                        "type": "zone_enter",
                        "zone_id": z['id'],
                        "zone_name": z['name'],
                        "track_id": track.id
                    })
                    
                    if z['type'] == 'intrusion':
                        events.append({
                            "type": "intrusion",
                            "zone_id": z['id'],
                            "zone_name": z['name'],
                            "track_id": track.id
                        })
                
                # Loitering check
                if z['type'] == 'loitering':
                    time_in_zone = time.time() - track.start_time # Approximation
                    if time_in_zone > 10: # 10 seconds threshold
                        # Only trigger once per track? Or periodically?
                        # For simplicity, trigger if exactly roughly 10s (allow debounce logic in backend)
                        pass 

        return events
