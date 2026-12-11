# instagram-viral-engine

Researches, writes, designs, publishes and measures single-image Instagram posts for
@dailyonepercentmindset. Free: runs on GitHub Actions. You only approve, review and decide.

## How you approve
Each week a pull request adds a batch of posts to `content/posts.csv` with their posters.
The **Batch checks** run lints every post and attaches a preview sheet.
- **Merge** the pull request = the whole batch is approved.
- **Close** it = rejected. Nothing in it is ever published.

Only rows with status `Approved` or `Scheduled` on `main` can publish.

## Statuses
Draft, Pending Approval, Approved, Scheduled, Publishing, Published, Failed, Rejected.

## Workflows
| Workflow | When (IST) | Does |
| --- | --- | --- |
| Publish | every 30 min | gives approved posts a slot, publishes the one that is due |
| Daily insights and health | 11:00 PM | metrics per post and account, token and queue checks |
| Weekly research and report | Sunday 9:00 AM | competitor research, weekly report |
| Batch checks | on pull requests | lint, poster preview, tests |

## Schedule
`config/settings.yml` holds the slots. The 14-day test posts 2 a day, rotating
8:00 AM, 12:30 PM, 6:30 PM and 9:30 PM IST. Nothing is scheduled until `test_start` is set.
A slot missed by more than 3 hours is skipped and reported, never posted late.

## Duplicate protection
Before the final publish call, the post is saved as `Publishing` with its container id.
If a run stops there, the next run looks for the post on Instagram. Found: marked Published.
Not found: marked Failed and reported, never retried automatically.

## Alerts
GitHub issues (you get an email) only for: failed post, stuck or stopped publishing,
token near expiry, duplicate content, under 7 days of approved posts, weekly report ready.

## Music
Instagram's API cannot add music to image posts. Each post has `song` and `artist`.
Add it in the app: open the post, Edit, add music.

## Setup
1. Repository secrets: `IG_ACCESS_TOKEN` (long-lived, Facebook Login, permissions
   instagram_basic, instagram_content_publish, instagram_manage_insights, pages_read_engagement)
   and `IG_USER_ID`. Never paste them anywhere else.
2. The repository must be public so Instagram can fetch poster images.
3. Set `schedule.test_start` to go live.

## Local test
    pip install -r requirements.txt
    python -m unittest discover -s tests -v
    python -m engine.lint
    python -m engine.render --all --sheet preview.jpg
