import os

# Settings come from environment variables in Kubernetes;
# the defaults keep the scripts working locally as before.
MONGO_URI = os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27017")

CURRENT_DATABASE = os.environ.get("CURRENT_DATABASE", "current")
RETAINER_DATABASE = os.environ.get("RETAINER_DATABASE", "retainer")

COLLECTION_NAME = os.environ.get("COLLECTION_NAME", "geobit")

DOCUMENTS_PER_BATCH = int(os.environ.get("DOCUMENTS_PER_BATCH", "50000"))
BATCHES = int(os.environ.get("BATCHES", "40"))

SLEEP_SECONDS = float(os.environ.get("SLEEP_SECONDS", "0"))
