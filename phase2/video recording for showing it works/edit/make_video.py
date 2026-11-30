"""Build walksense_demo.mp4: person + app + phyphox in one frame. Run: python make_video.py

Every panel is placed by phone time (the phyphox experiment clock). *_off = clip time - phone time:
 app     from the "phone time" text in the app recording. Trip 2 (entry 112): the real search, then from phone time 15 s the
         replay of the same phone data in the improved app; the labels in the clip say which is which
 person  from walk starts: camera motion vs accelerometer (Trip 2 agrees at two walk starts; Trip 1 has one)
 sensors redrawn from the saved phyphox recording in both trips
"""
import csv, io, subprocess, zipfile
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FF = r"C:\Program Files\Lenovo\GamingAI\2.3.0109.1802\services\autoeditor\ffmpeg.exe"
OUT = Path(__file__).resolve().parent
SRC, TMP = OUT.parent, OUT / "tmp"
REC = SRC.parent / "v3/upload/recordings"
W, H, FPS = 2560, 1440, 30
APP, PERSON, PHY, PILL = (40, 110, 1460, 778), (1520, 110, 1000, 562), (1520, 732, 1000, 668), (40, 1010, 1460, 118)
BG, FG, DIM, ACC = (13, 16, 23), (240, 243, 248), (150, 160, 175), (255, 122, 48)

TRIPS = [
    # app and sensors: first attempt. IMG_7777 was filmed on a later walk of the same route, so it is aligned at the walk start only.
    # Stops when the app's dot reaches Exit 5, next to the toilet; the app never shows an arrival at the toilet itself.
    dict(name="trip1", title="Trip 1: Y5-202 to Exit 5, near the toilet (5F)",
         app="WalkSense - Google Chrome 2026-11-30 11-36-07.mp4", app_off=-16.2,
         person="IMG_7777.MOV", person_off=-49.0, person_len=52.2, zip="20261130-113551.zip", t0=34.2, t1=89.0,
         person_label="Walking (same route, filmed on a later walk)",
         foot="App and sensor data: one walk, aligned by phone time. Person clip: a later walk, aligned at the walk start."),
    dict(name="trip2", title="Trip 2: LT1a (4F) to the canteen (5F)",
         app="walksense_escalator_replay.mp4", app_off=-4.6, app_crop="1920:1022:0:0", pill_crop="695:57:1209:959",
         app_label="WalkSense app: real search, then replay",
         person="IMG_7778.MOV", person_off=-20.5, person_len=54.5, zip="20261130-115003.zip", t0=4.6, t1=79.3,
         person_label="Walking",
         foot="Person and sensors: one walk. App: from phone time 15 s, a replay of this walk's phone data (not live)."),
]


def font(n, bold=False):
    return ImageFont.truetype(r"C:\Windows\Fonts\%s.ttf" % ("segoeuib" if bold else "segoeui"), n)


def ff(*a):
    subprocess.run([FF, "-nostdin", "-v", "error", "-y", *map(str, a)], check=True)


ENC = ["-c:v", "h264_nvenc", "-preset", "p6", "-rc", "vbr", "-cq", "23", "-b:v", "0", "-maxrate", "4M", "-bufsize", "8M",
       "-pix_fmt", "yuv420p", "-r", FPS, "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
       "-video_track_timescale", "30000"]


def background(t):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.text((40, 18), t["title"], font=font(48, True), fill=FG)
    for (x, y, w, h), label_, right in (
            (APP, t.get("app_label", "WalkSense app"), True), (PERSON, t["person_label"], False),
            (PHY, "Sensor data, replotted from the phyphox recording", False)):
        d.rectangle((x - 2, y - 2, x + w + 1, y + h + 1), outline=(60, 68, 82), width=2)
        d.text((x + w if right else x, y - 48), label_, font=font(32), fill=ACC, anchor="ra" if right else "la")
    d.text((PILL[0], PILL[1] - 60), "What the app says now (zoomed)", font=font(36), fill=ACC)
    d.text((40, 1370), t["foot"], font=font(28), fill=DIM)
    im.save(TMP / (t["name"] + "_bg.png"))


