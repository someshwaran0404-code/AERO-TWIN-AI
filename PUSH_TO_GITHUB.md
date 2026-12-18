# Publish AERO-TWIN AI on GitHub

Everything is prepared locally: the git repository, the first commit, the CI
workflow, the GitHub Pages landing page (`docs/index.html`) and the release zip
(`output/AERO-TWIN-AI_v1.0.0.zip`).

Git and the GitHub CLI are **not signed in on this machine**, so the final push
must be done from your GitHub account. Choose one of the two routes below.

## Step 0 - create the first commit

The repository is already initialised (`main`) and all 108 files are staged.
Git has no identity configured on this machine yet, so run once:

```powershell
cd C:\AERO_TWIN_AI
git config user.name "Your Name"
git config user.email "you@example.com"
git commit -m "AERO-TWIN AI v1.0.0"
```

## Route A - GitHub CLI (recommended, creates the repo for you)

1. Install the CLI once: `winget install --id GitHub.cli -e`
2. Sign in: `gh auth login` (browser sign-in).
3. From `C:\AERO_TWIN_AI` run:

```powershell
gh repo create AERO-TWIN-AI --public --source . --remote origin --push
```

That single command creates the public repository and pushes the prepared
`main` branch.

## Route B - website + git

1. Create an empty public repository named `AERO-TWIN-AI` at
   <https://github.com/new> (no README, no .gitignore).
2. From `C:\AERO_TWIN_AI`:

```powershell
git remote add origin https://github.com/<your-user>/AERO-TWIN-AI.git
git push -u origin main
```

The first push opens a browser window for GitHub authentication.

## One link for everyone (including mobile)

Enable GitHub Pages once:

1. Repository → **Settings → Pages**
2. Source: **Deploy from a branch** → Branch **main**, folder **/docs** → Save.

The public link is then:

```
https://<your-user>.github.io/AERO-TWIN-AI/
```

This landing page is responsive (phones/tablets included). Note that the app
itself is a Windows desktop application: mobile visitors can read, share and
download it, but it runs on a PC.

## Release download link

1. Repository → **Releases → Draft a new release**
2. Tag `v1.0.0`, title `AERO-TWIN AI v1.0.0`
3. Attach `output/AERO-TWIN-AI_v1.0.0.zip` and publish.

Direct download link:

```
https://github.com/<your-user>/AERO-TWIN-AI/releases/latest/download/AERO-TWIN-AI_v1.0.0.zip
```

## What is NOT in the repository

- `data/raw/` - NASA C-MAPSS archive (redistribution not allowed; see README).
- `data/models/*.joblib` - 159 MB of trained binaries; regenerate with
  `python -m ml.train`.
- `.venv/`, `output/`, `config/user_settings.json` - machine-specific.
