# PPS Nanded City admission watcher

Checks the [online admission page](https://ppsnandedcity.ppctschools.com/RITeSchool/Admission/onlineadmissionui.aspx)
every 10 minutes on GitHub Actions and sends a WhatsApp message:

- 📢 when a **7th standard** row appears in the "Standard List" table (with its open/close dates)
- 🚨 when that form actually **opens** (if it was listed with a future date)
- a quieter heads-up when **any other** new standard is added, in case the school words it in a way the matcher misses
- ⚠️ if the page can't be read for ~2 hours straight

It recognises `Std VII`, `7th`, `Class 7`, `Seventh`, and ranges like `I to VIII` / `1st - 8th`.

## Setup (≈10 minutes)

### 1. Get a WhatsApp API key (CallMeBot, free)
1. Save **+34 644 59 71 67** in your phone's contacts (check the number on
   <https://www.callmebot.com/blog/free-api-whatsapp-messages/> in case it changed).
2. Send it this WhatsApp message: `I allow callmebot to send me messages`
3. You'll get a reply with your **apikey**.

Repeat on any other phone that should get the alert (e.g. a parent's) — each number gets its own key.

### 2. (Recommended) Backup channel: ntfy
CallMeBot's WhatsApp side has been unreliable at times, so add a backup:
install the **ntfy** app (Android/iOS), tap *Subscribe to topic*, and enter a long random name
like `pps-7th-kp-83jd92`. Anyone who knows the name can read it, so make it unguessable.

### 3. Create the repo
1. Create a new **public** GitHub repo (public = unlimited free Actions minutes; a private repo
   checking every 10 min would exceed the 2,000 free minutes/month). Secrets stay hidden either way.
2. Upload `monitor.py`, `requirements.txt`, `README.md`, and `.github/workflows/watch.yml`
   (keep that folder path exactly).

### 4. Add secrets
Repo → **Settings → Secrets and variables → Actions → New repository secret**

| Name | Value |
|---|---|
| `WHATSAPP_RECIPIENTS` | `91XXXXXXXXXX:APIKEY` — country code, no `+`. Multiple: `91AAAAAAAAAA:KEY1,91BBBBBBBBBB:KEY2` |
| `NTFY_TOPIC` | your ntfy topic name (optional) |

### 5. Test it
Repo → **Actions → Watch PPS admissions → Run workflow**, tick *Only send a test WhatsApp message* → Run.
You should get "✅ PPS admission watcher test" within a minute. If not, open the run's log — it
prints the CallMeBot response.

Then run it once more **without** the tick: this records the current rows (Nursery) as the baseline
and commits `state.json`. From then on it runs every 10 minutes by itself.

## Notes
- GitHub can delay scheduled runs by several minutes at busy times, so expect alerts within
  ~10–20 minutes of the change, not instantly.
- GitHub pauses scheduled workflows in repos with no activity for 60 days. If it's still waiting
  in January, make any small commit to keep it alive.
- To stop it: Actions → Watch PPS admissions → ⋯ → *Disable workflow*.
- To watch a different grade, add `TARGET_GRADE: "8"` (for example) under `env:` in `watch.yml`.
