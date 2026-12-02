# MTG Arena OCR Scanner

A small Python project that captures the visible card names in an MTG Arena
reveal window, reads them with OCR, looks them up using the Scryfall API, and
prints a combined card list.

Made specifically for Standard in MTGA, checks against the Scryfall's API for Standard legal cards
and expects 4 cards to be the maximum amount possible.

This project was created as a learning project for working with screen
capture, OCR, image processing, keyboard shortcuts, and web APIs.

> This is an unofficial personal project. It is not affiliated with Wizards of
> the Coast, MTG Arena, Untapped, or Scryfall.

## What it does

The scanner is designed for situations where MTG Arena temporarily displays
multiple cards, such as an opponent's revealed cards, graveyard, or another
scrollable card list.

It can:

- Find the visible `MTGA.exe` window automatically.
- Capture the correct monitor even when Arena is on another monitor.
- Scale the capture region for different Arena client resolutions.
- Read several angled and partially overlapping card names separately.
- Straighten each selected card-name region before OCR.
- Search Standard-legal cards through Scryfall first.
- Fall back to Scryfall autocomplete when the Standard search fails.
- Ask for confirmation when autocomplete produces uncertain results.
- Scan multiple scroll positions and remove overlapping cards.
- Print a combined card list at the end of the scan.
- Limit normal cards to four copies while allowing any number of basic lands.

## How the process works

The general workflow is:

```text
MTG Arena window
        ↓
Screen capture of the configured region
        ↓
Perspective-corrected card-name crops
        ↓
Tesseract OCR
        ↓
Scryfall Standard search
        ↓
Scryfall autocomplete fallback, if needed
        ↓
Duplicate-overlap removal
        ↓
Final card list
```

## Requirements

This version is intended for Windows because it detects the `MTGA.exe` window
and uses Windows keyboard hooks.

You will need:

- Python 3.10 or newer
- MTG Arena
- Tesseract OCR for Windows
- A Scryfall API connection through the internet

Install the Python packages with PowerShell:

```powershell
python -m pip install mss opencv-python keyboard numpy psutil pytesseract requests pywin32
```

If `tesseract.exe` is not available through your PATH, edit this section in
the Python file:

```python
# pytesseract.pytesseract.tesseract_cmd = (
#     r"C:\Program Files\Tesseract-OCR\tesseract.exe"
# )
```

Remove the `#` characters and adjust the path if Tesseract was installed in a
different folder.

## Installation

1. Download `mtga_ocr_scanner_updated.py`.
2. Put it in a project folder, for example:

   ```text
   MTGA OCR Scanner/
   └── mtga_ocr_scanner_updated.py
   ```

3. Install the requirements listed above.
4. Start MTG Arena.
5. Open the card reveal window or other card list that you want to scan.
6. Run the scanner:

   ```powershell
   python .\mtga_ocr_scanner_updated.py
   ```

## Keyboard controls

| Key | Action |
| --- | --- |
| `F8` | Start or reset the current scan session |
| `F9` | Capture the current Arena region and scan it |
| `F10` | Print the final combined card list |
| `Esc` | Close the scanner |

Typical usage:

1. Press `F8` before beginning a new card list.
2. Press `F9` to scan the currently visible cards.
3. Scroll the card list in Arena.
4. Press `F9` again.
5. Repeat until the list has been scanned.
6. Press `F10` to print the final result.

## Configuring the capture region

The capture region is configured near the top of the Python file:

```python
REFERENCE_REGION = {
    "left": 420,
    "top": 250,
    "width": 1020,
    "height": 140,
}
```

These values are relative to the MTG Arena client area at the reference
resolution:

```python
REFERENCE_WIDTH = 1920
REFERENCE_HEIGHT = 1080
```

The script detects the current Arena window position and resolution, then
converts the reference region to the correct location on the active monitor.

When `F9` is pressed, the script saves:

```text
debug_capture.png
```

This image shows exactly what the scanner captured. Use it to check whether
the card-name bars are inside the region.

## Configuring the card-name crops

Because cards in Arena can be angled and overlap one another, the scanner uses
quadrilateral polygons rather than one large OCR area:

