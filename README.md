# OpenReviewParser

Export review records for a single OpenReview paper thread.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Usage

Pass either an OpenReview forum URL or the forum note id:

```bash
python scripts/export_openreview_forum.py "https://openreview.net/forum?id=FORUM_ID"
python scripts/export_openreview_forum.py FORUM_ID --output data/paper_reviews.json
```

For non-public content, provide credentials:

```bash
python scripts/export_openreview_forum.py FORUM_ID \
  --username "you@example.com" \
  --password "your-password"
```

The exported JSON includes the submission note, all readable replies in the thread, and grouped categories such as official reviews, comments, rebuttals, meta reviews, and decisions.
