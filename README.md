# Dizzy
remake of "The Fantastic Adventures of Dizzy" on NES (1991)

## Running the game

On Windows, double-click `run_game.bat` in the repository root, or from a
command prompt:

```
run_game.bat
```

`run_game.bat` changes to the repository root and runs
`python runtime\run_game.py`, forwarding any arguments and returning the
game's exit code. The launcher is a thin wrapper, so the equivalent manual
command works on any platform:

```
python runtime/run_game.py
```

For example, `python runtime/run_game.py --diagnostics` prints the loaded
Game IR summary as JSON and exits, and
`python runtime/run_game.py --max-frames 3 --no-audio` runs a short
smoke test.

### Prerequisites

- Python 3 (`python` on `PATH`) — the same interpreter you use for the manual
  command.
- `jsonschema` — required to load and validate the bundled Game IR, including
  for `--diagnostics`.
- `pygame` — required to open the game window.

The game's bundled assets live under `release/` and are loaded automatically.
