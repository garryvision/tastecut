# Publish to Instagram and measure

Everything on this page is optional. Without it, tastecut stops at a finished MP4 and you post it yourself. With it, the chain goes all the way: a disk is plugged in, the day is edited, you review it on one page, the versions you approve go to Instagram through Meta's official API, and their numbers come back to tell which openings, formats and music held viewers.

One rule holds everywhere: **nothing is published without your explicit "publish" on the exact version** (video, cover, caption, date). The agent prepares; you decide. `AGENTS.md` says so to every agent, and the tools are built so that a changed file cannot be published by mistake.

Why it is built this way, and the research behind each choice: [docs/explanation/publishing-research.md](../explanation/publishing-research.md).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../diagrams/publish-dark.svg">
  <img alt="From a disk to Instagram and back: approved videos are published, measured, and their numbers feed the next edit" src="../diagrams/publish-light.svg">
</picture>

## What you need

- An **Instagram professional account** (Business or Creator) linked to a **Facebook Page**.
- A **Meta developer app** (free). In development mode it can publish to the accounts of its own admins, so no app review is needed for your own account.
- A **Cloudflare account** (free plan): R2 storage, from which Meta fetches trial Reels through a signed link, and optionally two Workers that publish and take readings while your Mac is off.
- **macOS**: every key lives in the macOS keychain, never in a file of the repository. The scripts print a key's length, never its value, and send the token in a header, never in a URL.

Costs stay at zero within the free tiers. The tools add their own guards, well below Cloudflare's limits: at most 100 uploads a month, 300 MB per video, 1 GB stored at once for immediate publishing, 8 GB and 45 days ahead for scheduling.

## 1. Connect Meta (once)