```python
CARD_NAME_POLYGONS = [
    [[21, 116], [130, 89], [134, 110], [29, 138]],
    # Additional card-name polygons...
]
```

Each polygon represents one card-name bar in `debug_capture.png`. The first
polygon is crop 0, which is intended for the leftmost card.

The scanner also saves individual crops for inspection:

```text
debug_live_name_crop_0.png
debug_live_name_crop_1.png
debug_live_name_crop_2.png
...
```

If a crop is empty or reads the wrong part of a card, adjust that polygon. The
four points should surround the card's name bar in clockwise order. A separate
region-selection helper can be used to make this easier.

## Scryfall matching

The scanner uses two lookup stages:

1. It searches for a Standard-legal card using the OCR text.
2. If that does not produce a usable result, it tries Scryfall autocomplete.

Autocomplete results are confirmed in the terminal. For example:

```text
Suggested: Sephiroth, Fallen Hero
Is 'Sephiroth, Fallen Hero' correct? [Y/n]:
```

Press `Enter`, `y`, or `yes` to accept the suggestion. Press `n` to try the
next suggestion.

The settings are near the top of the file:

```python
STANDARD_ONLY = True
CONFIRM_AUTOCOMPLETE = True
```

Set `CONFIRM_AUTOCOMPLETE` to `False` if you want the scanner to accept the
best autocomplete result automatically.

## Scrolling and duplicate handling

Arena normally keeps some cards visible when the list is scrolled. For
example, one capture might contain:

```text
A B C D E F G
```

and the next capture might contain:

```text
D E F G H I J
```

The scanner recognizes that `D E F G` are the end of the previous capture and
the beginning of the new capture, so it only adds:

```text
H I J
```

This works best when cards are recognized in the same left-to-right order on
each capture.

## Output example

At the end of the session, pressing `F10` produces output similar to:

```text
========== FINAL CARD LIST ==========
4x Concealed Courtyard
1x Infestation Sage
1x Raise the Past
2x Sephiroth, Fallen Hero
2x Snarling Gorehound
1x Swamp
2x Syr Vondam, Sunstar Exemplar
1x The Sackville-Bagginses
1x Tolls of War
1x Vengeful Bloodwitch
2x Voice of Victory
=====================================
```

## Troubleshooting

### `MTGA.exe window was not found`

Make sure MTG Arena is running. The scanner searches for the process name
`MTGA.exe`.

### The debug image is in the wrong place

Check `REFERENCE_REGION`. The coordinates are relative to the Arena client
window, not the entire desktop. The script prints the final capture position
when `F9` is pressed.

### OCR reads card rules instead of names

The capture region or one of the polygons is too low on the cards. Move the
polygon upward so it surrounds only the card-name bar.

### Crop 0 is empty

The first polygon does not match the leftmost card's visible name bar. Adjust
the first entry in `CARD_NAME_POLYGONS` using `debug_capture.png` and the
corresponding `debug_live_name_crop_0.png`.

### The wrong autocomplete card is selected

Leave `CONFIRM_AUTOCOMPLETE = True` and reject incorrect suggestions with `n`.
The scanner will continue through the returned candidates.

### The same cards are counted twice

Make sure the cards are being recognized in the same left-to-right order on
each scroll. The overlap removal depends on that ordering.

## Known limitations

- OCR can still fail when a name is mostly hidden or heavily angled.
- The capture region and polygons must be adjusted for the Arena layout.
- Significant interface changes in MTG Arena may require new coordinates.
- Autocomplete confirmation currently pauses the terminal while waiting for
  input.
- The overlap logic assumes cards remain in consistent left-to-right order.
- Scryfall results and Standard legality can change over time.
- This project does not read MTG Arena game files or modify the game client.

## Possible future improvements

- Add a graphical polygon-selection tool directly to the scanner.
- Replace terminal confirmation with a small Windows dialog.
- Add a visual overlay showing recognized cards.
- Save scan results to a deck-list text file or CSV.
- Improve OCR with card-name templates and additional preprocessing.
- Add automated tests for OCR cleanup, matching, and scroll overlap removal.

## License

No license has been selected for this project yet. Add a license file before
redistributing the code if you want other people to have explicit permission
to use, modify, and share it.
