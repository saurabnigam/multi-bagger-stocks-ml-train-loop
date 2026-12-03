# Month-end routine and its schedule

The first clean monthly list needs three things in time: financials captured before the list's date,
closing prices recorded on the evening itself, and a person reviewing price-jump flags before midnight.
This page describes the routine that does the first two, and reminds you about the third.

## 1. What runs, and when

One script does the work: `scripts/capture_routine.sh`. It is safe to run on any day and any number of
times, because every mode first checks whether there is anything to do.

| Mode | What it does | When it does nothing |
|---|---|---|
| `fundamentals` | `universe capture`, then `data capture` (about 60-75 minutes) | On an ordinary day: the last capture is under 3 days old. On the month-end evening: the last capture finished after 16:00 IST today. On any session day: the market has not closed yet (before 16:00 IST). A weekend and a listed market holiday are not session days |
| `prices` | `prices update --through TODAY` (Yahoo, then exchange files from the inbox when enabled), then checks coverage | Weekend; a listed market holiday (section 6); before 16:00 IST; or at least 98% of today's closes are already recorded |
| `status` | Prints today's market holiday if there is one, the month-end session, the holiday list, capture times, today's close coverage, the latest live list, the write lock, open price-jump flags, the last backup and `ACTION NEEDED` lines | Never writes anything |

Exit codes: 0 means done or nothing to do. Exit code 10 from `prices` means the closes are still incomplete; run it again later that evening. Exit code 1 means a failure, or, for `prices` and `fundamentals`, that there is no readable state database yet (one line says so). Exit code 64 means a bad mode. `status` always exits 0: a part it cannot read is printed as "no database yet" or "unknown".

What `status` prints about the lock is one line: `write lock: free`, or `write lock: held by <actor> (<kind>, pid N) since <started_at>`. It reads this from the `write_lock` field of `python -m quant status`.

The scheduled tasks (Claude desktop app, Scheduled tab) run in local time on the 24th to the 31st of each
month. That window covers the last trading day of every month, with or without a holiday list. The list
(section 6) decides what a task does on a holiday inside the window.

```
17:10            fundamentals      captures only when needed (see the table)
20:35            prices + status   first attempt; the report lists what needs you
22:05, 23:05     prices            retries if closes were incomplete; the last one leaves time before 23:59:59 IST
1st-3rd, 10:05   status            reminds you to run the monthly pipeline and the backup
```

The app starts a recurring task a few minutes after its set time, so the times above are the earliest starts.

The routine never approves a corporate action and never runs the monthly pipeline. Those stay with you.

## 2. What you do

```
month-end evening, after the 20:35 report   review the open price-jump flags:
                                            scripts/q.sh triage list --as-of DATE
                                            record approvals with data actions-resolve before 23:59 IST
next day or later                           scripts/q.sh run monthly
afterwards                                  scripts/backup_state.sh
```

If the 20:35 report says the closes are incomplete, Yahoo is late. When the other price sources are
enabled (see [price_sources.md](price_sources.md)), the report names the exchange's end-of-day file for
that day. Download it from the exchange's reports page into the price inbox folder the report prints. The
next retry (22:05 or 23:05) reads it and fills the missing closes; or run `scripts/q.sh prices update
--through DATE` yourself. The exchange publishes that file at about 16:35 India time.

`scripts/q.sh` runs any engine command with the pinned code against the real data (section 4). Use the
copy in `~/Desktop/Projects/mb-runtime/scripts/`. A plain `python3 -m quant ...` typed inside another
checkout runs that checkout's code, which may be older or half-edited.

If the closes were recorded before midnight, the list is published clean. If they arrived later, the
list is still published, flagged "scored late" and kept out of clean evidence
(see [late_price_admission.md](late_price_admission.md)).

Yahoo has often delivered a session's closes only the next day. Observed: 67% or less on the evening or
the next morning for 30 Sep, 4 Nov and 13 Nov; complete the same evening on 11 Nov. So a month can still
be flagged "scored late" even when every task ran.

## 3. Limits you should know

- **The Mac must be awake and the Claude app open.** A task that is due while the app is closed runs when
  the app next opens. If that is after midnight, the month's list will be flagged late. To have the Mac
  wake itself, set a wake schedule yourself (System Settings, or `sudo pmset repeat wake MTWRF 20:25:00`).
- **Holidays.** The script knows only the holidays you list (section 6). The list is empty until you fill
  it. On a weekday holiday that is not listed, `prices` downloads, finds no closes for that day and exits 10
  at every attempt; that needs no action. If the unlisted holiday is the last weekday of the month, the true
  last session is earlier: the daily window (24th to 31st) still records that session's closes, and only the
  "tonight is the cohort evening" reminder is a day late.
- **A capture started before the market closes would record an unfinished bar.** The script refuses to
  download prices, and to start the fundamentals capture on a session day, before 16:00 IST. The guard
  applies whenever the date being captured is the real current India date.
- **One writer at a time.** The routine waits up to 15 minutes for another writer
  (see [concurrency.md](concurrency.md)).

## 4. Where it runs from

Scheduled jobs and real runs use one clean, pinned checkout of the code. The data stays in one place.

```
code   ~/Desktop/Projects/mb-runtime                       git worktree on branch `runtime`
data   ~/Desktop/Projects/multi-bagger-stocks-ml-train-loop   quant.db, data/, knowledge/, ui/
```

The script gets the data location from `MBQ_DATA_ROOT` and the interpreter from `QUANT_PYTHON`.

