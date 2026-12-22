# AI summaries

WorkPulse can put attendance and usage numbers into words, and answer questions about them. The numbers always
come from WorkPulse. An AI provider only chooses which ones matter and writes the sentences.

**Status:** tested with a stand-in that speaks the same protocol as the provider. Nobody has used it with a real
provider yet, because that needs a key. Do that, and read a dozen summaries, before you offer it to managers.

## Turn it on

Two decisions are needed:

1. **Whoever runs the server** chooses the provider and enters its key in `.env`, then runs `docker compose up -d`:

   ```sh
   WP_AI_PROVIDER=anthropic
   WP_AI_API_KEY=...        # a key from the Claude Console. Never commit it.
   ```

2. **An owner or administrator of each organization** reads what is sent and agrees, on the page "AI summaries".
   The agreement is for one provider. If the server changes to another one, AI is off again until they agree
   again. Both decisions are in the audit log or in the server's configuration.

Without the first, or without the second, nothing is sent.

| Setting | Default | Meaning |
|---|---|---|
| `WP_AI_PROVIDER` | none | `anthropic`, or empty for no AI |
| `WP_AI_API_KEY` | none | Key of the provider |
| `WP_AI_MODEL` | `claude-opus-5-6` | Any current Claude model. Anthropic keeps requests to this one for 30 days, so check your agreement with them. |
| `WP_AI_TOKENS_PER_MONTH` | 2,000,000 | Limit for each organization and calendar month (UTC), for reading and writing together. A request that is running when the limit is reached is still finished. |
| `WP_AI_BASE_URL` | none | Only for a gateway in front of the provider. In Compose, add it to the environment yourself. |

If the provider's safety checks decline a request, another Claude model can answer it. The page names the model
that wrote the text, and tokens of both count.

## What is sent

| Sent | Not sent |
|---|---|
| Days, and numbers about them | Screenshots, and that they exist |
| Names of teams, departments and categories | Names, email addresses and codes of employees |
| The question, with names and email addresses replaced | Names of programs and websites, unless an administrator allows them |
| Codes such as Person_3 | Anything that the person who asks cannot see |

The code of a person is made new for each request and is translated back inside WorkPulse. It is not anonymous: in
a small team, someone who knows the team can guess who it is. WorkPulse recognizes full names, and single names
in any spelling of capitals, of everyone in the employee list. It cannot recognize a nickname, a typing mistake or
the name of an outsider. First names that are also ordinary words, such as May or Mark, are replaced only
together with the family name.

## How an answer is made

1. **Question to query.** The provider gets the question and a list of measures, teams and departments that the
   person can see. It returns days, a measure and a grouping, in a fixed form. It has no access to the
   database and cannot send anything else.
2. **Query to facts.** WorkPulse checks the rights again and calculates the numbers with the same functions as the
   analytics page ([ANALYTICS](ANALYTICS.md)). A summary starts here, with a fixed selection of numbers.
3. **Facts to text.** The provider gets a numbered list of facts and writes statements. Each one names its facts.
4. **Check.** WorkPulse leaves out every statement that names no fact, or that has a number or a person that is
   not in its facts. Words such as "twice" or "half" are not allowed, because they would be calculations. The
   page says how many statements were left out.

The page shows the facts below each statement, and all facts that were sent. **The check covers numbers and
people, not the wording.** A statement could still say "rose" for a number that fell. That is why the facts stand
next to it.

## Clear changes

A summary mentions people whose own numbers differ clearly from their 28 days before: 20 percentage points of
active share, or 2 hours of work on a day present. Both periods need at least 3 days with work. This compares a
person only with themselves. It shows a change and no reason: a new task, a sick child or a broken mouse look
the same.

## Limits by design

- The instructions forbid judgments and advice about hiring, pay, discipline and dismissal, and questions of that
  kind get no answer. A model can fail to follow instructions, so people have to decide, with more than these
  numbers.
- Active time is keyboard or mouse input. The instructions forbid calling it productive.
- Summaries are personal, are deleted after 30 days, and close when their reader loses access to a team.
- 30 requests an hour for each person.
- Employees see on their "My work" page whether AI is on, and with which provider.

## Add another provider

Write a class with the method `ask` from `backend/app/ai/provider.py`, add it to `PROVIDERS` and to the choices of
`ai_provider` in `backend/app/core/config.py`. It gets instructions, data and a schema, and returns output in that
form with the tokens used. Everything else stays the same, including the checks.
