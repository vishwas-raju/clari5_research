import hashlib
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from docling.chunking import HybridChunker
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions, TableFormerMode
from docling.document_converter import DocumentConverter, PdfFormatOption
from qdrant_client import QdrantClient, models

# --- Configuration ---
COLLECTION_NAME = "financial_compliance_corpus"
DENSE_MODEL = "BAAI/bge-small-en-v1.5"   # 384-dim fast local semantic embeddings
SPARSE_MODEL = "Qdrant/bm25"            # Local BM25 keyword & acronym matching
MAX_TOKENS = 512                        # Token limit aligned with BGE embedding window


class FinancialPDFPipeline:
    def __init__(self, qdrant_url: str = "http://localhost:6333"):
        # Initialize Qdrant client (use QdrantClient(path="./qdrant_local") if not using Docker)
        self.client = QdrantClient(url=qdrant_url)
        self._ensure_collection()

        # Configure Docling for high-accuracy financial table & layout extraction
        pipeline_options = PdfPipelineOptions()
        pipeline_options.do_ocr = False  # Set True only for scanned/image-only PDFs
        pipeline_options.do_table_structure = True
        pipeline_options.table_structure_options.mode = TableFormerMode.ACCURATE

        self.converter = DocumentConverter(
            format_options={
                InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)
            }
        )

        # HybridChunker respects headings, paragraphs, and table boundaries
        self.chunker = HybridChunker(
            tokenizer=DENSE_MODEL,
            max_tokens=MAX_TOKENS,
            merge_peers=True,
        )

    def _ensure_collection(self) -> None:
        """Creates a Qdrant collection configured for Dense + BM25 Sparse Hybrid Search."""
        if self.client.collection_exists(COLLECTION_NAME):
            return

        self.client.create_collection(
            collection_name=COLLECTION_NAME,
            vectors_config={
                "dense": models.VectorParams(
                    size=384,
                    distance=models.Distance.COSINE,
                )
            },
            sparse_vectors_config={
                "sparse": models.SparseVectorParams(
                    modifier=models.Modifier.IDF  # Required for accurate BM25 scoring
                )
            },
        )

        # Create payload indexes for fast metadata filtering (country, regulator, page)
        for field_name, field_type in [
            ("country_code", models.PayloadSchemaType.KEYWORD),
            ("regulator", models.PayloadSchemaType.KEYWORD),
            ("doc_hash", models.PayloadSchemaType.KEYWORD),
            ("page_numbers", models.PayloadSchemaType.INTEGER),
        ]:
            self.client.create_payload_index(
                collection_name=COLLECTION_NAME,
                field_name=field_name,
                field_schema=field_type,
            )

    @staticmethod
    def _compute_file_hash(file_path: Path) -> str:
        """SHA-256 hash to prevent re-indexing unchanged 100+ page documents."""
        hasher = hashlib.sha256()
        with open(file_path, "rb") as f:
            for block in iter(lambda: f.read(65536), b""):
                hasher.update(block)
        return hasher.hexdigest()

    def _is_already_indexed(self, doc_hash: str) -> bool:
        count = self.client.count(
            collection_name=COLLECTION_NAME,
            count_filter=models.Filter(
                must=[
                    models.FieldCondition(
                        key="doc_hash", match=models.MatchValue(value=doc_hash)
                    )
                ]
            ),
        ).count
        return count > 0

    @staticmethod
    def _extract_page_numbers(chunk) -> List[int]:
        """Extracts exact 1-based PDF page numbers from Docling provenance metadata."""
        pages = set()
        if getattr(chunk.meta, "doc_items", None):
            for item in chunk.meta.doc_items:
                if getattr(item, "prov", None):
                    for prov in item.prov:
                        if getattr(prov, "page_no", None) is not None:
                            pages.add(prov.page_no)
        return sorted(pages) if pages else [1]

    def ingest_pdf(
        self,
        pdf_path: str,
        country_code: str,
        regulator: str,
        publish_date: str,
        source_url: str = "",
        batch_size: int = 32,
    ) -> int:
        """Parses a large PDF with Docling and upserts chunks + page metadata into Qdrant."""
        path = Path(pdf_path)
        doc_hash = self._compute_file_hash(path)

        if self._is_already_indexed(doc_hash):
            print(f"[SKIP] {path.name} is already indexed (SHA-256: {doc_hash[:12]}...).")
            return 0

        print(f"[PARSING] Converting {path.name} with Docling...")
        conv_result = self.converter.convert(str(path))
        doc = conv_result.document

        points_batch: List[models.PointStruct] = []
        total_chunks = 0

        for idx, chunk in enumerate(self.chunker.chunk(dl_doc=doc)):
            # Contextualized text prepends section headings so isolated chunks retain context
            enriched_text = self.chunker.contextualize(chunk=chunk)
            page_numbers = self._extract_page_numbers(chunk)
            headings = getattr(chunk.meta, "headings", []) or []

            # Deterministic UUID based on file hash + chunk index for idempotent upserts
            point_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{doc_hash}_{idx}"))

            payload = {
                "text": enriched_text,
                "raw_text": chunk.text,
                "file_name": path.name,
                "doc_hash": doc_hash,
                "country_code": country_code.upper(),
                "regulator": regulator.upper(),
                "publish_date": publish_date,
                "source_url": source_url,
                "page_numbers": page_numbers,
                "primary_page": page_numbers[0],
                "section_headings": headings,
            }

            # Qdrant automatically computes Dense + BM25 Sparse vectors locally via FastEmbed
            points_batch.append(
                models.PointStruct(
                    id=point_id,
                    vector={
                        "dense": models.Document(text=enriched_text, model=DENSE_MODEL),
                        "sparse": models.Document(text=enriched_text, model=SPARSE_MODEL),
                    },
                    payload=payload,
                )
            )

            if len(points_batch) >= batch_size:
                self.client.upsert(collection_name=COLLECTION_NAME, points=points_batch)
                total_chunks += len(points_batch)
                points_batch.clear()

        if points_batch:
            self.client.upsert(collection_name=COLLECTION_NAME, points=points_batch)
            total_chunks += len(points_batch)

        print(f"[DONE] Indexed {total_chunks} chunks from {path.name}.")
        return total_chunks

    def hybrid_search(
        self,
        query: str,
        country_code: Optional[str] = None,
        regulator: Optional[str] = None,
        limit: int = 6,
    ) -> List[Dict[str, Any]]:
        """Executes Dense + Sparse BM25 prefetch merged via Reciprocal Rank Fusion (RRF)."""
        filter_conditions = []
        if country_code:
            filter_conditions.append(
                models.FieldCondition(
                    key="country_code",
                    match=models.MatchValue(value=country_code.upper()),
                )
            )
        if regulator:
            filter_conditions.append(
                models.FieldCondition(
                    key="regulator",
                    match=models.MatchValue(value=regulator.upper()),
                )
            )

        query_filter = models.Filter(must=filter_conditions) if filter_conditions else None

        response = self.client.query_points(
            collection_name=COLLECTION_NAME,
            prefetch=[
                models.Prefetch(
                    query=models.Document(text=query, model=DENSE_MODEL),
                    using="dense",
                    filter=query_filter,
                    limit=limit * 3,
                ),
                models.Prefetch(
                    query=models.Document(text=query, model=SPARSE_MODEL),
                    using="sparse",
                    filter=query_filter,
                    limit=limit * 3,
                ),
            ],
            query=models.FusionQuery(fusion=models.Fusion.RRF),
            limit=limit,
            with_payload=True,
        )

        results = []
        for point in response.points:
            p = point.payload
            results.append(
                {
                    "score": round(point.score, 4),
                    "file_name": p["file_name"],
                    "pages": p["page_numbers"],
                    "section": " > ".join(p["section_headings"]),
                    "regulator": p["regulator"],
                    "country": p["country_code"],
                    "text": p["text"],
                }
            )
        return results


# --- Example Usage ---
if __name__ == "__main__":
    pipeline = FinancialPDFPipeline(qdrant_url="http://localhost:6333")

    # 1. Ingest a 100+ page regulatory document (e.g., RBI Master Direction on Fraud Risk Management)
    pipeline.ingest_pdf(
        pdf_path="./docs/RBI_Master_Direction_Fraud_Risk_Management_2024.pdf",
        country_code="IN",
        regulator="RBI",
        publish_date="2024-07-15",
        source_url="https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx",
    )

    # 2. Query combining exact regulatory acronyms (BM25) + conceptual fraud terms (Dense)
    hits = pipeline.hybrid_search(
        query="Early Warning Signals EWS red flagged accounts timeline reporting CRILC",
        country_code="IN",
        regulator="RBI",
        limit=5,
    )

    for i, hit in enumerate(hits, 1):
        print(f"\n--- Result {i} (RRF Score: {hit['score']}) ---")
        print(f"Source: {hit['file_name']} | Pages: {hit['pages']} | Section: {hit['section']}")
        print(f"Excerpt:\n{hit['text'][:450]}...")