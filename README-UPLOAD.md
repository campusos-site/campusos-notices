# CampusOS notices robot v202 — GitHub upload

Covers all 16 timetable-live colleges: Hindu, CVS, St Stephen's, Hansraj,
Kamala Nehru, Maharaja Agrasen, Vivekananda, Aditi, SGGSCC, Sri Aurobindo,
Ramjas, Maitreyi, SRCC, Lady Irwin (new), Satyawati, SGTB Khalsa.
(Plus the older non-live hubs already in the robot.)

## Upload (2 minutes)
1. Open https://github.com/campusos-site/campusos-notices
2. Replace `colleges.py` and `run.py` with the two files in this zip
   (Add file → Upload files, or edit each file and paste).
3. Commit.
4. Actions tab → the notices workflow → Run workflow.
5. After it finishes, check `data/` in the repo: every college should have a
   fresh `<slug>.json`, and `data/_status.json` lists any failures.
6. Spot-check one hub, e.g. https://campusos.site/ladyirwin/ notices section.

## What changed in v202
- Lady Irwin adapter added (official https://ladyirwin.edu.in/notices,
  JS-rendered, read via the robot's browser fallback like CVS).
- Truncated-response salvage: Aditi, Satyawati, SGTB Khalsa and Sri Aurobindo
  servers close connections early; the robot now uses the partial page
  instead of failing.
- SRCC minimum-rows lowered to 1: its announcements page legitimately shows
  one current announcement (checked 2 Jan 2027), so the old guard blocked it.
- Maitreyi minimum-rows lowered to 3 (currently 6 notices).

## Tested 2 Jan 2027 (direct fetch, no browser available locally)
Passed with real current notices: St Stephen's, Hansraj, Kamala Nehru,
Vivekananda, Aditi, SGGSCC, Maitreyi (6), SRCC (1), Satyawati, SGTB Khalsa.
Need the GitHub browser fallback (Playwright) to verify: Hindu, Ramjas and
Maharaja Agrasen (servers closed the connection from the test machine),
CVS and Lady Irwin (JS-rendered), Sri Aurobindo (page truncated before the
notices block). Maharaja also has the Cloudflare fallback already live in
its hub, so its notices show even if the robot run fails.
If any of those six still fail in `_status.json` after the workflow run,
their old JSON is kept automatically — nothing breaks, send Muse the
status file.
