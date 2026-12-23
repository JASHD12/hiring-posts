# Hiring Posts

A private website with jobs that people post directly: AI, machine learning, data science and software, in India, Germany, the US and other countries. Every job is compared with the owner's application kit.

|Tab|What it does|
|---|---|
|**Jobs**|Fills itself every hour from Hacker News "Who is hiring", hasjob.co and python.org|
|**Find**|Opens the newest LinkedIn posts for your job titles in your own LinkedIn or in Google|
|**Add**|Takes the text of a post, or the link of a Google Form or a job ad. A few minutes later it shows the match, the gaps, the visa situation and a scam check|

No program reads LinkedIn: its terms forbid that, and it could cost you your account. That is why you look and paste.

## Set-up, once

1. **Secrets.** Settings, Secrets and variables, Actions, New repository secret:
   - `RADAR_KEY`: the same password as in Job Radar.
   - `ANTHROPIC_API_KEY`: from the Claude Console. Without it everything works by rules alone. Expected cost is below $1 a month, and the daily limit of 300 questions caps it at about $6.
2. **Website.** Settings, Pages: "Deploy from a branch", branch `main`, folder `/docs`.
3. **First search.** Actions, scan, Run workflow: first with mode `setup`, then with mode `normal`.
4. **Open the site** at `https://<your name>.github.io/hiring-posts/` with the same password.
5. **Token for the tab Add.** The tab has a link that fills in the form at GitHub. Choose only this repository and save the token on the site. It has one permission, "Actions: read and write".

Job Radar must run in the repository `job-radar` of the same account, because the profile comes from there. A new kit arrives by itself.

## What everybody can see

The repository is public, the content is not. The branch `state` holds encrypted files. The public log shows names of sources, times and numbers. A pasted post is encrypted in the browser before it goes to GitHub: the log shows only the encrypted text.

## How a post becomes a card

1. Claude lists the jobs of a post. Company, place, pay, links and quote count only when they stand in the post. Without Claude, rules read the post.
2. The program reads the questions of a Google Form and the company's ad on Greenhouse, Ashby or Lever. All three offer public addresses for that. It never fills in a form.
3. Internships, part-time and contract work, closed forms, other kinds of jobs and posts older than 30 days are dropped. A post you added yourself always stays, and the card says why it does not fit.
4. The rules of Job Radar compare skills, years and languages. Three rules are new. These become long shots: a job outside Germany and India that refuses visas, a remote job only for people who live in another country, and a job only for graduates of other years.
5. In a post, only techniques count as skills. Words such as "marketing" or "payroll" mostly describe the company. In the company's own ad all skills count.
6. The number compares a title with the jobs you applied to and with `wanted_titles` in `config.yaml`. Long shots and jobs below 30 points are hidden at first. Jobs in other countries that say nothing about a visa stand in their own group.
7. Several roles of one post with the same text are one card, which names the other roles.
8. The scam check warns when a post asks for money, Aadhaar, PAN, bank data or an OTP, when a link only looks like Google, and when the only contact is WhatsApp or Telegram.

## Files

|Folder|Content|
|---|---|
|`posts/`|The program: sources, links and forms, extraction, places, judging, scam check|
|`radar/`|Unchanged copies from Job Radar, see `radar/VERSION`|
|`docs/`|The website|
|`tests/`|Tests with made-up people and posts|
|`config.yaml`|Times, limits, model|
