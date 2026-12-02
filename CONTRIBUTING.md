# Contributing

Thanks for helping make Where？？？ better. Bug reports, documentation improvements, and focused pull requests are welcome.

## Development

Use Python 3.12+ and Node.js 22+. From the project root, set up a virtual environment and install the development dependencies:

```bash
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r backend/requirements-dev.txt
cd frontend
npm ci
cd ..
```

See the [README](Readme.md) for how to start the web application. Before opening a pull request, run:

```bash
python -m unittest discover -s backend -v
cd frontend
npm run build
```

Explain what your change does and how you tested it. For larger changes, open an issue first to discuss the direction. Please avoid committing local databases, snapshots, credentials, or real personal information; use fictional data in examples and tests.
