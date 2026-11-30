# Live-walk trial recordings — 28 Nov 2026, late night (the clean re-run)

Phyphox recordings auto-saved by `server.py --live` during Dicta's late-night live-walk re-run on her
**iPhone 18 (iPhone19,2)**. Each file is one phyphox play→pause (Accelerometer, Gyroscope, Magnetometer,
Barometer + `meta/device.csv`), laid out like a phyphox export, so it can be **uploaded through the app**
(`Upload a recording`) or added to a dataset.

This is the **clean re-run** after the afternoon trial (`../recordings/`): the phyphox-restart bug was fixed
(entry 99), the laptop VPN was off (entry 98's blocker), and the phone was held flat facing the door as in
training. Replaying these 7 plays runs end to end with **no "not sure" flags** and the floor tracks the real
walk — floor 5 → down the escalator to floor 4 (LT theatres, gate) → back up to floor 5.

| File | Saved (HKT) | Replay found |
|---|---|---|
| `20261128-231419.zip` | 23:14 | 10 stands, floor 5 loop (y5302 → sr9 → y5202 → exit10 → canteen → lift/stairs) |
| `20261128-231758.zip` | 23:17 | 3 stands, floor 5 (lift/stairs → y5401 → y5302) |
| `20261128-231922.zip` | 23:19 | 23 stands, floor 5 → **floor 4** (exit5 → y4502 → LT2B/1B/1A → gate) → floor 5 |
| `20261128-232733.zip` | 23:27 | 7 stands, floor 5 → floor 4 at the end |
| `20261128-233037.zip` | 23:30 | 1 stand, floor 5 (male toilet) |
| `20261128-233055.zip` | 23:30 | 8 stands, floor 5 (female toilet → sr9 → y5202) |
| `20261128-233743.zip` | 23:37 | 3 stands, floor 5 (y5302 → y5202 → female toilet) |

**Replay without the phone:**

```sh
python phase2/v3/upload/replay_night.py   # -> phase2/v3/upload/out/trial_2026-11-28-night.json
```

The per-stand floor + place + probability + lit/not-sure of every play is in that JSON. Ground-truth place per
stand was **not** written down on this run, so the replay proves the pipeline runs end to end and produces
sensible floor + place + lit — it is **not** a scored-accuracy run. For scored numbers use the recorded
sessions (`live.py check` / the cross-session replays), not this walk.
