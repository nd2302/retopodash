"""Write docs/api.md from the docstrings in retopodash/api.py (no Blender needed)."""
import ast
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "retopodash", "api.py")
OUT = os.path.join(ROOT, "docs", "api.md")

GROUPS = [
    ("Reference", ["extract_panel", "extract_region", "feature_lines", "reference_of", "surface"]),
    ("Set-up", ["setup"]),
    ("Building", ["strip", "extrude", "fill", "bridge", "trace_guide", "auto_quads",
                  "points_on_surface", "line_on_surface"]),
    ("Tidying", ["relax", "space", "project", "crease", "chain_edges"]),
    ("Checking", ["check", "open_loops", "summary", "select", "deviation", "view"]),
    ("Finishing", ["fit_subdivision", "export_dxf"]),
]


def main():
    tree = ast.parse(open(SRC).read())
    funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    lines = ["# Scripting API", "",
             "Every RetopoDash tool is a plain Python function in `retopodash.api`. Positions go",
             "in and come out in world space; distances are in scene units (metres by default).",
             "Functions raise `OpError` with a readable message when something cannot be done.",
             "", "```python", "import sys",
             "# installed extensions live under bl_ext.<repository>",
             'rd = sys.modules[next(n for n in sys.modules if n.endswith("retopodash.api"))]',
             "```", "",
             "_This page is generated from the docstrings by `scripts/gen_api_docs.py`._", ""]
    done = set()
    for title, names in GROUPS:
        lines += ["## " + title, ""]
        for name in names:
            fn = funcs.get(name)
            if fn is None:
                continue
            done.add(name)
            args = ast.unparse(fn.args)
            lines += ["### `%s(%s)`" % (name, args), ""]
            doc = ast.get_docstring(fn) or ""
            lines += [doc, ""] if doc else ["", ""]
    rest = [n for n in funcs if not n.startswith("_") and n not in done]
    if rest:
        lines += ["## Other", ""]
        for name in rest:
            fn = funcs[name]
            lines += ["### `%s(%s)`" % (name, ast.unparse(fn.args)), "",
                      ast.get_docstring(fn) or "", ""]
    open(OUT, "w").write("\n".join(lines).rstrip() + "\n")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
