from pathlib import Path
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling_core.types.doc import ImageRefMode, TableItem, PictureItem

source = r"C:\Projects\Clari5\test_report.pdf"
opts = PdfPipelineOptions(
    do_table_structure=True,
    generate_page_images=True,  # required for page, table and picture crops
    generate_picture_images=True,
    images_scale=2.0,
    do_ocr=False,
    do_code_enrichment=False,
    do_formula_enrichment=False,
    do_picture_classification=False,
    do_picture_description=False,
    do_chart_extraction=False,
    document_timeout=300,
)
converter = DocumentConverter(
    format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)}
)
doc = converter.convert(source).document
out = Path(r"C:\Projects\Clari5\out"); out.mkdir(exist_ok=True)

stem = Path(source).stem

# Text exports (pictures saved as image files and linked)
doc.save_as_markdown(out / f"{stem}.md", image_mode=ImageRefMode.REFERENCED, artifacts_dir=Path("images"))
doc.save_as_html(out / f"{stem}.html", image_mode=ImageRefMode.REFERENCED)
doc.save_as_json(out / f"{stem}.json")

# Page images
for no, page in doc.pages.items():
    page.image.pil_image.save(out / f"{stem}_page_{no}.png")

# Individual tables and pictures
t = p = 0
for item, _level in doc.iterate_items():
    if isinstance(item, TableItem):
        t += 1
        img = item.get_image(doc)
        if img is not None:
            img.save(out / f"{stem}_table_{t}.png")
        else:
            print(f"table {t}: no image available")
        item.export_to_dataframe(doc).to_csv(out / f"{stem}_table_{t}.csv", index=False)
    elif isinstance(item, PictureItem):
        p += 1
        img = item.get_image(doc)
        if img is not None:
            img.save(out / f"{stem}_picture_{p}.png")
        else:
            print(f"picture {p}: no image available")

print("Saved to", out.resolve())
