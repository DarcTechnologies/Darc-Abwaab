import sys
import os
from pathlib import Path

# Add project root to path
sys.path.append(str(Path(__file__).parent.parent))

try:
    from app.core.config import settings
    print("Config loaded successfully")
    print(f"GCS Bucket: {settings.gcs_bucket_name}")
    
    from app.core.storage import storage_client
    print("Storage client module imported")
    
    if storage_client.client:
        print("Storage client initialized (connected)")
    else:
        print("Storage client initialized (no connection - expected if no creds)")
        
    from app.routers import matches
    print("Matches router imported")
    
    print("Verification successful!")
except Exception as e:
    print(f"Verification failed: {e}")
    import traceback
    traceback.print_exc()
