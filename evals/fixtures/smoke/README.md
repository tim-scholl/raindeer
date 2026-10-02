# Smoke fixtures (TEST)

Synthetic inputs for the model smoke checks (tasks 2.1 and 2.6). Everything here is fictional and
marked TEST; no real person's data.

| File | What |
| --- | --- |
| `test-page.txt` | The fictional source text: a made-up housing allowance decision, marked TEST in Finnish and English. |
| `test-page.png` | The same text rendered as a page image: US Letter, 1275 x 1650 px (150 px per inch), opaque white background. Used for the `raindeer-vision` and `raindeer-ocr` checks. |

## How the image was made

On macOS, with built-in tools only (no project dependency), from this directory:

```sh
cupsfilter -i text/plain -m application/pdf test-page.txt > /tmp/test-page.pdf
qlmanage -t -s 1650 -o /tmp /tmp/test-page.pdf
mv /tmp/test-page.pdf.png test-page.png
```

Not `sips -s format png` on the PDF: it renders a transparent background, which the vision model
saw as a black, empty page (task 2.1). Quick Look (`qlmanage`) renders onto opaque white.

`cupsfilter` and `qlmanage` exist only on macOS. Rendering again may change the bytes (fonts, OS
version), which invalidates recorded fixtures that contain the image; change the text only
together with re-recording them.