def label(name, text, w, size=34):
    im = Image.new("RGBA", (w, size * 2), (0, 0, 0, 190))
    ImageDraw.Draw(im).text((w / 2, size), text, font=font(size, True), fill=FG, anchor="mm")
    im.save(TMP / name)


def charts(t):
    z = zipfile.ZipFile(REC / t["zip"])
    _, _, w, h = PHY
    sens = []
    for f, u in (("Accelerometer", "m/s²"), ("Gyroscope", "rad/s"), ("Magnetometer", "µT"), ("Barometer", "hPa")):
        rows = list(csv.reader(io.TextIOWrapper(z.open(f + ".csv"), encoding="utf8")))[1:]
        a = np.array(rows, float)
        a = a[(a[:, 0] >= t["t0"]) & (a[:, 0] <= t["t1"])]
        sens.append((f, u, a[:: max(1, len(a) // 900)]))
    assert abs(sens[0][2][-1, 0] - t["t1"]) < 0.3, "sensor data does not end where expected"
    X0, X1, rh = 190, w - 20, (h - 50) // 4
    cols = ((255, 122, 48), (90, 170, 255), (120, 220, 130))

    def px(s):
        return X0 + (s - t["t0"]) / (t["t1"] - t["t0"]) * (X1 - X0)

    p = subprocess.Popen([FF, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", "10",
                          "-i", "-", "-c:v", "h264_nvenc", "-cq", "18", "-pix_fmt", "yuv420p", str(TMP / (t["name"] + "_charts.mp4"))],
                         stdin=subprocess.PIPE)
    for i in range(int((t["t1"] - t["t0"]) * 10)):
        now = t["t0"] + i / 10
        im = Image.new("RGB", (w, h), (24, 26, 30))
        d = ImageDraw.Draw(im)
        for k, (f, u, a) in enumerate(sens):
            top, bot = k * rh + 10, (k + 1) * rh - 8
            lo, hi = a[:, 1:].min(), a[:, 1:].max()
            d.text((10, top), f, font=font(24, True), fill=FG)
            d.text((10, top + 32), u, font=font(22), fill=DIM)
            d.rectangle((X0, top, X1, bot), outline=(70, 75, 85))
            s = a[a[:, 0] <= now]
            for c in range(1, a.shape[1]):
                if len(s) > 1:
                    d.line([(px(r[0]), bot - 3 - (r[c] - lo) / (hi - lo) * (bot - top - 6)) for r in s], fill=cols[c - 1], width=2)
        d.line((px(now), 10, px(now), 4 * rh - 8), fill=FG, width=1)
        d.text((X0, h - 42), f"phone time {now:.1f} s", font=font(26), fill=DIM)
        p.stdin.write(im.tobytes())
    p.stdin.close()
    assert p.wait() == 0


def trip(t):
    dur = t["t1"] - t["t0"]
    ps = -t["person_off"] - t["t0"]  # person clip start and end on the output timeline
    pe = ps + t["person_len"]
    assert 0 < ps < pe, "person clip must start inside the trip"
    background(t)
    charts(t)
    n = t["name"]
    label(n + "_pre.png", "Filming has not started yet", PERSON[2])
    label(n + "_end.png", "Person clip ended", PERSON[2])
    still = lambda f: ["-loop", 1, "-framerate", FPS, "-t", dur, "-i", TMP / f]  # finite: an endless input hangs ffmpeg at the end
    inp = [*still(n + "_bg.png"), "-ss", t["t0"] + t["app_off"], "-i", SRC / t["app"], "-i", SRC / t["person"],
           "-i", TMP / (n + "_charts.mp4"),
           *still(n + "_pre.png"), *still(n + "_end.png")]
    yl = PERSON[1] + PERSON[3] - 68
    g = [f"[1:v]setpts=PTS-STARTPTS,fps={FPS},tpad=stop_duration={dur}:stop_mode=clone,split[a][b]",
         f"[a]crop={t.get('app_crop', '2432:1296:0:144')},scale={APP[2]}:{APP[3]}[app]",
         f"[b]crop={t.get('pill_crop', '880:72:1532:1360')},scale={PILL[2]}:{PILL[3]}[pill]",
         f"[2:v:0]setpts=PTS-STARTPTS,fps={FPS},scale={PERSON[2]}:{PERSON[3]},"  # fps last: tpad needs a known frame rate
         f"tpad=start_duration={ps}:start_mode=clone:stop_duration={dur}:stop_mode=clone[pers]",
         f"[3:v]setpts=PTS-STARTPTS,fps={FPS},tpad=stop_duration={dur}:stop_mode=clone,scale={PHY[2]}:{PHY[3]}[phy]",
         f"[0:v][app]overlay={APP[0]}:{APP[1]}[v1]",
         f"[v1][pers]overlay={PERSON[0]}:{PERSON[1]}[v2]",
         f"[v2][phy]overlay={PHY[0]}:{PHY[1]}[v3]",
         f"[v3][pill]overlay={PILL[0]}:{PILL[1]}[v4]",
         f"[v4][4:v]overlay={PERSON[0]}:{yl}:enable='lt(t,{ps})'[v5]",
         f"[v5][5:v]overlay={PERSON[0]}:{yl}:enable='gt(t,{pe})'[v6]"]
    last = "v6"
    a1 = min(pe, dur)
    g.append(f"[2:a:0]aresample=48000,afade=t=in:d=0.3,adelay={int(ps * 1000)}:all=1,afade=t=out:st={a1 - .5}:d=0.5,apad=whole_dur={dur}[aud]")
    ff(*inp, "-filter_complex", ";".join(g), "-map", f"[{last}]", "-map", "[aud]", "-t", dur, *ENC, TMP / (n + ".mp4"))


def card(name, lines, dur):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    for i, (s, size) in enumerate(lines):
        d.text((W / 2, H / 2 + (i - (len(lines) - 1) / 2) * 110), s, font=font(size, i == 0), fill=FG if i == 0 else DIM, anchor="mm")
    im.save(TMP / (name + ".png"))
    ff("-loop", 1, "-framerate", FPS, "-i", TMP / (name + ".png"), "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
       "-t", dur, *ENC, TMP / (name + ".mp4"))


if __name__ == "__main__":
    TMP.mkdir(exist_ok=True)
    card("c0", [("WalkSense", 130), ("GE2340 Group 21 · indoor navigation from phone sensors", 54)], 3)
    card("c1", [("Trip 2", 110), ("LT1a (4F) to the canteen (5F)", 54)], 2)
    card("c2", [("WalkSense", 110), ("GE2340 Group 21", 54)], 2)
    for t in TRIPS:
        trip(t)
    out = OUT / "walksense_demo.mp4"
    (TMP / "list.txt").write_text("".join(f"file '{p}.mp4'\n" for p in ("c0", "trip1", "c1", "trip2", "c2")), encoding="utf8")
    ff("-f", "concat", "-safe", 0, "-i", TMP / "list.txt", "-c", "copy", "-movflags", "+faststart", out)
    r = subprocess.run([FF, "-hide_banner", "-i", str(out)], stderr=subprocess.PIPE, text=True, encoding="utf8").stderr
    h, m, s = r.split("Duration: ")[1].split(",")[0].split(":")
    got = int(h) * 3600 + int(m) * 60 + float(s)
    want = 7 + sum(t["t1"] - t["t0"] for t in TRIPS)
    assert abs(got - want) < 0.6, (got, want)
    size = out.stat().st_size
    assert size < 100e6, size
    print("ok", round(got, 2), "s", round(size / 1e6, 1), "MB")
