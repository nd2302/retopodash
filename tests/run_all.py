"""Run every test in its own Python process.

    python tests/run_all.py            # with whatever Python has the ``bpy`` module
    python tests/run_all.py --quick    # skip the slower car and performance tests

Install Blender as a module first: ``pip install bpy==4.2.0`` (Python 3.11) or a newer bpy
matching your Python. Each test prints PASS/FAIL lines and exits non-zero on failure.
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = ["test_corners.py", "test_mirror.py", "test_edges.py", "test_panel.py", "test_panel_ops.py",
         "test_region.py", "test_auto.py", "test_fit.py", "test_ops.py", "test_car.py"]
SLOW = {"test_car.py"}


def main():
    quick = "--quick" in sys.argv
    failed = []
    for name in TESTS:
        if quick and name in SLOW:
            continue
        t = time.time()
        r = subprocess.run([sys.executable, os.path.join(HERE, name)], capture_output=True,
                           text=True)
        out = r.stdout + r.stderr
        bad = [ln for ln in out.splitlines() if ln.startswith("FAIL ") or "Traceback" in ln]
        ok = r.returncode == 0 and not bad
        print("%-18s %s  %.1fs" % (name, "ok" if ok else "FAILED", time.time() - t))
        if not ok:
            failed.append(name)
            tail = out.splitlines()[-25:]
            print("\n".join(tail))
            if os.environ.get("GITHUB_ACTIONS"):
                # surface the failure as an annotation (visible without opening the log)
                msg = "%0A".join(ln.replace("%", "%25") for ln in tail)
                print("::error title=%s failed::%s" % (name, msg))
    print("\n%d failed" % len(failed) if failed else "\nall passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
