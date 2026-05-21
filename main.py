import os
import csv
import logging
from dataclasses import dataclass
from datetime import datetime

import pdfplumber

def check_ocr_status_advanced(pdf_path, ocr_indicators=None):
    if ocr_indicators is None:
        ocr_indicators = ['glyph', 'adobe blank']

    def is_likely_ocr_font(fontname):
        if not fontname:
            return False
        fontname_lower = fontname.lower()
        return any(indicator in fontname_lower for indicator in ocr_indicators)

    try:
        with pdfplumber.open(pdf_path) as pdf:
            statuses = set()
            for page in pdf.pages:
                text = page.extract_text()
                images = page.images
                chars = page.chars
                is_ocr_text = any(is_likely_ocr_font(char.get("fontname", "")) for char in chars)
                logging.info("Page %d: is_ocr_text=%s, has_images=%s, has_text=%s", page.page_number, is_ocr_text, bool(images), bool(text))
                
                if is_ocr_text:
                    statuses.add("ocr'd")
                elif images and text:
                    statuses.add("likely ocr'd")
                elif images and not text:
                    statuses.add("image-only (not ocr'd)")
                elif text and not images:
                    statuses.add("native text")
                else:
                    statuses.add("blank or vector-only")

                # If we have a clear status and the document is long, we can stop early to save time
                if len(statuses) == 1 and len(pdf.pages) > 10:
                    break

            return ", ".join(sorted(statuses)) if statuses else "unknown"
    except Exception as e:
        logging.error("Error processing PDF %s: %s", pdf_path, str(e))
        return "error"
    
def check_ocr_status_basic(pdf_path):
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            text = page.extract_text()
            images = page.images
            # OCR'd: has both images AND text on same page
            if images and text:
                return "likely OCR'd"
            elif images and not text:
                return "image-only (not OCR'd)"
            elif text and not images:
                return "native text (no OCR needed)"
            else:
                return "blank or vector-only"

@dataclass
class DocumentResult:
    file_name: str
    file_path: str
    extension: str
    size_mb: float
    ocr_result: str

def setup_logging(log_path: str):
    os.makedirs(log_path, exist_ok=True)  # Ensure the directory exists
    start_time = datetime.now()
    log_filename = f"{start_time.strftime('%Y-%m-%d_%H-%M-%S')}_OCR-Scanner.log"
    log_path = os.path.join(log_path, log_filename)

    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[logging.FileHandler(log_path), logging.StreamHandler()],
        force=True
    )

def load_config(file_path='appsettings.json'):
    import json
    with open(file_path, 'r') as f:
        config = json.load(f)
    return config

def process_all_target_files(target_path: str, mode: str = 'basic', ocr_indicators=None):
    res = []
    if not os.path.exists(target_path):
        logging.error("Target path does not exist - %s.", target_path)
        return

    for root, dirs, files in os.walk(target_path):
        for file in files:
            file_name, extension = os.path.splitext(file)
            file_path = os.path.join(root, file)
            logging.info("Processing file: %s", file_path)

            # Step 1: If the file is not a PDF, skip it
            if not file.lower().endswith('.pdf'):
                logging.info("Skipping non-PDF file: %s", file_path)
                continue

            # Step 2: Use OCR to check the status of the PDF
            if mode == 'basic':
                ocr_result = check_ocr_status_basic(file_path)
            else:
                ocr_result = check_ocr_status_advanced(file_path, ocr_indicators=ocr_indicators)
            logging.info("OCR result for %s: %s", file_path, ocr_result)

            # Step 3: Collect the results
            size_mb = os.path.getsize(file_path) / (1024 * 1024)
            res.append(DocumentResult(
                file_name=file_name,
                file_path=file_path,
                extension=extension,
                size_mb=size_mb,
                ocr_result=ocr_result
            ))
    return res

def generate_report(results, report_path):
    try:
        with open(report_path, 'w', newline='') as csvfile:
            fieldnames = ['file_name', 'file_path', 'extension', 'size_mb', 'ocr_result']
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)

            writer.writeheader()
            for result in results:
                writer.writerow({
                    'file_name': result.file_name,
                    'file_path': result.file_path,
                    'extension': result.extension,
                    'size_mb': result.size_mb,
                    'ocr_result': result.ocr_result
                })
    except Exception as e:
        logging.error("Error generating report: %s", str(e))
        return False
    return True

def main():
    config = load_config()
    log_path = config.get('log_path', 'logs')
    target_path = config.get('target_path', None)
    output_path = config.get('output_path', None)
    mode = config.get('mode', 'basic')
    ocr_indicators = config.get('ocr_indicators', None)
    if mode == 'advanced' and not ocr_indicators:
        logging.warning("Advanced mode selected but no OCR indicators provided in config - using defaults: ['glyph', 'adobe blank']")
        ocr_indicators = ['glyph', 'adobe blank']

    setup_logging(log_path)
    logging.info(f"OCR Scanner started in '{mode}' mode. OCR Indicators: {ocr_indicators if mode == 'advanced' else 'N/A (basic mode)'}")
    if not target_path or not output_path:
        logging.error("Target path or output path does not exist - please review the configuration file")
        return
    
    results = process_all_target_files(target_path, mode=mode, ocr_indicators=ocr_indicators)
    if not results:
        logging.warning("No PDF files processed - check the target path and ensure it contains PDF files.")
        return

    report_result = generate_report(results, output_path)
    if report_result:
        logging.info("Report generated successfully.")
    else:
        logging.error("Report generation failed.")

    logging.info("OCR Scanner finished.")

if __name__ == "__main__":
    main()