# WBB Scout: start here (coaches and staff)

WBB Scout runs on your own Mac and opens in your web browser. Nothing is uploaded: your program's data stays on your
computer. You do not need Claude Code, Node or any programming tools.

Supported today: **macOS**. Windows is not supported yet.

## 1. Install (once, about 3 minutes)

Open **Terminal** (press Cmd + Space, type "Terminal", press Return), paste this line and press Return:

    curl -fsSL https://raw.githubusercontent.com/maxwinnick/UMich_WBB_Scout/main/install.sh | bash

It downloads the latest version into a folder called **WBB Scout** in your home folder and opens the app. If your Mac
has no recent Python, it fetches a private copy for the app.

If you downloaded the zip from the Releases page instead, unpack it and move the folder somewhere you will find it
again, such as Documents.

## 2. Start it

Double-click **Start WBB Scout**. The first time:

- macOS may say the file "cannot be opened because it is from an unidentified developer". Right-click (or
  Control-click) the file, choose **Open**, then **Open** again. You only do this once per file.
- A Terminal window appears and sets things up for 1 to 2 minutes, then your browser opens WBB Scout.

You start with **demo data**: made-up players, so you can click around safely. The label at the bottom left of the app
always says what you are looking at ("Demo data", or your own data with the date it was last updated and the season it
reaches).

The app keeps running after you close the Terminal window. To stop it, double-click **Stop WBB Scout**.

## 3. Load your program's data

You need your program's **Synergy client id and client secret** (ask your video coordinator or whoever manages the
Synergy account). Each person uses credentials their program is licensed for.

1. In the app, open **Settings** (left menu) and fill in **Synergy sign-in**: client ID and client secret. Click
   **Test and save**. The app checks them with Synergy straight away and tells you if they are wrong. You sign in
   once; they are remembered on this computer and never shown again.
2. On the same Settings page, under **Your data**, click **Download everything**. It downloads every dataset your
   Synergy account offers to this computer: D1 seasons, possession detail, official rosters and coaches, international,
   grassroots, high school, junior college, college history, clubs outside the US and the WNBA.
   - Expect several hours: Synergy slows down heavy use. **This season and last only** takes 1 to 2 hours.
   - You can keep using the app while it loads, and progress shows on the Settings page.
   - If it stops (closed laptop, lost wifi), click the button again. It continues where it stopped.
   - Double-clicking **Load My Data** does the same thing from outside the app.
3. When it finishes, reload the app in your browser. The label at the bottom left changes from "Demo data" to your
   data.

To update your data later in the season, click **Download everything** again.

## 4. Updating the app

When your program's WBB Scout admin publishes a new version, "Update to x.y.z is ready" appears at the bottom left.
Open **Settings**, and under **App updates** click **Update**. The app downloads the new version, restarts and reloads.
Your data and sign-ins are kept: they live outside the app folder.

### For the admin: publishing an update

1. Change the version in `wbb-scout/.claude-plugin/plugin.json` (for example 0.3.0 to 0.3.1) and commit your changes.
2. Tag and push: `git tag v0.3.1 && git push origin main --tags`.
3. GitHub builds the download and puts it on the Releases page (about 3 minutes). Staff copies see it the next time
   they open the app.

The admin copy is the git checkout: it shows extra pages (data quality, data sources, calibration, official rosters).
Staff copies hide them. To see them in a release copy, add `WBB_ADMIN=1` to its settings file.

## What works with what

The **Data Sources** page lists each part of the app as Built, Partly built or Not built.

| You loaded | Pages that work |
|---|---|
| Demo data | Overview, Recruit Board, Transfer Portal, Teams (made-up players) |
| Load My Data | The above with real data, plus player shot charts, Official Rosters, Coaching Universe, Programs, War Room |
| Not loaded by default | International, shoe-circuit matching, seasons before last season. Ask whoever supports the app. |

### AI Assistant (optional): U-M GPT Toolkit

The **AI Assistant** page answers questions in plain English using your data. At Michigan it runs through
**U-M GPT Toolkit**:

1. Request Toolkit access from ITS if you do not have it, and open your Toolkit key page. It shows an **API key** and
   a **gateway base URL**.
2. In WBB Scout, open **Settings**, choose **U-M GPT Toolkit** under AI Assistant, paste the base URL and the key, and
   click **Test and save**. Leave Model on Automatic unless you were told to use a specific one.
3. The app lists the models your key can use and tests that the chosen one can look things up before saving. If it
   says a model "did not call a tool", pick a different model.

Questions you ask, and the data needed to answer them, are sent to the Toolkit. Follow U-M's Sensitive Data Guide and
your program's rules about what may be sent there; Toolkit use is billed to your shortcode. An Anthropic API key works
as an alternative provider. The assistant can read your data but cannot change it.

## Where your things are

- The app: the folder you unpacked. It contains no personal data, so you can delete it or replace it at any time.
- Your data, settings and logs: `~/Library/Application Support/WBB Scout`. Roster pages the app has already
  downloaded are the one exception: they are cached inside the app folder and are fetched again after an update.

**Updating the app:** download the newer zip, unpack it, and use the new folder. Your data and settings carry over.

**Do not share** the Settings file or the database (`wbb.duckdb`). Synergy data is licensed to your program.

## If something goes wrong

| What you see | What to do |
|---|---|
| "Python 3.11+ is required" | Install Python (step 1 above), then start again. |
| "This copy has no built web app" | You downloaded "Source code". Download the `wbb-scout-x.y.z.zip` asset instead. |
| The browser says the page can't be reached | Double-click **Start WBB Scout** again. |
| "No 2026–27 data yet" under the data label | Your data stops at an earlier season. Run **Load My Data**. |
| Load My Data says a step "stored no rows" | The source was unreachable or returned nothing. Run it again later. |
| Anything else | Send `~/Library/Application Support/WBB Scout/logs/app.log` to whoever supports the app. |
