# Neovide build on FreeBSD

Python script and patches to build [Neovide](https://neovide.dev/) on FreeBSD.

Currently pins version 0.17.5, though probably will work with future versions too.

# Usage

## Dependencies

Dependencies can be installed via pkg:

``` sh
pkg install python3 gn ninja pkgconf git llvm23 fontconfig rustup-init neovim
```

Rustup needs to be available, since neovide builds with nightly, so make sure to run `rustup-init`.

If you have the `rust` package installed, make sure that `~/.cargo/bin` is earlier on your `PATH` than the default `/usr/local/bin`, that way the rustup-managed cargo will be used.

Obviously the build requires internet access, and since skia is quite thicc, a few gigs of disk space as well.

## Building

To build, clone this repo, and run:
``` sh
python3 ./build.py
```

The binary can then be found in `neovide/target/release/neovide`

To clean everything, including built binary:

``` sh
python3 ./build.py clean
```

To clean, then build:
``` sh
python3 ./build.py rebuild
```

# License

The build script and the patches are licensed under the BSD 2-Clause license, see [`LICENSE`](LICENSE).
The patches modify [rust-skia](https://github.com/rust-skia/rust-skia) and
[android-build](https://github.com/project-robius/android-build), which are licensed under
the MIT license. The code from those projects stays under its original license.
