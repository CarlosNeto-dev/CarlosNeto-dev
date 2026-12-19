import cv2, numpy as np
WW, WH = 1300, 495
# skeleton strokes in window pixels: (points, half-width)
FG = [
    ([(0, 298), (150, 292), (300, 262), (380, 225), (430, 185)], 18),  # Adam's forearm
    ([(420, 178), (480, 172), (540, 180), (570, 195)], 12),            # Adam's hand back
    ([(585, 197), (618, 222), (640, 242)], 4),                         # Adam's index finger
    ([(578, 216), (589, 245), (598, 266)], 3),                         # Adam's middle finger
    ([(562, 236), (568, 266)], 3),                                     # Adam's curled finger
    ([(1300, 120), (1100, 160), (950, 192), (840, 210)], 22),          # God's forearm
    ([(840, 212), (790, 222), (760, 236)], 11),                        # God's hand
    ([(770, 226), (735, 228), (700, 230), (665, 232)], 4),             # God's index finger
    ([(768, 252), (745, 262), (728, 270)], 3),                         # God's thumb
    ([(748, 286), (742, 320)], 3), ([(762, 290), (758, 322)], 3), ([(790, 292), (793, 314)], 3),
]
BG_EXTRA = [
    ("ellipse", (250, 430), (110, 70)),      # Adam's knee, below the forearm
    ("rect", (648, 200), (655, 275)),        # the gap between the fingers
    ("rect", (1060, 230), (1300, 495)),      # angels and mantle under God's arm
    ("rect", (1150, 0), (1300, 95)),         # God's body / mantle above the arm
]
def draw(width_extra=0):
    m = np.zeros((WH, WW), np.uint8)
    for pts, hw in FG:
        cv2.polylines(m, [np.array(pts, np.int32)], False, 255, int(2 * (hw + width_extra)), cv2.LINE_AA)
    return m
def extra_bg():
    m = np.zeros((WH, WW), np.uint8)
    for kind, a, b in BG_EXTRA:
        if kind == "ellipse": cv2.ellipse(m, a, b, 0, 0, 360, 255, -1)
        else: cv2.rectangle(m, a, b, 255, -1)
    return m
if __name__ == "__main__":
    im = cv2.imread("../v3/src/adam.jpg")[489:489 + WH, 682:682 + WW].copy()
    fg = draw(); bgx = extra_bg(); near = draw(48)
    ov = im.copy()
    ov[fg > 0] = (0.4 * ov[fg > 0] + 0.6 * np.array([0, 0, 255])).astype(np.uint8)
    ov[bgx > 0] = (0.6 * ov[bgx > 0] + 0.4 * np.array([255, 0, 0])).astype(np.uint8)
    cnts, _ = cv2.findContours((near > 0).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(ov, cnts, -1, (0, 160, 0), 1)
    cv2.imwrite("seeds_overlay.png", ov)
    cv2.imwrite("seeds_A.png", ov[100:420, 0:700]); cv2.imwrite("seeds_B.png", ov[60:400, 600:1300])
