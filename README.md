# Kinovea capture and local swing coaching

Kinovea records the shot. The watcher checks the saved clip and prepares numbered contact sheets. After the checkpoints are selected, the watcher runs the local MediaPipe coach and writes a report. This prototype uses one down-the-line camera.

## Set up the garage PC

1. Install [Kinovea](https://www.kinovea.org/download.html), Python 3.12, and a Windows FFmpeg build that includes FFprobe. Make sure `ffmpeg -version` and `ffprobe -version` both work in PowerShell.
2. Put these three Python files in `C:\SwingCoach`. Download and extract [Golf Swing Analyzer](https://github.com/mmcgrath4/golf-swing-analyzer) and [Golf P-Positions](https://github.com/BigSwingTempo/golf-p-positions) into the same folder. The launch example assumes GitHub's ZIP folder names.
3. Set Kinovea's capture folder to `C:\SwingCoach\incoming`. In **Options → Preferences → Capture**, enable **Retroactive** recording and the **audio trigger**. Select the garage mic and start with a three-second idle time. In the camera window, set **Delay** to two seconds and **Total length** to three seconds. Use distinct names for each shot. Start with the camera's 1920 × 1200 at 120 fps MJPEG mode if Kinovea exposes it. [Kinovea capture guide](https://www.kinovea.org/documents/2025.2/Tutorial%20for%20golf%20swing%20automatic%20capture%20and%20replay.pdf)

## Start the watcher

Run in PowerShell from `C:\SwingCoach`.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install mediapipe numpy opencv-contrib-python 'Pillow>=10.1,<13'
.\.venv\Scripts\python.exe .\watch_kinovea.py --inbox .\incoming --reviews .\reviews --analyzer .\golf-swing-analyzer-main --position-script .\golf-p-positions-main\skills\golf-p-positions\scripts\swing.py --ball-side right
```

Use `--ball-side left` if the ball appears to the golfer's left **in the frame**. MediaPipe downloads its pose model on the first analysis. The video processing itself runs locally. Keep one watcher running for this folder and stop it with Ctrl+C.

## Review a swing

- Hit one shot. Look for its job folder under `reviews`. Open `capture.json` to check the decoded frames per second and `checkpoints\contact_*.jpg` for the numbered sheets. The watcher flags a rate below 95% of the configured target. This checks decoded frame count and duration. A camera or recorder can still repeat frames, so check adjacent frames in the fastest part of the swing for repeated images.
- Once you or the agent have visually picked P1–P10, run the helper with that job's `checkpoints\manifest.json` and the ten selected frame numbers. The example uses placeholder frame numbers.

```powershell
.\.venv\Scripts\python.exe .\mark_positions.py '.\reviews\SHOT-JOB\checkpoints\manifest.json' 10 20 30 40 50 60 70 80 90 100
```

- The helper writes `<clip filename>.positions.json` next to the clip. The watcher then writes a `review-*.md` to that shot's job folder. An agent can also create the same sidecar using the `positions` array from the Golf P-Positions selection manifest.
