![The PyDevices portal's front page: a headline, four buttons and a live analog clock drawn by MicroPython in the browser](docs/images/portal.png)

# PyDevices.github.io

The source of the PyDevices website at <https://omnipython.org/>: the front page, a landing page for each project, the firmware installer, and the WebAssembly MicroPython that runs the live demos. It is plain HTML, CSS and JavaScript with nothing to build.

## Install

There is nothing to install to read the site. To work on it, clone it and use Python 3's standard library to serve it:

```bash
git clone https://github.com/PyDevices/PyDevices.github.io
cd PyDevices.github.io
```

## Try it

```bash
python3 tools/serve_local.py --port 8000
```

It prints:

```
Serving the sibling checkouts at http://127.0.0.1:8000/
  /                    -> PyDevices.github.io
  /gallery/            -> gallery/.site + origin/gh-pages
```

Open <http://127.0.0.1:8000/> and you get the page in the image above, with the clock running. The `/gallery/` address works when a clone of `gallery` sits beside this one.

## Native Modules catalogue

`native-modules/` lists the native modules installable on stock MicroPython, built from the published library index and each release's files. After a module releases, refresh it and commit the result:

```bash
python3 tools/build_native_catalogue.py
```

It prints how many entries it wrote, and what it left out and why. It needs network access and uses only the standard library.

[Docs](docs/index.md) | [Roadmap](ROADMAP.md) | [Contributing](CONTRIBUTING.md)

Made by [PyDevices](https://pydevices.com).
