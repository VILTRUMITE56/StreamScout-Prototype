# StreamScout

StreamScout is a local Windows 11 x64 prototype for inspecting completed public YouTube recordings and Twitch VODs, measuring audio activity, and exporting selected ranges as MP4. It runs on the CPU and keeps the active session in memory. Use it with recordings you are authorized to process.

## Install and run

Install Node.js 22 or newer, [uv](https://docs.astral.sh/uv/getting-started/installation/), FFmpeg and ffprobe with libx264 and AAC support, and Deno. The launcher detects user-scope WinGet packages `Gyan.FFmpeg` and `DenoLand.Deno`. For manual installs, put the trusted executables in the checkout's ignored `.tools/bin` directory. Restart PowerShell after installing tools.

From the checkout in PowerShell:

```powershell
uv python install 3.12.16
uv venv --python 3.12.16 .venv
uv pip install --python .venv/Scripts/python.exe -c backend/requirements.lock -e "backend[dev]"
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
.\.venv\Scripts\python.exe -m streamscout doctor
.\scripts\start.ps1
```

Open `http://127.0.0.1:8765/` if the browser does not open automatically. Inspect a recording, add a manual range or select an audio recommendation, then choose **Save selected range as MP4**. Completed exports and their JSON sidecars remain after reset. **Download** in Jobs makes an additional browser copy. Try a short range first. Long, high-resolution exports can require significant time and disk space. StreamScout checks an estimated peak allowance and keeps a 2 GiB free-space reserve.

Set storage overrides in the same PowerShell session before starting the app:

| Environment variable | Windows default |
| --- | --- |
| `STREAMSCOUT_WORK_DIR` | `%LOCALAPPDATA%\StreamScout\work` |
| `STREAMSCOUT_OUTPUT_DIR` | `%LOCALAPPDATA%\StreamScout\exports` |

For example, set `$env:STREAMSCOUT_OUTPUT_DIR = 'D:\Downloads'` to opt into that location. Use two separate writable folders. Overrides apply to future runs and exports. If port 8765 is occupied, stop the other service or run `.\scripts\start.ps1 -Port 8766`. Add `-NoBrowser` to launch without opening a tab.

If media tools are missing or rejected, run `doctor` and check the installation locations above. If a source fails inspection, check that it is public and complete. Platform changes can affect compatibility even with a working local setup.

## Develop

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests
.\.venv\Scripts\python.exe -m ruff check backend
npm.cmd --prefix frontend run typecheck
npm.cmd --prefix frontend run build
```

For frontend development, run the backend on 8765 and run `npm.cmd --prefix frontend run dev` in another terminal. Open `http://127.0.0.1:5173/`. The Vite proxy is configured for those two loopback addresses.

The backend constraints record the versions tested together. Update the affected pins in `backend/pyproject.toml`, resolve them in an empty Windows virtual environment, and compare the installed versions with `backend/requirements.lock` before updating that file. Recheck platform compatibility when updating media tools.

The prototype supports separate MP4 exports and audio activity recommendations. Visual analysis, progressive recommendations, and combined exports remain planned. The 60-second platform feasibility and broader transport gates are open. See [the development plan](DEVELOPMENT_PLAN.md), [the dated progress log](CURRENT_PROGRESS.md), and [contribution guidance](CONTRIBUTING.md).

## License

StreamScout's own source code is available under the [MIT License](LICENSE).
Third-party components retain their own terms. See [Third-party notices](THIRD_PARTY_NOTICES.md).