1. On [developers.facebook.com](https://developers.facebook.com), create an app and add Instagram with Facebook Login. Your own Facebook account is the app's admin.
2. In the [Graph API Explorer](https://developers.facebook.com/tools/explorer/), select the app and generate a user token with these permissions: `instagram_basic`, `instagram_content_publish`, `instagram_manage_insights`, `pages_show_list`, `pages_read_engagement`.
3. Store the token and the app secret (app settings, Basic) in the keychain. The script reads the clipboard after you copy each value, then empties it:
   ```bash
   zsh tools/ig_keychain.sh
   ```
4. Exchange the short token (one hour) for a long-lived one (about 60 days). Run it again before it expires:
   ```bash
   export TASTECUT_META_APP_ID="your app id"
   python3 -I tools/ig_renew.py
   ```
5. Check the token, its permissions and the Instagram account it reaches. Copy the `instagram_business_account` id it prints:
   ```bash
   python3 -I tools/ig_check.py
   ```
6. Put your settings in `~/.zshrc`:
   ```bash
   export TASTECUT_IG_USER_ID="the instagram_business_account id"
   export TASTECUT_META_APP_ID="your app id"
   # optional, with their defaults
   export TASTECUT_KEYCHAIN_ACCOUNT="tastecut"   # account name of the keychain items
   export TASTECUT_R2_BUCKET="tastecut-reels"    # bucket for immediate trial Reels
   export TASTECUT_STATS_WORKER_URL=""           # see step 6
   export TASTECUT_TZ="Europe/Paris"             # time zone of every date you type or read
   ```
7. Read your publishing quota and your last posts, without changing anything:
   ```bash
   python3 -I tools/ig_status.py
   ```

## 2. Storage for trial Reels (once)

A trial Reel is shown to non-followers first; you decide later in the app whether to share it with your followers. Meta applies trial mode only when it fetches the video from a URL (two real tests, see the research page), so the video is placed for a few minutes in a private R2 bucket and Meta gets a signed link valid for one hour. The file is deleted as soon as Meta has it.

1. In the Cloudflare dashboard, create a private R2 bucket named `tastecut-reels` (or the name you set in `TASTECUT_R2_BUCKET`).
2. Create an R2 API token with object read and write rights on that bucket, plus `reels-planifies` if you will schedule.
3. Store the account id, access key id and secret access key, then test a write, a read and a delete:
   ```bash
   zsh tools/ig_keychain_r2.sh
   python3 -I tools/ig_r2_check.py
   ```

## 3. Review a day

- **Covers**: `tools/covers.py` makes four covers per video from a `covers.json` spec, 1080 × 1920, graded like the video, with the title kept out of the zones the Instagram interface hides. Pick one and export it as JPEG for `--cover`.
- **Descriptions**: the agent writes a few proposals in each Reel note (`reels/<day>/<Reel>.md`) and marks its pick with `**★ 1.**`.
- **The review page**: every finished video of the day on one page, with its covers and description proposals, and three buttons per video: valider, corriger (with a note), rejeter. One button copies all your decisions at once, to paste back to your agent:
  ```bash
  python3 -I tools/review_queue.py --from-day <day folder> --journee 2026-12-20 --out review/day.html
  ```
- **The publishing block**: `tools/publish_sheet.py` writes into each Reel note which file is which video and which cover, with thumbnails and the description to paste, for the days you post by hand from your phone.

## 4. Publish

```bash
python3 -I tools/ig_publish.py prepare edits/<video>/renders/final.mp4 --caption-file caption.txt --cover cover.jpg
python3 -I tools/ig_publish.py status --code ABCD1234
python3 -I tools/ig_publish.py publish --code ABCD1234
```

- **`prepare`** sends the video to Meta. Nothing becomes visible. It prints a code valid for 24 hours, the lifetime of a Meta container. Trial Reel by default; `--thumb-offset-ms 12000` takes the cover from the video when there is no `--cover`; `--followers` publishes a normal Reel instead (local upload, no R2).
- **`status`** shows Meta's processing state and its music rights check (`copyright_check_status`). Look at it before publishing.
- **`publish`** refuses if the video or the cover changed since `prepare`, refuses a trial prepared by local upload, and warns loudly if Meta reports the Reel as shared to the feed (probably not a trial: check the app at once).

Limits: captions of 2,200 characters, videos of 300 MB. **Music from Instagram's library cannot be added through the API**: a video that needs a library track is posted by hand from the app.

## 5. Schedule, Mac off (optional)

The Worker `ig-planif` wakes every five minutes and publishes trial Reels at the planned time, even when your Mac is off. Deploy it once with [Wrangler](https://developers.cloudflare.com/workers/wrangler/):

```bash
cd tools/ig_planif_worker
npx wrangler r2 bucket create reels-planifies
npx wrangler secret put IG_USER_ID      # the instagram_business_account id
npx wrangler secret put IG_TOKEN        # the long-lived token
npx wrangler secret put R2_ACCOUNT
npx wrangler secret put R2_ACCESS_KEY
npx wrangler secret put R2_SECRET
npx wrangler secret put NTFY_TOPIC      # a private ntfy.sh topic: alerts on your phone
npx wrangler deploy
```

Then, after your "publish" on the version and the date:

```bash
python3 -I tools/ig_planif.py ajouter final.mp4 --caption-file caption.txt --date "2026-12-20 18:00" --titre "Short name" --cover cover.jpg
python3 -I tools/ig_planif.py liste
python3 -I tools/ig_planif.py annuler CODE
python3 -I tools/ig_planif.py synchro     # brings back results; cancels what changed since validation
```

- Dates are read in the time zone of `TASTECUT_TZ` (an IANA name such as `America/New_York` or `Asia/Ho_Chi_Minh`), Europe/Paris without it.
- At least 15 minutes ahead, at most 45 days. H.264 or HEVC, at most 1920 pixels wide, 23 to 60 fps, 3 seconds to 15 minutes.
- The Worker refuses a file that differs from the validated one, never publishes more than six hours late, and alerts you on every result. Trial Reels only.
- When you renew the token (`ig_renew.py`), run `npx wrangler secret put IG_TOKEN` again in both Worker folders.

## 6. Measure every day

```bash
python3 -I tools/ig_stats.py               # one reading now
zsh tools/ig_schedule_install.sh           # every day at 9:00, or when the Mac wakes up
```

- Each reading appends dated rows to `review/reels-api-stats.csv` and never rewrites them: views, reach, average watch time, skip rate, likes, comments, saves, shares, reposts per Reel. The account files (`review/ig-account*.csv`, `review/ig-followers.csv`) keep followers, daily reach and arrivals and departures: the API forgets after 30 days, your files do not.
- `reports/instagram-statistics.md` is regenerated after each reading, and a weekly report is written on Sundays in `reports/instagram-weekly/`. Numbers and observations only, no advice.
- `ig_schedule_install.sh` writes your `TASTECUT_*` settings into the scheduled job. Run it again after changing one.

**Readings while the Mac sleeps** (optional): the Worker `ig-stats-releve` takes a reading every day at 08:00 UTC and keeps it until your Mac imports it.

```bash
cd tools/ig_stats_worker
npx wrangler r2 bucket create ig-stats-releves
npx wrangler secret put IG_USER_ID
npx wrangler secret put IG_TOKEN
npx wrangler secret put READ_KEY        # a long random string that protects the readings
npx wrangler deploy
security add-generic-password -a tastecut -s instagram-stats-worker-key -w   # paste the same READ_KEY
export TASTECUT_STATS_WORKER_URL="https://ig-stats-releve.<your-subdomain>.workers.dev/releves"
```

## Several accounts

Each Instagram account has its own token, its own Workers and its own buckets. One shell works on one account at a time: its settings say which.

1. Give the account a short name (letters, digits, hyphens; `my.brand_vn` becomes `my-brand-vn`) and its own keychain items, then connect it as in step 1:
   ```bash
   export TASTECUT_COMPTE="mybrand"
   export TASTECUT_KEYCHAIN_ACCOUNT="tastecut-mybrand"
   export TASTECUT_IG_USER_ID="its instagram_business_account id"
   export TASTECUT_TZ="Asia/Ho_Chi_Minh"   # if it posts in another time zone
   zsh tools/ig_keychain.sh && python3 -I tools/ig_renew.py && python3 -I tools/ig_check.py
   ```
   Keep these lines in a file per account outside the repository (for example `~/.tastecut/mybrand.zsh`) and `source` it before working on that account.
2. Write the Wrangler configuration of its two Workers (`ig-planif-mybrand`, `ig-stats-releve-mybrand`, buckets `reels-planifies-mybrand` and `ig-stats-releves-mybrand`, its time zone). The files are ignored by Git:
   ```bash
   python3 -I tools/ig_workers_compte.py mybrand
   ```
3. Deploy each Worker as in steps 5 and 6, adding `-c wrangler.mybrand.toml` to every `wrangler` command (`r2 bucket create` with the bucket names above, `secret put IG_USER_ID`, `secret put IG_TOKEN`, `deploy`).
4. With `TASTECUT_COMPTE` set, `ig_planif.py` uses the account's bucket and keeps its records in `review/ig-planif/<compte>/`, and `ig_schedule_install.sh` installs one daily job per account (`com.tastecut.instagram-stats.<compte>`).

Without `TASTECUT_COMPTE`, nothing changes: one account, bucket `reels-planifies`, records in `review/ig-planif/`. Readings (`review/*.csv`) and reports (`reports/`) are kept per tastecut folder: give each account its own clone if both are measured on the same Mac. `python3 -I tools/ig_reglages.py` prints the settings in force.

## Send a batch to a validation app

Optional, for a creator who validates on another app (a phone dashboard of their own) instead of saying "publish" to the agent. `tools/lot.py` writes each rendered version into the day's batch, in the `lot/1` format (`tools/schemas/lot-1.json`), and sends it to that app. Nothing is published by tastecut here: the app shows the batch, the creator keeps or skips each Reel, and the app schedules what is kept with the md5 of the exact file.

1. Store the machine token the app gave you, and its address:
   ```bash
   security add-generic-password -a "${TASTECUT_KEYCHAIN_ACCOUNT:-tastecut}" -s tastecut-os-machine -w   # paste the token
   export TASTECUT_OS_URL="https://your-app.example"   # https only; http only on this Mac
   ```
2. After each render that passed the checks:
   ```bash
   python3 -I tools/lot.py ajouter edits/<video> --compte mybrand --legende-file caption.txt --trend "before-after" --piece "JACKET-01"
   ```
   The entry carries the md5 of the latest `renders/*-final.mp4`, its duration and the results of `edit_lint.py` and of the pre-render check, errors included. The same render added twice stays one entry.
3. Send:
   ```bash
   python3 -I tools/lot.py pousser
   python3 -I tools/lot.py etat
   ```
   Each file (final render, a 720p preview, the cover) goes once to `<address>/api/lots/fichiers/<key>`, then the batch to `<address>/api/lots`. Until every file has arrived the app receives the batch with `complet: false`, the number of Reels expected (`attendus`) and those received; run `pousser` again after a cut, nothing is sent twice.

What the app must accept: `PUT /api/lots/fichiers/<key>` with the file as body and its `Content-MD5`, and `POST /api/lots` with the `lot/1` JSON, both with `Authorization: Bearer <token>`. The batch of a day is sent again whole after each Reel: the app replaces it by its date.

## 7. Learn from real views

- **Funnel stages** (`tools/etages.py`): each published Reel gets one stage (discovery, relationship, conversion) and is judged on that stage's indicator, not on views alone. The same tool compares openings, first images, formats and music on real views: `codes`, `table`, `groupes --par ouverture`, `a-coder`. It reads `review/reels-publications.csv` (one row per publication).
- **A/B tests for small accounts** (`tools/ab_registry.py`): a Reel is one observation, views are compared to the median of the last ten trial Reels in log, action rates are read per 1,000 views, only the 7-day reading counts, and a variable becomes a rule only after repeated agreement (5 of 5, or 7 of 8 with a sign test).
- **Opening pairs** (`tools/ab_paire.py`): two versions that differ only by their opening.
- **Your voice in descriptions** (`tools/descriptions.py`): compares the proposals with what you actually published (which one, whether it was the agent's pick, how you rewrote it) and writes `review/descriptions-bilan.md`, read before the next proposals.
- **Manual readings** (`tools/reel_stats.py`): what the API does not give, such as the share of followers or whether a trial was shared.

What is learned goes back into the presets, `profile/RULES.md` and the description proposals, and only when you validate it.

## Watch other accounts

`tools/veille_reels.py` finds the Reels that outperform their own account, through the Business Discovery API. For each account in [profile/watched-accounts.md](../../profile/watched-accounts.md), and for yours, it reads the last 30 Reels older than three days and computes each Reel's views divided by the account's median. A Reel aged 3 to 45 days at ×3 or more is an outlier. The weekly report goes to `reports/Veille Reels/`; `--essai` prints it and writes nothing.

```bash
python3 -I tools/veille_reels.py --essai
```

## When something goes wrong

| Symptom | Cause and fix |
| --- | --- |
| `ig_check.py` lists missing permissions | Generate the token again with all five permissions, then `ig_keychain.sh` and `ig_renew.py` |
| An error about the token after about two months | The long-lived token expired: renew it, and update `IG_TOKEN` in the Workers |
| Error code 9, subcode 2207078 | Daily trial limit reached (about 20 a day, reported by a third party) |
| Subcode 2207081 | This account does not accept trial Reels |
| `publish` warns `is_shared_to_feed = True` on a trial | It probably went out as a normal post: check the app, delete it if so |
| An empty account id in an API error | `TASTECUT_IG_USER_ID` is not set in this shell, or the scheduled job was installed before it was set |
