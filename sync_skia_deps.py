#!/usr/bin/env python3
"""Download Skia's third-party dependencies, without downloading gn.

Unfortunately, skia-binding's build system unconditionally runs git-sync-deps,
which always calls fetch-gn, which attempts to fetch pre-build `gn` binaries,
which fails on FreeBSD, because Google.

So we need to avoid the call to fetch-gn, which is only in main of git-sync-deps,
but not in the nearly identically named git_sync_deps() function. So we load the
code of git-sync-deps, and just call that function ourselves.

Then the rest of the build proceeds in offline-mode, which never calls
git-sync-deps in the first place.

Usage: sync_skia_deps.py <path to skia>
"""

import importlib.machinery
import importlib.util
import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    skia_dir = Path(sys.argv[1]).resolve()
    script = skia_dir / "tools" / "git-sync-deps"
    deps = skia_dir / "DEPS"
    if not script.is_file() or not deps.is_file():
        print(f"{skia_dir} does not look like a Skia checkout", file=sys.stderr)
        return 1

    # The file has no .py extension, so we can't `import` it, let's do it the
    # hard way.
    loader = importlib.machinery.SourceFileLoader("git_sync_deps", str(script))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    module.git_sync_deps(str(deps), [], True, True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
