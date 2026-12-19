"""Banner art: the hands from The Creation of Adam (Michelangelo, c. 1512, public domain),
lifted off the plaster with a SOFT colour matte (no hard cut-out), toned in ivory on black,
with a fine engraved line texture. The framing is the fresco itself, nothing is moved."""
import cv2, numpy as np, sys, json
src, out = sys.argv[1], sys.argv[2]
OW, OH = 1680, 640                      # banner 840 x 320 at 2x
im = cv2.imread(src)
gap_o = (560 + 618 * 1.25, 500 + 178 * 1.25)   # gap between the fingers, in fresco pixels
WW = 1300; WH = int(round(WW * OH / OW))
X0 = int(gap_o[0] - WW * 0.5); Y0 = int(gap_o[1] - WH * 0.47)
c = im[Y0:Y0 + WH, X0:X0 + WW].copy()
H, W = c.shape[:2]
# 1. remove the plaster cracks (thin dark lines), only where the plaster is
gray = cv2.cvtColor(c, cv2.COLOR_BGR2GRAY)
bh = cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
lab = cv2.cvtColor(c, cv2.COLOR_BGR2LAB).astype(np.float32)
L, A, B = lab[..., 0], lab[..., 1], lab[..., 2]
Ls, As, Bs = [cv2.GaussianBlur(x, (0, 0), 1.2) for x in (L, A, B)]
alpha = None  # computed below, once the seed outlines are known
# 2. seeds: strokes traced on the fresco (seeds.py) say "this is skin"; far away and the knee,
#    the gap and the angels say "this is not". A colour model learns from them.
import seeds as S
assert (W, H) == (S.WW, S.WH)
fg_seed = S.draw(0) > 0
extra = S.extra_bg() > 0
bg_seed = (S.draw(60) == 0) | extra
region = (S.draw(46) > 0) & ~extra
region = cv2.GaussianBlur(region.astype(np.float32), (0, 0), 6)
gcm = np.full((H, W), cv2.GC_PR_BGD, np.uint8)
gcm[S.draw(10) > 0] = cv2.GC_PR_FGD
gcm[bg_seed] = cv2.GC_BGD
gcm[fg_seed] = cv2.GC_FGD
bgd = np.zeros((1, 65)); fgd = np.zeros((1, 65))
cv2.grabCut(c, gcm, None, bgd, fgd, 8, cv2.GC_INIT_WITH_MASK)
hard = np.where((gcm == cv2.GC_FGD) | (gcm == cv2.GC_PR_FGD), 1.0, 0.0).astype(np.float32)
hard = cv2.morphologyEx(hard, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
guide = cv2.cvtColor(c, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255
alpha = cv2.ximgproc.guidedFilter(guide, hard, 3, 2e-3)
alpha = np.clip((alpha - 0.2) / 0.6, 0, 1)
alpha = alpha * np.clip(region * 1.6, 0, 1)
alpha[:, 648:656] = 0  # the gap stays empty
# clean specks, fill small holes in the skin
bin_ = (alpha > 0.5).astype(np.uint8)
n, lab_, st, _ = cv2.connectedComponentsWithStats(bin_)
for i in range(1, n):
    if not fg_seed[lab_ == i].any(): alpha[lab_ == i] *= 0.0  # specks not attached to a traced limb
inv = (alpha < 0.5).astype(np.uint8)
n, lab_, st, _ = cv2.connectedComponentsWithStats(inv)
for i in range(1, n):
    x, y, w, h, a = st[i]
    if a < 900 and x > 0 and y > 0 and x + w < W and y + h < H:
        alpha[lab_ == i] = np.maximum(alpha[lab_ == i], 0.85)
# smooth the outline: light on the hands (keep every finger), strong on the long forearm edges
fine = cv2.GaussianBlur(alpha, (0, 0), 1.6)
coarse = cv2.GaussianBlur(alpha, (0, 0), 5.0)
xw = np.arange(W)[None, :].astype(np.float32)
w_arm = np.clip((500 - xw) / 60, 0, 1) + np.clip((xw - 880) / 60, 0, 1)
alpha = fine * (1 - w_arm) + coarse * w_arm
alpha = np.clip((alpha - 0.3) / 0.4, 0, 1); alpha = alpha * alpha * (3 - 2 * alpha)
alpha = alpha * (1 - w_arm * 0.0) ; alpha = np.maximum(alpha, 0)
soft = cv2.GaussianBlur(alpha, (0, 0), 1.2 + 1.8 * 1.0)
alpha = alpha * (1 - w_arm) + soft * w_arm  # forearms fade into the dark instead of ending in a cut
# fresco cracks: repaint them for the tone only, inside the forearms (not on the hands)
core = cv2.erode((alpha > 0.5).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
arms = np.zeros((H, W), bool); arms[:, :500] = True; arms[:, 880:] = True
cracks = ((bh > 18) & core & arms).astype(np.uint8) * 255
c = cv2.inpaint(c, cv2.dilate(cracks, np.ones((3, 3), np.uint8)), 5, cv2.INPAINT_TELEA)
L = cv2.cvtColor(c, cv2.COLOR_BGR2LAB)[..., 0].astype(np.float32)
# 3. tone: the fresco's own light, in ivory
Ln = L / 255.0
lo, hi = np.percentile(Ln[alpha > 0.7], [1, 99.7])
T = np.clip((Ln - lo) / (hi - lo), 0, 1) ** 1.15
# edge fades (frame), slightly stronger on the outer arms
xs = np.linspace(0, 1, W)[None, :]; ys = np.linspace(0, 1, H)[:, None]
frame = np.clip(xs / 0.16, 0, 1) * np.clip((1 - xs) / 0.16, 0, 1) * np.clip(ys / 0.06, 0, 1) * np.clip((1 - ys) / 0.08, 0, 1)
frame = frame * frame * (3 - 2 * frame)
a_final = alpha * frame
# zoom: a tighter frame around the two hands (the banner should be about the hands)
ZW = 1120; ZH = int(round(ZW * OH / OW))
gxw, gyw = gap_o[0] - X0, gap_o[1] - Y0
zx = int(gxw - ZW * 0.5); zy = int(gyw - ZH * 0.47)
T, a_final = T[zy:zy + ZH, zx:zx + ZW], a_final[zy:zy + ZH, zx:zx + ZW]
# re-apply the frame fade on the new borders
zxs = np.linspace(0, 1, ZW)[None, :]; zys = np.linspace(0, 1, ZH)[:, None]
zf = np.clip(zxs / 0.10, 0, 1) * np.clip((1 - zxs) / 0.12, 0, 1) * np.clip(zys / 0.05, 0, 1) * np.clip((1 - zys) / 0.06, 0, 1)
a_final = a_final * (zf * zf * (3 - 2 * zf))
X0, Y0, WW, WH = X0 + zx, Y0 + zy, ZW, ZH
# upscale to banner resolution
T = cv2.resize(T, (OW, OH), interpolation=cv2.INTER_CUBIC)
a_final = np.clip(cv2.resize(a_final, (OW, OH), interpolation=cv2.INTER_CUBIC), 0, 1)
# 4. hand the tone (T) and the matte (a_final) to binary.py, which draws the moving code
np.save(f"{out}/tone.npy", T.astype(np.float32)); np.save(f"{out}/alpha.npy", a_final.astype(np.float32))
gx = (gap_o[0] - X0) / WW * 840; gy = (gap_o[1] - Y0) / WH * 320
json.dump({"gx": round(gx, 1), "gy": round(gy, 1), "w": 840, "h": 320}, open(f"{out}/gap.json", "w"))
print("window", X0, Y0, WW, WH, "gap", round(gx, 1), round(gy, 1))
