import datetime
import logging
import os
from typing import Optional
from google.cloud import storage
from app.core.config import settings

logger = logging.getLogger(__name__)

class StorageClient:
    def __init__(self):
        self.client: Optional[storage.Client] = None
        self.bucket_name = settings.gcs_bucket_name
        self._initialize_client()

    def _initialize_client(self):
        try:
            # If google_application_credentials is set in config, it might be used by the lib automatically
            # if env var is set. Otherwise we can explicitly pass it if needed, but standard 
            # practice is to let google.cloud.storage find it via env var GOOGLE_APPLICATION_CREDENTIALS.
            self.client = storage.Client()
            logger.info(f"GCS Storage Client initialized for bucket: {self.bucket_name}")
        except Exception as e:
            logger.warning(f"Could not initialize GCS Client: {e}. Signed URLs will not work.")
            self.client = None

    def generate_signed_url(self, blob_name: str, expiration_minutes: int = 240) -> Optional[str]:
        """
        Generates a v4 signed URL for a blob.
        """
        if not self.client:
            logger.error("GCS Client not initialized")
            return None

        try:
            bucket = self.client.bucket(self.bucket_name)
            blob = bucket.blob(blob_name)

            url = blob.generate_signed_url(
                version="v4",
                expiration=datetime.timedelta(minutes=expiration_minutes),
                method="GET",
            )
            return url
        except Exception as e:
            logger.error(f"Failed to generate signed URL for {blob_name}: {e}")
            return None

    def download_blob(self, blob_name: str, destination_file_path: str) -> bool:
        """
        Downloads a blob from the bucket to a local file path.
        Returns True if successful, False otherwise.
        """
        if not self.client:
            logger.error("GCS Client not initialized")
            return False

        try:
            bucket = self.client.bucket(self.bucket_name)
            blob = bucket.blob(blob_name)
            
            # Ensure parent directories exist
            os.makedirs(os.path.dirname(destination_file_path), exist_ok=True)
            
            logger.info(f"Downloading blob '{blob_name}' to '{destination_file_path}'...")
            blob.download_to_filename(destination_file_path)
            logger.info(f"Successfully downloaded '{blob_name}' to '{destination_file_path}'.")
            return True
        except Exception as e:
            logger.error(f"Failed to download blob '{blob_name}': {e}")
            return False

storage_client = StorageClient()