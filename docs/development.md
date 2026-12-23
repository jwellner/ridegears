# Developing and testing

| File | What it does |
|---|---|
| `ridegears.py` | Gears, Bluetooth and the Terminal version |
| `desktop.py` | Connects the window to `ridegears.py` |
| `ui.html` | The window itself |
| `build-app.sh`, `Ridegears.spec` | Build the Mac app |
| `start.sh` | Starts the Terminal version, handy while developing |

The tests use a simulated bike. They need only Python 3.9 or newer, and run on any system:

```bash
python3 -m unittest discover tests
```

To build the app without installing it:

```bash
./build-app.sh --build-only
```

GitHub runs the tests, builds the app and opens it on a Mac for every change.

In the Terminal version, the arrow keys shift, `m` changes the gear method, `L` copies the log and `q` quits. Don't run it at the same time as the app. Options such as `--chainring 42 --cog 14` go after `./start.sh`; see them all with `./start.sh --help`.

Pull requests are welcome. If you change how gears or Bluetooth work, please say which trainer you tested with.
