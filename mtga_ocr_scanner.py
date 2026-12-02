"""
MTG Arena OCR Scanner

Hotkeys:
    F8  - Start/reset a scan session
    F9  - Capture the configured Arena region and scan it
    F10 - End the session and print the combined card list
    ESC - Quit

The capture region is measured relative to the MTGA.exe client window and is
scaled when Arena is running at a different resolution or on another monitor.
"""

from collections import Counter
from difflib import SequenceMatcher
import ctypes
import re
import threading
import cv2
import keyboard
import mss
import numpy as np
import psutil
import pytesseract
import requests
import win32gui
import win32process

http = requests.Session()

http.headers.update({
    "User-Agent": "MTGA-OCR-Scanner/1.0 personal-project",
    "Accept": "application/json"
})




# Helps Windows return coordinates that match MSS's physical screen pixels,
# especially when Windows display scaling differs between monitors.
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    ctypes.windll.user32.SetProcessDPIAware()


# -----------------------------------------------------------------------------
# Configuration
# -----------------------------------------------------------------------------

# Measure this region using a reference Arena client size. The example values
# are placeholders and should be adjusted after you test your Arena layout.
REFERENCE_WIDTH = 1920
REFERENCE_HEIGHT = 1080

REFERENCE_REGION = {
    "left": 420,
    "top": 250,
    "width": 1020,
    "height": 140,
}

CARD_NAME_POLYGONS = [
    [[21, 116], [130, 89], [134, 110], [29, 138]],
    [[148, 87], [258, 67], [260, 89], [153, 108]],
    [[304, 57], [393, 51], [392, 70], [304, 77]],
    [[414, 30], [529, 30], [528, 52], [414, 51]],
    [[554, 29], [671, 40], [667, 60], [551, 49]],
    [[698, 29], [813, 50], [804, 73], [693, 48]],
    [[845, 30], [1010, 77], [1001, 100], [839, 50]],
]


# Uncomment and edit this only if Tesseract is not available through PATH.
# pytesseract.pytesseract.tesseract_cmd = (
#     r"C:\Program Files\Tesseract-OCR\tesseract.exe"
# )

BASIC_LANDS = {
    "Mountain",
    "Island",
    "Forest",
    "Plains",
    "Swamp",
}

MAX_NORMAL_COPIES = 4

STANDARD_ONLY = True

# -----------------------------------------------------------------------------
# State
# -----------------------------------------------------------------------------

scan_active = False
card_counts = Counter()
last_capture_names = []
capture_lock = threading.Lock()
api_cache = {}
http = requests.Session()

http.headers.update({
    "User-Agent": "MTGA-OCR-Scanner/1.0 personal-project",
    "Accept": "application/json"
})


# -----------------------------------------------------------------------------
# MTGA window and capture region
# -----------------------------------------------------------------------------

def find_mtga_window():
    """Return the visible window owned by MTGA.exe, or None."""
    matches = []

    def inspect_window(hwnd, unused):
        if not win32gui.IsWindowVisible(hwnd):
            return

        try:
            _, process_id = win32process.GetWindowThreadProcessId(hwnd)
            process_name = psutil.Process(process_id).name().lower()
        except psutil.Error:
            return

        if process_name == "mtga.exe":
            matches.append(hwnd)

    win32gui.EnumWindows(inspect_window, None)

    return matches[0] if matches else None

