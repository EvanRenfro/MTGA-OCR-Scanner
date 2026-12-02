"""
Interactive MTG Arena card-name region selector.

Run this beside debug_capture.png:

    python select_card_name_regions.py

For each card-name strip, click four corners in this order:

    top-left -> top-right -> bottom-right -> bottom-left

Controls:
    n       Save the current four-point region and start another
    u       Undo the most recent point
    r       Reset the current region
    s       Save all regions and exit
    Esc     Exit without saving

The script prints polygon coordinates and saves perspective-corrected crops.
"""

from pathlib import Path
import sys

import cv2
import numpy as np


SCRIPT_FOLDER = Path(__file__).resolve().parent
IMAGE_PATH = (
    Path(sys.argv[1])
    if len(sys.argv) > 1
    else SCRIPT_FOLDER / "debug_capture.png"
)

WINDOW_NAME = "Select card-name regions"
image = cv2.imread(str(IMAGE_PATH))

if image is None:
    raise FileNotFoundError(
        f"Could not open image: {IMAGE_PATH}\n"
        "Place debug_capture.png beside this script or provide its path."
    )


current_points = []
regions = []
preview = image.copy()


def redraw():
    global preview

    preview = image.copy()

    # Draw completed regions.
    for index, points in enumerate(regions):
        polygon = np.array(points, dtype=np.int32)
        cv2.polylines(
            preview,
            [polygon],
            isClosed=True,
            color=(0, 255, 0),
            thickness=2,
        )

        x, y = points[0]
        cv2.putText(
            preview,
            str(index),
            (x, max(20, y - 5)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (0, 255, 0),
            2,
        )

    # Draw the region currently being selected.
    for index, point in enumerate(current_points):
        cv2.circle(
            preview,
            tuple(point),
            4,
            (0, 0, 255),
            -1,
        )

        cv2.putText(
            preview,
            str(index + 1),
            (point[0] + 6, point[1] - 6),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (0, 0, 255),
            2,
        )

    if len(current_points) >= 2:
        current_polygon = np.array(current_points, dtype=np.int32)
        cv2.polylines(
            preview,
            [current_polygon],
            isClosed=len(current_points) == 4,
            color=(0, 0, 255),
            thickness=2,
        )


def mouse_callback(event, x, y, flags, userdata):
    if event != cv2.EVENT_LBUTTONDOWN:
        return

    if len(current_points) < 4:
        current_points.append([x, y])
        redraw()


def order_points(points):
    """Return points in top-left, top-right, bottom-right, bottom-left order."""
    points = np.array(points, dtype=np.float32)

    sums = points.sum(axis=1)
    differences = np.diff(points, axis=1).reshape(-1)

    top_left = points[np.argmin(sums)]
    bottom_right = points[np.argmax(sums)]
    top_right = points[np.argmin(differences)]
    bottom_left = points[np.argmax(differences)]

    return np.array(
        [top_left, top_right, bottom_right, bottom_left],
        dtype=np.float32,
    )


def perspective_crop(points):
    """Straighten a selected quadrilateral into a rectangular image."""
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
        dtype=np.float32,
    )

    matrix = cv2.getPerspectiveTransform(ordered, destination)

    return cv2.warpPerspective(
        image,
        matrix,
        (width, height),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(25, 25, 25),
    )


def save_results():
    print("\nCARD_NAME_POLYGONS = [")

    for points in regions:
        print(f"    {points},")

    print("]\n")

    print("Perspective-corrected crop code:")
    print("for index, polygon in enumerate(CARD_NAME_POLYGONS):")
    print("    crop = perspective_crop(polygon)")
    print("    cv2.imwrite(f'card_name_{index}.png', crop)")

    for index, points in enumerate(regions):
        crop = perspective_crop(points)
        output_path = SCRIPT_FOLDER / f"card_name_{index}.png"
        cv2.imwrite(str(output_path), crop)
        print(f"Saved {output_path}")

    preview_path = SCRIPT_FOLDER / "selected_regions_preview.png"
    cv2.imwrite(str(preview_path), preview)
    print(f"Saved {preview_path}")


cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL)
cv2.setMouseCallback(WINDOW_NAME, mouse_callback)

print(f"Opening: {IMAGE_PATH}")
print("Click four corners of each card-name strip clockwise.")
print("Press N for the next card, S to save, R to reset, U to undo.")

while True:
    cv2.imshow(WINDOW_NAME, preview)
    key = cv2.waitKey(50) & 0xFF

    if key == 27:  # Escape
        break

    if key == ord("u"):
        if current_points:
            current_points.pop()
            redraw()

    elif key == ord("r"):
        current_points.clear()
        redraw()

    elif key == ord("n"):
        if len(current_points) != 4:
            print("Select exactly four points before pressing N.")
            continue

        regions.append([point[:] for point in current_points])
        current_points.clear()
        redraw()
        print(f"Saved region {len(regions) - 1}. Select the next region.")

    elif key == ord("s"):
        if len(current_points) == 4:
            regions.append([point[:] for point in current_points])
            current_points.clear()

        save_results()
        break

cv2.destroyAllWindows()
