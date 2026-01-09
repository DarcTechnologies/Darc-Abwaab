# yolo_inference.py

from ultralytics import YOLO
import numpy as np
from supervision import Detections


def _allow_ultralytics_checkpoint_load():
    """PyTorch 2.6+ defaults torch.load(weights_only=True) which can block Ultralytics models.

    We explicitly allowlist Ultralytics' DetectionModel so trusted local checkpoints load.
    """
    try:
        import torch
        # Ultralytics calls torch.load() without weights_only; PyTorch 2.6+ defaults weights_only=True.
        # For trusted local checkpoints, force weights_only=False to allow loading.
        if not getattr(torch, "_abwaab_ultralytics_load_patch", False):
            _orig_load = torch.load

            def _patched_load(*args, **kwargs):
                kwargs.setdefault("weights_only", False)
                return _orig_load(*args, **kwargs)

            torch.load = _patched_load  # type: ignore[assignment]
            torch._abwaab_ultralytics_load_patch = True  # type: ignore[attr-defined]

        try:
            from ultralytics.nn.tasks import DetectionModel
        except Exception:
            return
        try:
            # Newer PyTorch expects an explicit fully-qualified name.
            torch.serialization.add_safe_globals([(DetectionModel, "ultralytics.nn.tasks.DetectionModel")])
        except Exception:
            # Fallback for older variants
            try:
                torch.serialization.add_safe_globals([DetectionModel])
            except Exception:
                pass
    except Exception:
        pass


# ============================================================
# Helper: Interpolate y-value on boundary line segment
# ============================================================
def line_value_x(y, A, B):
    if B[1] == A[1]:  # horizontal line edge case
        return min(A[0], B[0])
    t = (y - A[1]) / (B[1] - A[1])
    return A[0] + t * (B[0] - A[0])


def line_value_y(x, A, B):
    if B[0] == A[0]:  
        return min(A[1], B[1])
    t = (x - A[0]) / (B[0] - A[0])
    return A[1] + t * (B[1] - A[1])

# ============================================================
# Check if player is above the curved boundary (ignore zone)
# Using P1 → P2 → P3 → P4 → P5 (left to right)
# ============================================================
def is_above_boundary(xc, y_bottom, P1, P2, P3, P4, P5):

    if xc <= P2[0]:
        boundary_y = line_value_y(xc, P1, P2)

    elif xc <= P3[0]:
        boundary_y = line_value_y(xc, P2, P3)

    elif xc <= P4[0]:
        boundary_y = line_value_y(xc, P3, P4)

    else: #consider P5
        boundary_y = line_value_y(xc, P4, P5)

    return y_bottom < boundary_y   # If above → ignore




class YOLOInference:
    def __init__(self, model_path,P0, P1, P2, P3, P4, P5, P6, device=None):  # no default here

        self.P0 = P0 #bottom left
        self.P1 = P1 #top left1
        self.P2 = P2 #top left2
        self.P3 = P3 #top mid
        self.P4 = P4 #top right2
        self.P5 = P5 #top right
        self.P6 = P6 #bottom right

        _allow_ultralytics_checkpoint_load()

        if device:
            self.device = device
        else:
            try:
                import torch
                self.device = 'cuda' if torch.cuda.is_available() else 'cpu'
            except Exception:
                self.device = 'cpu'

        print("self.device using: ", self.device)
        self.model = YOLO(model_path)

        

    def infer(self, frame):
        results = self.model.predict(source=frame, device=self.device, verbose=False, conf=0.35)

        # YOLOv8 returns a list of Results, one per image
        result = results[0]

        if result.boxes is None or result.boxes.shape[0] == 0:
            return Detections.empty()

        xyxy = result.boxes.xyxy.cpu().numpy()
        confidences = result.boxes.conf.cpu().numpy()
        class_ids = result.boxes.cls.cpu().numpy().astype(int)

        # class_ids = np.where(class_ids == 0, 1, np.where(class_ids == 1, 0, class_ids))

        # ============================================================
        # Apply boundary filtering
        # ============================================================
        filtered_xyxy = []
        filtered_conf = []
        filtered_cls = []

        for (x1, y1, x2, y2), conf, cid in zip(xyxy, confidences, class_ids):

            xc = (x1 + x2) / 2       # Player center X
            yc = (y1 + y2) / 2
            y_bottom = y2            # Use player's feet for filtering


            if cid == 0:
                # Left vertical boundary (P0-P1)
                left_line_x = line_value_x(yc, self.P0, self.P1)
                if x1 < left_line_x:
                    continue  # outside left boundary

                # Right vertical boundary (P5-P6)
                right_line_x = line_value_x(yc, self.P5, self.P6)
                if x2 > right_line_x:
                    continue  # outside right boundary

                # Curved top boundary (P1-P5)
                if is_above_boundary(xc, y_bottom,self.P1, self.P2, self.P3, self.P4, self.P5):
                    continue  # Ignore this detection


            filtered_xyxy.append([x1, y1, x2, y2])
            filtered_conf.append(conf)
            filtered_cls.append(cid)


        return Detections(
            xyxy=xyxy,
            confidence=confidences,
            class_id=class_ids
        )