def rotate_bound(image, angle):
    height, width = image.shape[:2]
    center = (width // 2, height // 2)

    matrix = cv2.getRotationMatrix2D(
        center,
        angle,
        1.0
    )

    cos = abs(matrix[0, 0])
    sin = abs(matrix[0, 1])

    new_width = int((height * sin) + (width * cos))
    new_height = int((height * cos) + (width * sin))

    matrix[0, 2] += (new_width / 2) - center[0]
    matrix[1, 2] += (new_height / 2) - center[1]

    return cv2.warpAffine(
        image,
        matrix,
        (new_width, new_height),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(25, 25, 25)
    )

    cos = abs(matrix[0, 0])
    sin = abs(matrix[0, 1])

    new_width = int((height * sin) + (width * cos))
    new_height = int((height * cos) + (width * sin))

    matrix[0, 2] += (new_width / 2) - center[0]
    matrix[1, 2] += (new_height / 2) - center[1]

    return cv2.warpAffine(
        image,
        matrix,
        (new_width, new_height),
        borderMode=cv2.BORDER_REPLICATE
    )

def order_points(points):
    """ Arrange points as: top-left, top-right, bottom-right, bottom-left """
    points = np.array(points, dtype=np.float32)

    sums = points.sum(axis=1)
    differences = np.diff(points, axis=1).reshape(-1)

    top_left = points[np.argmin(sums)]
    bottom_right = points[np.argmax(sums)]
    top_right = points[np.argmin(differences)]
    bottom_left = points[np.argmax(differences)]

    return np.array(
        [top_left, top_right, bottom_right, bottom_left],
        dtype=np.float32
    )


def perspective_crop(frame, points):
    """
    Straighten a selected card-name polygon from the live screenshot.
    """
    ordered = order_points(points)

    top_left, top_right, bottom_right, bottom_left = ordered

    width_top = np.linalg.norm(top_right - top_left)
    width_bottom = np.linalg.norm(bottom_right - bottom_left)

    height_left = np.linalg.norm(bottom_left - top_left)
    height_right = np.linalg.norm(bottom_right - top_right)

    width = max(1, int(round(max(width_top, width_bottom))))
    height = max(1, int(round(max(height_left, height_right))))

    destination = np.array(
        [
            [0, 0],
            [width - 1, 0],
            [width - 1, height - 1],
            [0, height - 1],
        ],
        dtype=np.float32
    )

    matrix = cv2.getPerspectiveTransform(
        ordered,
        destination
    )

    return cv2.warpPerspective(
        frame,
        matrix,
        (width, height),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(25, 25, 25)
    )

def get_mtga_capture_region():
    """Convert the reference region into current screen coordinates."""
    hwnd = find_mtga_window()

    if hwnd is None:
        print("MTGA.exe window was not found. Is Arena running?")
        return None

    # Get the current Arena client-area dimensions.
    _, _, current_width, current_height = win32gui.GetClientRect(hwnd)

    if current_width <= 0 or current_height <= 0:
        print("Could not determine the current Arena window size.")
        return None

    scale_x = current_width / REFERENCE_WIDTH
    scale_y = current_height / REFERENCE_HEIGHT

    # Convert Arena client coordinates to virtual-desktop coordinates.
    arena_x, arena_y = win32gui.ClientToScreen(hwnd, (0, 0))

    region = {
        "left": arena_x + round(REFERENCE_REGION["left"] * scale_x),
        "top": arena_y + round(REFERENCE_REGION["top"] * scale_y),
        "width": round(REFERENCE_REGION["width"] * scale_x),
        "height": round(REFERENCE_REGION["height"] * scale_y),
    }

    # Avoid trying to capture outside the current Arena client area.
    if (
        REFERENCE_REGION["left"] + REFERENCE_REGION["width"]
        > REFERENCE_WIDTH
        or REFERENCE_REGION["top"] + REFERENCE_REGION["height"]
        > REFERENCE_HEIGHT
    ):
        print("The configured reference region is outside the reference window.")
        return None

    print(
        f"Arena client: {current_width}x{current_height} | "
        f"capture: {region}"
    )

    return region


# -----------------------------------------------------------------------------
# OCR and card-name matching
# -----------------------------------------------------------------------------

def preprocess_image(frame):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

    enlarged = cv2.resize(
        gray,
        None,
        fx=3,
        fy=3,
        interpolation=cv2.INTER_CUBIC
    )

    return enlarged


def read_text_from_frame(frame):
    """
    Perspective-crop and OCR each card-name region separately.
    """

    all_lines = []

    current_height, current_width = frame.shape[:2]

    # Scale polygon coordinates if Arena is running at another resolution.
    scale_x = current_width / REFERENCE_REGION["width"]
    scale_y = current_height / REFERENCE_REGION["height"]

    for index, polygon in enumerate(CARD_NAME_POLYGONS):

        scaled_polygon = [
            [
                round(point[0] * scale_x),
                round(point[1] * scale_y)
            ]
            for point in polygon
        ]

        crop = perspective_crop(
            frame,
            scaled_polygon
        )

        # Save each live crop for inspection.
        cv2.imwrite(
            f"debug_live_name_crop_{index}.png",
            crop
        )

        processed = preprocess_image(crop)

        text = pytesseract.image_to_string(
            processed,
            config="--psm 7"
        )

        print(f"Crop {index} OCR: {text.strip()}")

        for line in text.splitlines():
            line = line.strip()

            if len(line) >= 3:
                all_lines.append(line)

    return all_lines


def clean_ocr_text(text):
    """Remove common OCR noise before sending text to Scryfall."""

    text = text.replace("|", "I")
    text = text.replace("‘", "'")
    text = text.replace("’", "'")

    # Remove unwanted punctuation at the beginning/end,
    # while preserving apostrophes inside names such as "Baeloth's".
    text = re.sub(r"^[^A-Za-z0-9]+", "", text)
    text = re.sub(r"[^A-Za-z0-9]+$", "", text)

    # Preserve useful card-name punctuation.
    text = re.sub(r"[^A-Za-z0-9,'’'\- ]", "", text)
    text = re.sub(r"\s+", " ", text)

    return text.strip()

def lookup_card_name(ocr_text):
    """
    Resolve OCR text using only the complete query or the query
    with one final character removed.
    """

    query = clean_ocr_text(ocr_text)

    if len(query) < 4:
        return None

    cache_key = query.lower()

    if cache_key in api_cache:
        return api_cache[cache_key]

    # Only allow one-character trimming.
    query_variants = [query]

    if len(query) > 4:
        query_variants.append(query[:-1])

    def normalize(value):
        return re.sub(
            r"[^a-z0-9]",
            "",
            value.lower()
        )

    best_match = None
    best_score = 0.0

    for search_query in query_variants:
        print("Trying Scryfall query:", repr(search_query))
        try:
            suggestions = []

            if STANDARD_ONLY:
                # Try Standard-legal search first.
                search_string = (
                    f'legal:standard name:"{search_query}"'
                )

                response = http.get(
                    "https://api.scryfall.com/cards/search",
                    params={
                        "q": search_string,
                        "unique": "cards"
                    },
                    timeout=3
                )

                if response.status_code not in (400, 404):
                    response.raise_for_status()

                    suggestions = [
                        card["name"]
                        for card in response.json().get("data", [])
                    ]

            # If the Standard search returned nothing, try autocomplete.
            if not suggestions:
                print(
                    f"Standard search found nothing for "
                    f"{search_query!r}; trying autocomplete"
                )

                response = http.get(
                    "https://api.scryfall.com/cards/autocomplete",
                    params={"q": search_query},
                    timeout=3
                )

                if response.status_code not in (400, 404):
                    response.raise_for_status()
                    suggestions = response.json().get("data", [])
            else:
                # Global autocomplete fallback.
                response = http.get(
                    "https://api.scryfall.com/cards/autocomplete",
                    params={"q": search_query},
                    timeout=3
                )

                if response.status_code in (400, 404):
                    continue

                response.raise_for_status()
                suggestions = response.json().get("data", [])

            if not suggestions:
                continue

            normalized_query = normalize(search_query)

            for suggestion in suggestions:
                normalized_suggestion = normalize(suggestion)

                # Require the candidate to begin with the OCR text.
                # This prevents "Syr Vondam, Su" from becoming
                # "Syr Vondam, the Lucent".
                if not normalized_suggestion.startswith(
                    normalized_query
                ):
                    continue

                score = SequenceMatcher(
                    None,
                    normalized_query,
                    normalized_suggestion
                ).ratio()

                if score > best_score:
                    best_score = score
                    best_match = suggestion

            if best_match is not None:
                break

        except requests.RequestException as error:
            print(
                f"Scryfall lookup failed for "
                f"{search_query!r}: {error}"
            )

    # Require a reasonably strong match.
    if best_score < 0.60:
        best_match = None

    if best_match:
        print(
            f"Resolved {ocr_text!r} "
            f"as {best_match!r} "
            f"(score {best_score:.2f})"
        )

    api_cache[cache_key] = best_match
    return best_match

    def normalize(value):
        return re.sub(
            r"[^a-z0-9]",
            "",
            value.lower()
        )

    normalized_query = normalize(query)

    best_match = None
    best_score = 0.0

    for suggestion in suggestions:
        normalized_suggestion = normalize(suggestion)

        score = SequenceMatcher(
            None,
            normalized_query,
            normalized_suggestion
        ).ratio()

        # Reward OCR text matching the beginning of the card name.
        if normalized_suggestion.startswith(normalized_query):
            score += 0.25

        if score > best_score:
            best_score = score
            best_match = suggestion

    # Reject weak guesses instead of accepting an unrelated card.
    if best_score < 0.65:
        best_match = None

    api_cache[cache_key] = best_match

    return best_match

# -----------------------------------------------------------------------------
# Session processing
# -----------------------------------------------------------------------------

def add_card(card_name):
    """Add a card, limiting normal cards to four copies."""
    if card_name in BASIC_LANDS:
        card_counts[card_name] += 1
    elif card_counts[card_name] < MAX_NORMAL_COPIES:
        card_counts[card_name] += 1


def process_capture(frame):
    """OCR one screenshot and add recognized card names to the session."""
    global last_capture_names

    raw_lines = read_text_from_frame(frame)

    raw_lines = read_text_from_frame(frame)

    print("\nRaw OCR lines:")
    for line in raw_lines:
        print(f"  {line}")
    print()

    recognized_names = []

    for line in raw_lines:
        card_name = lookup_card_name(line)

        if card_name is not None:
            recognized_names.append(card_name)

    # Avoid adding the same complete capture twice if F9 is accidentally
    # pressed without scrolling or changing the Arena display.
    if recognized_names == last_capture_names:
        print("This capture is identical to the previous capture.")
        return

    last_capture_names = recognized_names

    for card_name in recognized_names:
        add_card(card_name)

    print(
        f"Capture complete. Recognized "
        f"{len(recognized_names)} possible card name(s)."
    )


# -----------------------------------------------------------------------------
# Hotkeys
# -----------------------------------------------------------------------------

def start_session():
    global scan_active
    global last_capture_names

    card_counts.clear()
    last_capture_names = []
    scan_active = True

    print("\nScan session started/reset.")
    print("F9 = capture | F10 = print final list | Esc = quit\n")


def capture_region():
    if not scan_active:
        print("No active session. Press F8 first.")
        return

    if not capture_lock.acquire(blocking=False):
        print("A capture is already being processed.")
        return

    try:
        region = get_mtga_capture_region()

        if region is None:
            return

        with mss.MSS() as screen:
            screenshot = screen.grab(region)

        frame = np.array(screenshot)
        frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)

        # Save exactly what the OCR program is seeing
        saved = cv2.imwrite("debug_capture.png", frame)

        if saved:
            print("Saved debug_capture.png")
        else:
            print("Could not save debug_capture.png")

        process_capture(frame)

    finally:
        capture_lock.release()

def finish_session():
    global scan_active

    if not scan_active:
        print("No active scan session.")
        return

    scan_active = False

    print("\n========== FINAL CARD LIST ==========")

    if not card_counts:
        print("No cards were recognized.")
    else:
        for card_name in sorted(card_counts):
            print(f"{card_counts[card_name]}x {card_name}")

    print("=====================================\n")


def quit_program():
    print("Closing scanner.")
    keyboard.unhook_all()
    raise SystemExit


# -----------------------------------------------------------------------------
# Start program
# -----------------------------------------------------------------------------

print("MTG Arena OCR scanner is running.")
print("F8  = start/reset scan session")
print("F9  = capture current Arena region")
print("F10 = print final card list")
print("Esc = quit")

keyboard.add_hotkey("f8", start_session)
keyboard.add_hotkey("f9", capture_region)
keyboard.add_hotkey("f10", finish_session)
keyboard.add_hotkey("esc", quit_program)

keyboard.wait()
