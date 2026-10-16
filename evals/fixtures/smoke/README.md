# Smoke fixtures (TEST)

Synthetic inputs for the model smoke checks (tasks 2.1 and 2.7) and the OCR route check (task
3.7). Everything here is fictional and marked TEST; no real person's data.

| File | What |
| --- | --- |
| `test-page.txt` | The fictional source text: a made-up housing allowance decision, marked TEST in Finnish and English. The line `Tarkistuskoodi: TEST-…` holds a random code a model can't guess from context (task 2.7); the smoke suite reads it from this file. |
| `test-page.png` | The same text rendered as a page image: US Letter, 1275 x 1650 px (150 px per inch), opaque white background. Used for the `raindeer-vision` and `raindeer-ocr` checks. |
| `ocr-embedded-image.pdf` | A TEST page with a heading, a paragraph and a drawn picture (task 3.7): hosted OCR on it shows whether LiteLLM forwards `include_image_base64: false`. Written once by `just record-ocr` with reportlab (`raindeer.evals.ocr.embedded_image_page`) when missing; regenerating changes the bytes and means re-recording `evals/fixtures/llm/intake/ocr/hosted/embedded-image.json`. |
| `test-page.pdf` | The intermediate PDF of the same render, kept for the informational `raindeer-ocr` PDF check (task 2.7). Its metadata holds the creation time and the macOS version, nothing else. |

## How the image and PDF were made

On macOS, with built-in tools only (no project dependency), from this directory:

```sh
cupsfilter -i text/plain -m application/pdf test-page.txt > /tmp/test-page.pdf
qlmanage -t -s 1650 -o /tmp /tmp/test-page.pdf
mv /tmp/test-page.pdf.png test-page.png
mv /tmp/test-page.pdf test-page.pdf
```

Not `sips -s format png` on the PDF: it renders a transparent background, which the vision model
saw as a black, empty page (task 2.1). Quick Look (`qlmanage`) renders onto opaque white.

`cupsfilter` and `qlmanage` exist only on macOS. Rendering again changes the bytes (fonts, OS
version, the PDF's creation time), which invalidates the recorded smoke cassettes that contain the
image or PDF (`evals/fixtures/llm/smoke/vision/`, `evals/fixtures/llm/smoke/ocr/`); change the
text only together with re-recording them.

Rendered last on 2026-10-05 (task 2.7), when the code line was added.
