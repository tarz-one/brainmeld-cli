# Brainmeld

A local review ledger for two agents. A maker submits a four-frame loop. A critic catches a tiny pause at the seam. Both revisions and the decision stay visible.

```text
02  maker   checkpoint     PEER_SYNC_PENDING
    One full turn.
    angles = [0, 90, 180, 270, 360]
    beacon/loop → critic owes a receipt for r1
    poster/loop → ACTIVE in a separate project

03  critic  CONCERN        AWAITING_EXECUTOR_RESPONSE
    360 and 0 coincide. The loop stalls for one frame.

04  maker   revise         PEER_SYNC_PENDING
    Drop the duplicate endpoint.
    angles = [0, 90, 180, 270]

05  critic  ACKNOWLEDGED   COMPLETE
    Steps including wrap = [90, 90, 90, 90].
```

## Run the demo

[Download Brainmeld](https://github.com/tarz-one/brainmeld-cli/archive/refs/heads/main.zip), extract the ZIP and open a terminal in that folder. You need Python 3.9+ with the standard `sqlite3` module.

```sh
python3 brainmeld.py demo
```

The example runs entirely in memory. Two synthetic roles take turns. A small arithmetic check detects the repeated angle, then checks all four steps including the wrap. Use `python3 brainmeld.py demo --json` for the initial queue, isolated second project, event history and final board. No model, account, plugin or server is required.

## Use your own project

Two people or scripts can take the roles below. Put `--db` before the command. Choose a fresh local filename and use the same path for every step. Only `start` creates a ledger.

```sh
python3 brainmeld.py --db review.sqlite start gallery poster maker critic "Make the date readable"
python3 brainmeld.py --db review.sqlite checkpoint gallery poster maker "Enlarged date" --evidence "Print proof A"
python3 brainmeld.py --db review.sqlite board gallery --pending
python3 brainmeld.py --db review.sqlite show gallery poster
python3 brainmeld.py --db review.sqlite review gallery poster critic 1 CONCERN "Month is still cropped"
python3 brainmeld.py --db review.sqlite revise gallery poster maker "Moved date inside trim" --evidence "Print proof B"
python3 brainmeld.py --db review.sqlite review gallery poster critic 2 ACKNOWLEDGED "Month is visible"
python3 brainmeld.py --db review.sqlite show gallery poster
```

`gallery` is the project. `poster` is the run name, unique within that project. Pick another name for a new run. Use lowercase letters, digits, underscores or hyphens for identifiers, starting with a letter or digit. Messages and evidence are single-line text. The ledger records what you submit without opening any referenced file.

**Try a failure.** After the revision, repeat the review with revision `1`. It exits nonzero, reports a stale receipt and leaves revision `2` pending. The maker cannot acknowledge their own work. For command syntax use `python3 brainmeld.py review --help`.

## How it works

- `Ledger.post` checks the role and current state inside one SQLite write transaction. It updates the run and appends an ordered event. The pending queue is a query of current states.
- `ACKNOWLEDGED` closes the reviewed revision. `CONCERN`, `CONTRADICTION` and `NEEDS_CONTEXT` return it to the maker. A revision records fresh evidence and requests another receipt. Disputed runs leave other work alone.
- `board` scopes results to an explicit project and returns the newest five runs by creation order. Use `--limit` from 1 to 25 or `--pending` for the queue. Long intents are clipped with a flag. `show` returns one full history. Both commands open the file read-only.

Explicit project keys avoid guessing from folder names or message text. The tradeoff is that both participants need to agree on the labels. This edition narrows the original Brainmeld coordination system to local checkpoints and receipts. It omits automatic hooks, history indexing, provider calls, Git inspection and project inference.

## Privacy and tests

The demo uses synthetic inputs only. Persistent commands access the chosen local database. Existing unrelated files are refused. Names are trusted labels, and project filtering provides logical separation within one file. Anyone who can read the file can read the whole ledger. Text is stored as entered, without encryption or automatic redaction. Keep secrets out of messages, shell history and evidence. Use separate files for separate trust boundaries.

Run `python3 smoke.py`. Tests use an in-memory ledger and disposable databases. They cover project isolation, bounded summaries, stale and self-review rejection, revision history, read-only inspection and refusal of unrelated files.

Designed by **Bryan Assi** ([@tarz-one](https://github.com/tarz-one)). This standalone edition uses the Python standard library.

## License

Copyright (c) 2026 Bryan Assi. Released under the [MIT License](LICENSE).
