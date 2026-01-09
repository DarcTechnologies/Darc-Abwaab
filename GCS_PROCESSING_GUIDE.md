# GCS Video Processing Guide

This guide explains how to use the automated GCS-to-VM video processing workflow.

## Overview

When the `/process/start` API is called with a `match_id`, the backend automatically:
1.  Resolves the `match_id` to a GCS path.
2.  Downloads the video from your GCS bucket (`abwab-storage`) to the VM.
3.  Triggers the AI model (`Abwaab/main.py`) using the local path.

## Video Naming & GCS Structure

Based on the current implementation, videos should be stored in your bucket using the following convention:

*   **Location:** Inside a folder named `matches/`
*   **Filename:** `{match_id}.mp4`
*   **Example:** If your `match_id` is `1234`, the file in GCS should be:
    `gs://abwab-storage/matches/1234.mp4`

> [!NOTE]
> The `match_id` is expected to be a UUID. If you use a simple string like `1234`, ensure the filename matches exactly (including the `.mp4` extension).

## How to Test

### 1. Upload Video to GCS
Upload your video to the `matches/` folder in your bucket.

### 2. Trigger Processing
Use the following `curl` command to start the process:

```bash
curl -X POST "http://localhost:8000/process/start" \
     -H "x-api-key: YOUR_API_KEY" \
     -F "match_id=YOUR_MATCH_ID"
```

### 3. Monitor Progress
Check the status of the job using the `job_id` returned from the previous step:

```bash
curl "http://localhost:8000/process/status/{job_id}" \
     -H "x-api-key: YOUR_API_KEY"
```

### Status Flow
*   `queued`: Job is waiting in line.
*   `downloading`: The backend is fetching the video from your GCS bucket.
*   `running`: The video has been saved locally, and the Model is now processing it.
*   `completed`: Processing is finished!

## Under the Hood
*   **Download Location:** Videos are saved to `Abwaab/input_videos/gcs_{match_id}.mp4`.
*   **Model Input:** The model receives the absolute path to this local file.
*   **Private Connection:** No public links are used; the connection uses your Service Account credentials securely.
