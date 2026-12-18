# UMich WBB Scout

A recruiting and scouting workspace for the Michigan women's basketball staff. It runs on your own Mac, opens in your
browser, and builds its database from your program's own Synergy Sports account. Nothing is uploaded anywhere.

> This is a staff tool, not an official University of Michigan or Synergy Sports product. It contains no Synergy data:
> every user downloads data to their own computer with credentials their program is licensed for.

## Install (one step)

Open **Terminal** (press `Cmd` + `Space`, type "Terminal", press Return), paste this line and press Return:

```bash
curl -fsSL https://raw.githubusercontent.com/maxwinnick/UMich_WBB_Scout/main/install.sh | bash
```

That downloads the latest version into a folder called **WBB Scout** in your home folder, sets it up (1 to 2 minutes
the first time) and opens the app in your browser. If your Mac has no recent Python, the installer fetches a private
copy for the app; nothing else on your computer is changed.

After that, open **WBB Scout** like any other app: from Spotlight (`Cmd` + `Space`, type "WBB Scout"), Launchpad, or the
Applications folder inside your home folder. It keeps running in the background; to stop it, double-click **Stop WBB
Scout** in the `WBB Scout` folder.

Prefer not to use Terminal? Download the zip under "Assets" on the
[Releases page](https://github.com/maxwinnick/UMich_WBB_Scout/releases/latest), unpack it, and double-click
**Start WBB Scout**. The first time, macOS may say the file is from an unidentified developer: right-click it, choose
**Open**, then **Open** again.

## First run (two steps)

The app starts with **demo data** (made-up players) so you can look around safely.

1. Open **Settings** and enter your program's **Synergy client ID and client secret** under "Synergy sign-in". Click
   **Test and save**. They are checked with Synergy straight away and remembered on this computer only.
2. Under **Your data**, tick what you want and click **Download every season** (or **This season and last** for a
   faster start).

| Dataset | What it is | Included |
|---|---|---|
| Core scouting | Recruits, transfers, D1 player and team seasons, play types | Always |
| Possession detail | Shot charts, defense, lineups | Always |
| Official rosters and coaches | Rosters, coaching staffs, coaching trees | Always |
| International | FIBA national teams and the D1 projection model | Optional |
| Grassroots and high school | Nike EYBL, Adidas, Under Armour, P32, PRO16, high school | Optional |
| Junior college and college history | JUCO, every college division, D1 before 2019-20 | Optional |
| Clubs and the WNBA | Club seasons outside the US, WNBA since 2010 | Optional |

Downloading every season takes several hours the first time, because Synergy slows heavy use. You can keep using the
app, close the page or let the computer sleep; click the button again and it continues where it stopped.

**After that, updates are quick.** Everything downloaded stays on your computer. While the app is open it checks once
a week and fetches only the current season and anything with new games. You can also click **Check for new data now**.

To use the AI assistant, add an Anthropic API key or U-M GPT Toolkit sign-in under **AI Assistant** on the same page.
It is optional.

## What is in the app

| Page | Use it to |
|---|---|
| **Home** | See Michigan at a glance: ratings, roster, what the roster needs, portal players who fit |
| **Search** (`Cmd` + `K`) | Find any player: D1, international, high school, grassroots, JUCO, WNBA |
| **Assistant** | Ask for a scouting report on a player, a breakdown of a team, or an evaluation of a coach |
| **Recruit board** | Current classes (ESPN rankings plus every player Synergy has on a girls' circuit), and past classes with how they turned out |
| **Transfer portal** | Who is in the portal and how past transfers translated |
| **International** | FIBA players projected to D1, with national-team and club lines |
| **Pipelines** | Where D1 talent comes from: states, metros, clubs |
| **Teams / Programs / Coaches** | Any D1 team's style and roster, staff and roster history, coaching trees |
| **Staff ratings** | Each coach rates the players they have coached, at Michigan and at earlier schools, and the app compares the staff's view with its model |
| **Ranking insights** | Where ESPN's rankings miss, by position, region and circuit |

Every player has a page, whether or not she has played in D1. A page shows whatever exists for her: D1 seasons, shot
profile and comps, grassroots summers, high school, junior college, earlier college seasons, national team, clubs
outside the US and the WNBA.

## Updating the app

When a new version is published, "Update is ready" appears at the bottom left of the app. Open **Settings**, and under
**App updates** click **Update**. The app downloads the new version, restarts and reloads. Your data and sign-ins are
kept. Running the install line again does the same thing.

## Where your things are

| What | Where |
|---|---|
| The app | `~/WBB Scout` (safe to delete and reinstall) |
| Your data, sign-ins and logs | `~/Library/Application Support/WBB Scout` |

To remove everything, stop the app and delete both folders.

## Privacy and data

- All data stays on your computer. The app only listens on your own machine (`127.0.0.1`), so other computers on the
  network cannot open it.
- Your Synergy credentials are saved in a settings file on your computer and are never shown again or sent anywhere
  except to Synergy.
- The assistant sends your question, and the numbers needed to answer it, to the AI provider you chose. Nothing is
  sent if you do not set one up.
- Synergy data is licensed to your program. Do not share your database, your settings file or exports outside the
  program.

## If something goes wrong

- **The page will not load:** double-click **Start WBB Scout** again. It restarts the app if it stopped.
- **A download stopped:** click the download button again. It continues from where it stopped.
- **"Synergy did not accept this client id and secret":** check both with whoever manages your program's Synergy
  account. Your account also needs External API access.
- **Still stuck:** send the file `~/Library/Application Support/WBB Scout/logs/app.log` to the person who supports the
  app for your program.

## For the admin

The admin works from a git checkout of this repository, which shows extra pages (data quality, data sources,
calibration, official rosters) that staff copies hide.

**Publish an update to every staff copy:**

1. Change `version` in `wbb-scout/.claude-plugin/plugin.json` (for example `0.3.0` to `0.3.1`) and commit.
2. Tag and push: `git tag v0.3.1 && git push origin main --tags`
3. GitHub Actions runs the tests, builds the download and puts it on the Releases page (about 3 minutes). Staff copies
   offer it the next time they are opened.

**Run from source:**

```bash
git clone https://github.com/maxwinnick/UMich_WBB_Scout.git && cd UMich_WBB_Scout/wbb-scout
```

```bash
cd backend && python3 -m venv .venv && .venv/bin/pip install -e '.[dev]' && .venv/bin/wbb seed-demo && .venv/bin/wbb serve
```

```bash
cd frontend && npm install && npm run dev
```

Then open <http://localhost:5173>. Put `SYNERGY_CLIENT_ID` and `SYNERGY_CLIENT_SECRET` in `wbb-scout/.env` (copy
`.env.example`), or sign in on the Settings page. `wbb setup --help` lists the data commands, and
[`wbb-scout/README.md`](wbb-scout/README.md) describes the code.

**Other settings** (in the settings file, or `wbb-scout/.env` for a checkout):

| Setting | Effect |
|---|---|
| `WBB_HOME_TEAM_ID` | The Synergy team id the app is centred on. Blank means Michigan. |
| `WBB_ADMIN=1` | Show the admin pages in a downloaded copy. |
| `WBB_DB_PATH=/full/path/wbb.duckdb` | Use a database kept somewhere else, such as the one in a development checkout. |
| `WBB_NO_AUTO_UPDATE=1` | Turn off the weekly check for new data. |

## Requirements

- macOS. Windows is not supported yet.
- A Synergy Sports External Basketball API client id and secret for your program.
- About 5 GB of free disk space for every season of every dataset.

## Status and licence

This is working software for one staff, published so their copies can install and update themselves. No licence is
granted for other uses. Synergy Sports and ESPN are trademarks of their owners; this project is not affiliated with
either.
