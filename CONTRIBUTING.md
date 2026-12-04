# Contributing

Thanks for helping. Bug reports with a screenshot or a small shareable .blend help the most.

## Set-up

```bash
git clone https://github.com/nd2302/retopodash
cd retopodash
python -m venv .venv && . .venv/bin/activate
pip install "bpy==4.2.*"          # Python 3.11; bpy 5.x needs Python 3.13
python tests/run_all.py
```

To try changes in Blender, link or copy the `retopodash` folder into your extensions
directory, or run `python scripts/build.py` and install `dist/retopodash-x.y.z.zip`.

## Layout

| Path | What lives there |
| --- | --- |
| `retopodash/core/` | Geometry, no UI: surface queries, mesh operations, the subdivision fit, DXF writer |
| `retopodash/ops_*.py` | Operators (the buttons) |
| `retopodash/api.py` | The scripting API used by scripts and the Claude skill |
| `retopodash/ui.py` | Sidebar panels, menu and hotkeys |
| `skill/retopodash/` | The Claude skill |
| `tests/` | Tests that run with `bpy` as a Python module |
| `scripts/` | Build and documentation generators |

## Guidelines

- Keep geometry in `core/` free of `bpy.context` so it can be tested.
- Every new function in `api.py` gets a docstring (it becomes `docs/api.md` via
  `python scripts/gen_api_docs.py`) and a test.
- New operators: a clear one-line description (it is the tooltip), `REGISTER` and `UNDO`
  options, and errors raised as `OpError` with a message a user can act on.
- Avoid pure-Python loops over every face of large scans; use numpy or bmesh operators, and
  batch bmesh operator calls (each one touches the whole mesh).
- Bump the version in both `blender_manifest.toml` and `bl_info` and add a CHANGELOG entry.
  Then on GitHub: Releases > Draft a new release, tag `vX.Y.Z`, paste the CHANGELOG entry,
  Publish. The release workflow builds the extension and skill zips and attaches them.

By contributing you agree your work is released under GPL-3.0-or-later.
