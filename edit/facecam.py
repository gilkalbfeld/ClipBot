"""Facecam layout: streamer's camera big on top, game on the bottom.

find_cam() looks for a face that stays in the same spot through the clip (a facecam overlay, not an NPC
walking past). choose_layout() switches to "facecam" when the clip is mostly the streamer reacting
(the AI's `captions` flag) or for streamers who always want it, and a facecam was found.
"""
import statistics

CAM_FIRST = {"caseoh_"}   # always use the facecam layout for these when a cam is found
TOP_H, BOT_H = 640, 1280  # 1080x640 cam on top + 1080x1280 game below = 1080x1920
_cache = {}


def find_cam(video, samples=10):
    """Returns (x, y, w, h) of the facecam area in the source video, or None. Never crashes a render."""
    if video in _cache:
        return _cache[video]
    _cache[video] = None
    try:
        return _find_cam(video, samples)
    except Exception as e:   # a broken OpenCV install etc. must never stop a clip from being made
        print("  facecam check skipped:", str(e)[:120])
        return None


def _find_cam(video, samples):
    import cv2
    cap = cv2.VideoCapture(video)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    W, H = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    if n < samples or W < H:   # need a normal wide stream video
        cap.release()
        return None
    face = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    scale = 640 / W
    dets = []   # (sample index, cx, cy, w)
    for i in range(samples):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(n * (i + 0.5) / samples))
        ok, frame = cap.read()
        if not ok:
            continue
        gray = cv2.cvtColor(cv2.resize(frame, (640, int(H * scale))), cv2.COLOR_BGR2GRAY)
        for (x, y, w, h) in face.detectMultiScale(gray, 1.1, 6, minSize=(20, 20)):
            x, y, w, h = x / scale, y / scale, w / scale, h / scale
            if h < 0.35 * H:   # a facecam face is smallish; a huge face = full-screen camera, skip
                dets.append((i, x + w / 2, y + h / 2, w))
    cap.release()
    if not dets:
        return None
    # the facecam = the spot where a face shows up in most of the sampled frames
    best = []
    for _, cx, cy, w in dets:
        group = [d for d in dets if abs(d[1] - cx) < 0.06 * W and abs(d[2] - cy) < 0.06 * H
                 and 0.6 < d[3] / w < 1.6]
        if len({d[0] for d in group}) > len({d[0] for d in best}):
            best = group
    if len({d[0] for d in best}) < max(3, samples // 2):
        return None
    cx = statistics.median(d[1] for d in best)
    cy = statistics.median(d[2] for d in best)
    fw = statistics.median(d[3] for d in best)
    ratio = 1080 / TOP_H
    bw = min(W, fw * 3.4)
    bh = bw / ratio
    if bh > H:
        bh, bw = H, H * ratio
    x0 = min(max(cx - bw / 2, 0), W - bw)
    y0 = min(max(cy - bh * 0.45, 0), H - bh)
    even = lambda v: int(v) // 2 * 2  # noqa: E731
    _cache[video] = (even(x0), even(y0), even(bw), even(bh))
    return _cache[video]


def chain(video):
    """ffmpeg filter for the facecam layout, or None if there's no facecam."""
    box = find_cam(video)
    if not box:
        return None
    x, y, w, h = box
    return (f"[0:v]split=2[cama][camb];"
            f"[cama]crop={w}:{h}:{x}:{y},scale=1080:{TOP_H},setsar=1[camtop];"
            f"[camb]crop=ih*1080/{BOT_H}:ih:(iw-ih*1080/{BOT_H})/2:0,scale=1080:{BOT_H},setsar=1[cambot];"
            f"[camtop][cambot]vstack=inputs=2")


def choose_layout(video, layout, verdict=None, streamer=""):
    """Use the facecam layout when it helps: streamer reaction clips (or CAM_FIRST streamers) with a cam."""
    wants = bool((verdict or {}).get("captions")) or (streamer or "").lower() in CAM_FIRST
    if wants and find_cam(video):
        return "facecam"
    return layout
