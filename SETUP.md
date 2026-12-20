# Profile card

Neofetch-style card for github.com/Zwc-11. `README.md` shows `dark_mode.svg` or
`light_mode.svg` depending on the visitor's GitHub theme.

## Files

| File | What it is |
|---|---|
| `profile.json` | Every line on the right side. Edit this to change text. `{uptime}` is filled in. |
| `portrait.json` | The ASCII portrait (characters per theme, colour per cell). Generated. |
| `stats.json` | Last fetched GitHub numbers. Written by the Action. |
| `scripts/render.py` | Builds both SVGs. Standard library only. |
| `scripts/portrait.py` | Builds `portrait.json` from a picture. Run locally. |
| `assets/avatar.png`, `assets/avatar_mask.png` | Source picture and the cut-out mask. |
| `.github/workflows/profile.yml` | Daily refresh, plus on any change to the files above. |

## Setup

1. Create a public repo named `Zwc-11` (same as the username) and push these files to `main`.
2. Actions tab: enable workflows, then run "Refresh profile card" once. The dashes in
   the stats rows fill in.
3. Optional, to count private repos and commits: create a classic token with `repo`
   and `read:user`, add it as the repo secret `PROFILE_TOKEN`.

## Stats

- Repos: public repos you own. Contrib: repos you've committed to, opened PRs in, or reviewed.
- Stars: stars on your public, non-fork repos.
- Commits: GitHub's yearly commit contribution counts summed since the account opened.
- Lines of Code: additions minus deletions in your commits on each repo's default branch
  (forks skipped).

## Changing things

    python scripts/render.py --offline          # re-render with cached stats

New picture (needs `pip install opencv-python numpy scikit-learn`):

    python scripts/portrait.py assets/avatar.png --mask assets/avatar_mask.png \
        --rows 78 --bottom 0.82 --fade 6

The mask is white where the figure is. Without `--mask` the whole picture is used.
Colours: `THEMES` at the top of `scripts/render.py`.