To avoid typing these each time, put them in a file named `routine.env` in the root of the code checkout
(`mb-runtime`). Git ignores this file. Two example lines:

```
MBQ_DATA_ROOT=/Users/you/Desktop/Projects/multi-bagger-stocks-ml-train-loop
QUANT_PYTHON=/Users/you/path/to/venv/bin/python
```

Rules. One `KEY=VALUE` per line. Only these two keys are read; any other line is ignored, as are blank
lines and lines that start with `#`. A variable that is already set in the environment wins over the file.
The value is taken exactly as written: no quotes, no `$` expansion, no commands. The file is never run.
`capture_routine.sh`, `backup_state.sh` and `q.sh` read it.

With the file in place the short commands need no environment variables:

```bash
~/Desktop/Projects/mb-runtime/scripts/capture_routine.sh status
~/Desktop/Projects/mb-runtime/scripts/backup_state.sh
~/Desktop/Projects/mb-runtime/scripts/q.sh status
```

`status` also prints one `last backup:` line. If there is no backup, or the newest is older than 35 days
(change the limit with `MBQ_BACKUP_MAX_AGE_DAYS`), it adds an `ACTION NEEDED` line. See
[storage_and_backup.md](storage_and_backup.md).

To move the pinned code forward after a reviewed change:

```bash
git -C ~/Desktop/Projects/mb-runtime merge --ff-only origin/codex/v2-implementation
```

Agents edit code in their own worktrees, never in `mb-runtime`.

## 5. Checking and changing the schedule

- See the tasks: Claude desktop app, Scheduled tab. Their definitions are files under
  `~/.claude/scheduled-tasks/`.
- The tasks run without asking because their three command lines are approved in advance. The approval is
  three rules in `.claude/settings.local.json` in the main working directory (git ignores the file; it
  applies to this machine only). Each rule matches one whole command line: `capture_routine.sh status`,
  `capture_routine.sh prices` and `capture_routine.sh fundamentals`, with the full path of the runtime
  checkout. If you move the runtime checkout or change a command line in a task, change the rule too.
- A task stops at a permission prompt when its agent adds anything to the command line (for example
  `; echo $?`). Each task's prompt forbids that. If a run still stops, open it from the Scheduled tab; the
  waiting prompt shows the command it tried.
- See what ran: `data/logs/routine_YYYY-MM.log` in the data folder.
- Run a step by hand (without `routine.env`, name the data location yourself):

```bash
MBQ_DATA_ROOT=~/Desktop/Projects/multi-bagger-stocks-ml-train-loop ~/Desktop/Projects/mb-runtime/scripts/capture_routine.sh status
```

- Rehearse a past day. Set `MBQ_REHEARSAL=1` together with `MBQ_TODAY=YYYY-MM-DD` and, if you want,
  `MBQ_HOUR=HH`. The script then acts as if it were that India date and hour. A rehearsal date in the past
  skips the 16:00 guard, because that session is complete. `MBQ_TODAY` and `MBQ_HOUR` without
  `MBQ_REHEARSAL=1` are ignored and the script prints one warning line, so a stray variable cannot switch
  the guard off. A rehearsal of `prices` or `fundamentals` really downloads, so point it at a copy of the
  data when you want to test only the logic.

## 6. The holiday list

The exchange is closed on some weekdays. The script cannot know them, and it never downloads a holiday
calendar. You list them in one tracked file, `config/holidays.json` (config key `[calendar] holidays_file`):

```json
{
  "version": 1,
  "holidays": [
    {"date": "2026-11-24", "name": "Guru Nanak Jayanti"},
    "2026-12-25"
  ]
}
```

An entry is a date `YYYY-MM-DD`, or an object with `date` and an optional `name`. Take the dates from the
exchange's holiday circular for the year. The file ships with an empty list.

What a listed weekday changes:

| Without the date in the list | With the date in the list |
|---|---|
| `prices` downloads, finds 0 closes and exits 10 at each of the three attempts | `prices` prints `market holiday; no session`, downloads nothing and exits 0 |
| The month-end evening is the last weekday of the month, even when the exchange is closed that day | The month-end evening is the last weekday of the month that is not listed |
| `fundamentals` waits for 16:00 IST as on any weekday | `fundamentals` does not wait for a close that will not come |
| `status` shows nothing about the day | `status` prints `market holiday today:` and, when a holiday moved the month-end session, `month-end holidays:` |

`status` always prints one `holiday list:` line: how many dates are listed and the last one, with the file it
read. When the last listed date is in the past, the line says so; add the next year's dates then.

Rules and limits:

- **The file takes effect in the checkout that runs.** The scheduled tasks run `mb-runtime`. After you
  change the list on the code branch, move the pinned code forward (section 4). `status` prints the path of
  the file it read.
- **A wrong date stops that day's download.** If you list a day on which the exchange does trade, `prices`
  does nothing that evening. If that day is the month-end, the list is then published "scored late". Check
  the list against the exchange's circular. The log line and `status` name the day as a holiday.
- **List only days with no session at all.** Leave out a holiday that has a special session (for example the
  Diwali Muhurat session): that day has closing prices.
- **A file that cannot be read is not used.** One bad entry switches the whole list off: every weekday is a
  session again, `prices` and `fundamentals` print one line saying why, and `status` shows `holiday list:
  cannot be read`. A typing mistake can therefore cause a needless download, never a missed one.
- **Only this script reads the holiday list.** The engine still takes the date of a monthly ranked list
  from the sessions the price store has seen. The holiday list changes no such date, no gate and no order date.
