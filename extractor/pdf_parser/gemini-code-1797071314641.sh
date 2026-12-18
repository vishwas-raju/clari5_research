# Start Qdrant via Docker (recommended for production)
docker run -d -p 6333:6333 -v $(pwd)/qdrant_storage:/qdrant/storage qdrant/qdrant

# Install dependencies
pip install "docling>=2.15.0" "qdrant-client[fastembed]>=1.14.2" transformers