# Running the app on instabox.sh

This guide puts the app on one free [instabox.sh](https://instabox.sh) machine, so you can open it from your phone and the snapshot collector runs while the laptop is off.

The facts about instabox.sh below were read from its documentation on 30 December 2026. Nothing in this guide has been run against a real instabox machine yet. The section "Check these once" lists what to confirm on the first day.

## What you get on the free plan

- **One machine**: a Linux virtual machine with Docker, 4 vCPU, 8 GiB of memory and a 20 GiB disk. A card is needed to sign up; it is not charged.
- **An address**: `https://8000-<machine id>.instabox.tech/`. You cannot choose the name. It stays the same while the port is published.
- **It sleeps.** The machine pauses after 30 idle minutes. Opening the address wakes it; allow up to 45 seconds, and the first request can fail with a 503 while it wakes.
- **It is not always on.** One run lasts at most 2 to 8 hours. After a run that hits that limit there is a cooldown (5 to 20 minutes, then about an hour, then about two hours) during which it cannot be woken. A pause after 30 idle minutes has no cooldown.
- **The collector runs when the machine is awake.** It catches up soon after any visit wakes the machine. A scheduled GitHub Actions job can also wake the machine twice a day and tell the app to collect what is due; read "What instabox's Terms say about this setup" before you switch that on. The app's own timer does not run while the machine is paused.
- **From 29 January 2027** a paused or stopped free machine that is not used for 14 days may be removed, with an email at least 7 days before. Snapshots you saved are kept.

What this setup does not give you:

- **No login in the app.** The app was built for one person on one laptop. Here the only protection is instabox's private port: without the token link nobody gets in. Never publish the port as public.
- **No second copy of your data.** Cloud sync is off (there is no cloud database any more). The database and its daily backups are on the machine's disk only. See "Backups".
- **Your keys are on instabox's machine.** The Gemini key, the YouTube keys, the OAuth client secret and the stored sign-in are all there.

## What instabox's Terms say about this setup

This is a reading of instabox's Terms of Service as last updated on 29 December 2026, not legal advice. Read them yourself before you accept them: <https://instabox.sh/terms>.

- **The free plan is described as a plan for building and trying out software.** A personal tool that lives there for good is not on the list of banned uses, but it is not what the plan is described for, and the free limits can change at any time.
- **No artificial activity to stop a pause (section 2(e)).** On the free plan you may not create activity, such as scheduled pings or a busy loop, to keep a machine from pausing, and you may not pause and resume it to reset its run limit. Nothing in this setup does that: there is no keep-awake script, and the machine is left to pause after every visit.
- **The scheduled job is the part to ask about.** It wakes the machine twice a day, runs the collector, and lets the machine pause again 30 minutes later. It does real work and does not keep the machine from pausing. But "scheduled pings" is the Terms' own example, and instabox may read a recurring wake-up differently. Ask their support (support@instabox.sh) whether a job like this is allowed on the free plan, and switch it on only after a yes (step 8). If they find a use they do not allow, they may stop or pause the machine, unpublish its port, lower the account's limits or suspend the account.
- **Without the scheduled job the app still works.** The collector catches up whenever you open the app, so it then runs on the days you visit.
- **No access to another service against that service's terms (section 3(d)).** The tag labels "searched" and "not found" come from Google's search-suggestion address, which is not a documented API. Turn that lookup off on the hosted machine (step 4). The YouTube Data API, YouTube Analytics and Gemini calls use your own keys through official APIs.
- **They may look at what a machine runs.** instabox may check a machine's processes and network connections, automatically and sometimes by hand, to find abuse. It treats your data as confidential.
- **Your data is your job.** The Terms give no promise that a machine or its data will not be lost, and their liability is limited to what you paid in the last 12 months, which on the free plan is nothing. See "Backups".
- **Who and where.** instabox is run by InsForge AI, Inc., a Delaware company. Secrets and account data are stored in the United States; machines in the United States, the European Union or Switzerland.
- **Arbitration.** Disputes go to individual arbitration. You can opt out within 30 days of accepting the Terms by email to info@insforge.dev with the subject "Arbitration Opt-Out" and your account's email address.

## Before you start

1. The code is on GitHub, on the branch you want to run.
2. Node.js 18.17 or later is on your computer (the instabox command needs it).
3. You have the values from your laptop's `.env` at hand.

## 1. Create the machine

On your computer:

```powershell
npx instabox@latest
```

It prints a sign-in address and a code, and installs the `instabox` command. Open a new terminal afterwards if it says it changed your PATH. Then:

```powershell
instabox create --name seo-yt --template agent-browser
```

`agent-browser` is a free template that has Docker, Docker Compose and git.

## 2. Publish the port, so you know the address

```powershell
instabox port publish seo-yt 8000 --private
```

It prints a link once. The link looks like `https://8000-<id>.instabox.tech/?_token=ibp_...`. Keep it somewhere safe; you need three things from it:

- the host name, `8000-<id>.instabox.tech`, for the app's settings;
- the whole link, to open on your phone the first time;
- the token (`ibp_...`), for the scheduled job.

If you lose it, `instabox port publish seo-yt 8000 --private --rotate-token` makes a new one. `instabox port ls seo-yt` lists the published ports.

## 3. Put the code on the machine

```powershell
instabox ssh seo-yt
```

Then, on the machine:

```sh
sudo mkdir -p /data/seo-yt && sudo chown "$(id -u):$(id -g)" /data/seo-yt
git clone https://github.com/<your account>/Seo-YT.git /data/seo-yt/app
cd /data/seo-yt/app
git checkout <your branch>
cp .env.example .env
```

A private repository asks for a user name and a personal access token when you clone it.

## 4. Fill in `.env` on the machine

Open `/data/seo-yt/app/.env` in an editor (`nano .env`) and copy your keys from the laptop's `.env`. These settings are different on the hosted machine:

| Setting | Value here | Why |
| :--- | :--- | :--- |
| `WIN_ENGINE_ALLOWED_HOSTS` | `8000-<id>.instabox.tech,127.0.0.1,localhost` | The app refuses any other host name. `127.0.0.1` stays for the health check. |
| `WIN_ENGINE_YOUTUBE_OAUTH_REDIRECT_URI` | `https://8000-<id>.instabox.tech/oauth/youtube/callback` | Where Google sends you back after sign-in. |
| `WIN_ENGINE_ADMIN_API_TOKEN` | a long random value | The scheduled job must send it to run the collector. |
| `WIN_ENGINE_SNAPSHOT_COLLECTOR_ENABLED` | `true` | Without it a scheduled run collects nothing. |
| `WIN_ENGINE_CLOUD_SYNC_ENABLED` | `false` | There is no cloud database for it. |
| `WIN_ENGINE_SEARCH_SUGGEST_ENABLED` | `false` | The suggestion lookup is not a documented API (see the Terms section above). Tags are then labelled "not checked", and the channel package fills its tag list from the channel's standing tags. |
| `WIN_ENGINE_BACKUP_INTERVAL_HOURS` | `24` | The daily backup, written beside the database. |
| `WIN_ENGINE_OAUTH_TOKEN_ENCRYPTION_KEY` | the same value as on the laptop | Only if you bring the laptop's database (step 5). Otherwise make a new one as `.env.example` says. |

Leave `WIN_ENGINE_BIND_HOST` and `WIN_ENGINE_REDIS_URL` alone; the compose files set them.

A random value for the admin token:

```sh
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

## 5. Optional: bring your data from the laptop

Skip this to start with an empty History.

1. On the laptop, stop the app so the database file is complete: `docker compose down`.
2. From the laptop's project folder, copy the database up:

   ```powershell
   instabox cp ./runtime/data/win_engine.db seo-yt:/data/seo-yt/data/win_engine.db
   ```

   If the folder `/data/seo-yt/data` does not exist yet, make it on the machine first: `sudo mkdir -p /data/seo-yt/data`.

From then on the laptop's copy and the hosted copy are two separate databases. Nothing keeps them in step, so use one of them.

## 6. Start the app

On the machine, in `/data/seo-yt/app`:

```sh
sh scripts/instabox/up.sh
```

The script checks the settings from step 4 and stops with a plain sentence if one is wrong. It prints a note, and goes on, when the suggestion lookup is still on. Then it gives the data folder to the app's user, builds the image, starts the app and Redis, and waits until the app answers. It prints no value from `.env`.

Now open the link from step 2 on your phone. The first visit stores a cookie; after that the plain address works in that browser.

## 7. Connect your YouTube channel

1. In Google Cloud, open your OAuth client and add `https://8000-<id>.instabox.tech/oauth/youtube/callback` to **Authorised redirect URIs**. Keep the laptop's address there too if you still use the laptop.
2. In the app, open **Settings** or **Channel** and connect (or reconnect) the channel.

If you brought the laptop's database and kept the same encryption key, the channel is already connected.

While the Google Cloud OAuth app is in Testing mode, Google ends the sign-in every 7 days and the app shows "Reconnect needed". Publishing the OAuth app ("In production") stops that.

## 8. Optional: schedule the collector

Ask instabox's support first whether this is allowed on the free plan (see "What instabox's Terms say about this setup"), and do this step only after a yes. Without it the collector runs whenever a visit wakes the machine.

The workflow `.github/workflows/instabox-collect.yml` wakes the machine and calls the app at 06:15 and 18:15 UTC (11:45 and 23:45 India time). It does nothing until you switch it on. GitHub runs scheduled workflows only from the repository's default branch.

1. Make an instabox API key (`ibk_...`) in the instabox dashboard. It needs the `machines:write` scope.
2. In the GitHub repository, under **Settings > Secrets and variables > Actions**, add these **secrets**:

   | Secret | Value |
   | :--- | :--- |
   | `INSTABOX_API_KEY` | the `ibk_...` key |
   | `INSTABOX_MACHINE` | `seo-yt` |
   | `INSTABOX_APP_URL` | `https://8000-<id>.instabox.tech` |
   | `INSTABOX_PORT_TOKEN` | the `ibp_...` token from step 2 |
   | `WIN_ENGINE_ADMIN_API_TOKEN` | the same value as in `.env` |

3. On the **Variables** tab, add `INSTABOX_COLLECT_ENABLED` with the value `true`.
4. Open **Actions > Wake the hosted app and collect > Run workflow** to try it once. The log shows the run's state and counts, never a video id or a key.

To change the times, edit the `cron` line in the workflow. It is in UTC; India time is 5 hours 30 minutes ahead. Keep the runs few: each one is there to do the collector's work, not to keep the machine awake.

The run fails, and GitHub emails you, when the app does not answer, when the collector is switched off, or when the channel needs to be reconnected. A run that finds nothing due is a success.

What a scheduled run does in the app: `POST /api/snapshot-collector/run` with the header `X-Admin-Token`. It collects whatever is due, like one run of the app's own timer, and spends YouTube quota the same way. A run already in progress is not started again.

## Backups

- The app writes a verified copy of the database once a day into `/data/seo-yt/data/backups` and keeps the newest 7.
- Those copies are on the same disk as the database. Download one now and then, from your computer:

  ```powershell
  instabox ssh seo-yt -- ls /data/seo-yt/data/backups
  instabox pull seo-yt /data/seo-yt/data/backups/<file name> ./
  ```

- A snapshot keeps the whole machine. The free plan holds 5. instabox advises stopping a database before a snapshot:

  ```powershell
  instabox ssh seo-yt -- docker stop youtube-win-engine
  instabox snapshot save seo-yt --name before-update
  instabox ssh seo-yt -- docker start youtube-win-engine
  ```

  `instabox restore seo-yt --snapshot before-update` puts the machine back; everything written after the snapshot is lost.

## Updating the app

On the machine:

```sh
cd /data/seo-yt/app
git pull
sh scripts/instabox/up.sh
```

## Check these once

instabox's documentation does not say how these behave, so confirm each on the first day.

1. **The clock after a pause.** Let the machine pause, wake it, then run `instabox ssh seo-yt -- date -u` and compare with the real time. The daily backup and the collector's due times depend on the machine's clock. If it is behind after a pause, tell me: the app then needs a clock check at wake.
2. **The app comes back after a stop.** Run `instabox stop seo-yt`, then `instabox start seo-yt`, and open the address. If it does not answer, run `sh scripts/instabox/up.sh` on the machine again; Docker may not start by itself.
3. **Google sign-in through the private port.** Connect the channel from the phone (step 7). Google sends the browser back to the private address; the cookie from your first visit should let it through. If you land on a 401 instead, open the token link from step 2 again in the same browser and repeat the sign-in.
4. **The scheduled job wakes a paused machine** (only if you set up step 8). Let the machine pause, then run the workflow by hand and read its log.
5. **A host name error.** If the page says "This server answers only to its own host name", the host in `WIN_ENGINE_ALLOWED_HOSTS` does not match the address you opened. Fix it in `.env` and run `sh scripts/instabox/up.sh`.

## If you want it always on

The free plan cannot keep a machine up around the clock. A script that keeps it busy does not change the run limit, and the Terms forbid it on the free plan. instabox's Pro plan can turn the idle pause off. Nothing in the app needs to change for that; the scheduled job then simply finds the machine awake.
