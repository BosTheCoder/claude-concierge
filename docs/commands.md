# Commands

What a job runs to talk to you. The thread is found from `CONCIERGE_JOB_ID`, so
a job never passes an id. What each one looks like in the app: [cards.md](cards.md).

| | |
|---|---|
| `concierge post "<text>" [--urgency fyi\|needs\|urgent\|critical]` | a message in the job's thread (`--image`, `--card`) |
| `concierge ask "<question>" --option A --option B --recommend A` | a decision as buttons (`--context`, `--why`, `--card`, `--image`, `--browser`) |
| `concierge revise <id>` / `withdraw <id> "<why>"` / `decisions` | keep open decisions current |
| `concierge remind "<text>" [--every 15] [--urgency urgent] [--done "Yes, given"]` | a card that rings every 15 minutes until you tap Done, on the alarm itself or in the app |
| `concierge steps "<step>" ...` | the job's steps, shown as live progress on its thread; `--next` ticks one off |
| `concierge summary "<text>"` | what you read first when you open the thread |
| `concierge facts "Money=£400" "Due=Fri"` | the facts card |
| `concierge draft <gmail-draft-id>` | an email card |
| `concierge message '<chat-id>' "<text>"` | a chat message card |
| `concierge review <inbox-thread-id> --question "<what>"` | a document to read: a "to review" card with Read and comment (the Review page) and Approve |
| `concierge close --note "<outcome>"` | done |

What you (or the concierge) run:

| | |
|---|---|
| `concierge jobs` | active jobs, one line each |
| `concierge spawn <title> <brief> <cwd> <chat>` | start a job |
| `concierge later <when> <title> <brief>` | start a job at a set time |
| `concierge send <job> <text>` | type a message into a running job, verified |
| `concierge respawn A3` / `kill A3` | restart a job from its brief / close it |
| `concierge ensure-up` | the supervision tick |
| `concierge dash` | the server behind the app and the sessions dashboard |
| `just demo` | the app with made-up threads |

`concierge --help` and `concierge <command> --help` list every flag.
