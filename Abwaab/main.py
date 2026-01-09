# main.py

import os
from yolo_inference import YOLOInference
from video_utils import process_video
from utils.kalman_filter import BallKalmanFilter


INPUT_VIDEO_FOLDER = 'input_videos'
OUTPUT_VIDEO_FOLDER = 'output_videos'
MODEL_PATH = 'models/best_2025_12_08.pt'
# MODEL_PATH = 'models/best.pt'
P0 = (1,513)
P1 = (587,140)
P2 = (842,100)
P3 = (1136,80)
P4 = (1440,100)
P5 = (1674,135)
P6 = (2285, 520)

def run_single(input_path: str, output_folder: str = OUTPUT_VIDEO_FOLDER,
               model_path: str = MODEL_PATH, device: str = 'cpu'):
    """Process a single video file with configured points and model.
    Designed for backend trigger usage.
    """
    os.makedirs(output_folder, exist_ok=True)
    model = YOLOInference(model_path=model_path, P0=P0, P1=P1, P2=P2, P3=P3, P4=P4, P5=P5, P6=P6, device=device)
    file_name = os.path.basename(input_path)
    output_path = os.path.join(output_folder, f"Inferenced_{file_name}")
    print(f"[INFO] Processing (single): {file_name}")
    process_video(input_path=input_path, output_path=output_path, inference_model=model, output_folder=output_folder)


def main():
    # Create output directory if it doesn't exist
    os.makedirs(OUTPUT_VIDEO_FOLDER, exist_ok=True)

    # Load YOLOv8 model
    model = YOLOInference(model_path=MODEL_PATH, P0=P0, P1=P1, P2=P2, P3=P3, P4=P4, P5=P5, P6=P6, device='cpu')

    # Process each video in the input folder
    for file_name in os.listdir(INPUT_VIDEO_FOLDER):
        if not file_name.lower().endswith(('.mp4', '.avi', '.mov', '.mkv')):
            continue

        input_path = os.path.join(INPUT_VIDEO_FOLDER, file_name)
        output_path = os.path.join(OUTPUT_VIDEO_FOLDER, f"Inferenced_{file_name}")

        print(f"[INFO] Processing: {file_name}")
        process_video(input_path=input_path, output_path=output_path, inference_model=model, output_folder=OUTPUT_VIDEO_FOLDER)


if __name__ == "__main__":
    main()
