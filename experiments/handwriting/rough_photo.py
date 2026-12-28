"""Turn a clean scan into something like a raw phone photo of ruled paper.

usage: rough_photo.py IN.png OUT.png [mild|hard] [--ruled]      (a simulation, not a replacement for real photos)
"""
import sys

import cv2
import numpy as np

LEVELS = {  # tilt in degrees, perspective, darkest corner, shadow, blur, noise, dark table around the page
    "mild": (2.0, 0.02, 0.25, 0.10, 0.9, 4, False),
    "hard": (6.0, 0.06, 0.32, 0.20, 1.5, 7, True),
}


def rough(page, level, ruled):
    """Ruled lines, perspective, tilt, uneven light, a shadow edge, blur, noise and JPEG."""
    tilt, perspective, falloff, shadow, blur, noise, table = LEVELS[level]
    page = page.astype(np.float32)
    h, w = page.shape
    rng = np.random.default_rng(0)
    if ruled:
        for y in range(h // 24, h, h // 12):
            page[y:y + max(1, h // 700)] = np.minimum(page[y:y + max(1, h // 700)], 185)
    margin = int(0.12 * w)
    page = cv2.copyMakeBorder(page, margin, margin, margin, margin, cv2.BORDER_CONSTANT, value=float(np.median(page)))
    edge = margin // 2 if table else 0  # the paper ends here and the table begins
    H, W = page.shape
    if edge:
        page[:edge] = page[-edge:] = 70
        page[:, :edge] = page[:, -edge:] = 70
    p = perspective
    corners = np.float32([[0, 0], [W, 0], [W, H], [0, H]])
    moved = np.float32([[p * W, p * H / 2], [W, 0], [W * (1 - p / 2), H], [0, H * (1 - p)]])
    turn = np.vstack([cv2.getRotationMatrix2D((W / 2, H / 2), tilt, 1), [0, 0, 1]])
    warp = (turn @ cv2.getPerspectiveTransform(corners, moved)).astype(np.float32)
    page = cv2.warpPerspective(page, warp, (W, H), borderValue=70 if table else float(np.median(page)))
    x, y = np.meshgrid(np.linspace(0, 1, W), np.linspace(0, 1, H))
    light = 0.92 - falloff * x * y - shadow / (1 + np.exp(-(x + 0.6 * y - 0.9) * 25))
    photo = cv2.GaussianBlur(page * light.astype(np.float32), (0, 0), blur) + rng.normal(0, noise, page.shape)
    _, jpeg = cv2.imencode(".jpg", photo.clip(0, 255).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 70])
    return cv2.imdecode(jpeg, cv2.IMREAD_GRAYSCALE)


if __name__ == "__main__":
    level = next((a for a in sys.argv[3:] if a in LEVELS), "mild")
    cv2.imwrite(sys.argv[2], rough(cv2.imread(sys.argv[1], cv2.IMREAD_GRAYSCALE), level, "--ruled" in sys.argv))
