import cv2
import numpy as np

class BallKalmanFilter:
    def __init__(self):
        # Kalman filter with 4 dynamic params (x, y, dx, dy) and 2 measured (x, y)
        self.kalman = cv2.KalmanFilter(4, 2)

        self.kalman.measurementMatrix = np.array([[1, 0, 0, 0],
                                                  [0, 1, 0, 0]], np.float32)

        self.kalman.transitionMatrix = np.array([[1, 0, 1, 0],
                                                 [0, 1, 0, 1],
                                                 [0, 0, 1, 0],
                                                 [0, 0, 0, 1]], np.float32)

        self.kalman.processNoiseCov = np.eye(4, dtype=np.float32) * 0.03
        self.kalman.measurementNoiseCov = np.eye(2, dtype=np.float32) * 1

        self.last_prediction = None
        self.no_detection_frames = 0

    def update(self, detection_xy=None):
        if detection_xy is not None:
            # Reset counter and correct with detection
            self.no_detection_frames = 0
            measured = np.array([[np.float32(detection_xy[0])],
                                 [np.float32(detection_xy[1])]])
            self.kalman.correct(measured)
        else:
            self.no_detection_frames += 1

        prediction = self.kalman.predict()
        self.last_prediction = prediction[:2].reshape(-1)
        return self.last_prediction, self.no_detection_frames
