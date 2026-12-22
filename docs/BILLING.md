# Billing

Plans, trials and payments. The server applies every limit, and a plan opens only after the payment provider
itself confirms the payment.

**Status:** tested with a stand-in that follows the documentation of Razorpay. Nobody has used it with a real
Razorpay account yet, because that needs keys. Try every case below in Razorpay's test mode before you take money.

## Turn it on

Without a payment provider, **nothing is limited**, because nobody could pay. That is meant for development and for
running WorkPulse for your own company.

1. Create a Razorpay account and ask them to turn on Subscriptions. Start in test mode.
2. In Razorpay, create an API key, and a webhook to
   `https://<your domain>/api/v1/billing/webhooks/razorpay` with a long random secret and all `subscription.*` events.
3. Put these lines in `.env`, then run `docker compose up -d`:

   ```sh
   WP_BILLING_PROVIDER=razorpay
   WP_BILLING_KEY_ID=...
   WP_BILLING_KEY_SECRET=...        # never commit it
   WP_BILLING_WEBHOOK_SECRET=...    # the secret of the webhook, not of the key
   ```

The API does not start if one of them is missing. Without a public address, webhooks cannot arrive. Payments are
then found by the regular check, within 10 to 20 minutes.

**Before you turn it on for existing customers:** trials count from the day an organization was created, or from the update that
brought billing, even while billing is off. Whoever has no plan when you turn it on has no access.

| Setting | Default | Meaning |
|---|---|---|
| `WP_TRIAL_DAYS` | 14 | Length of new trials |
| `WP_BILLING_BASE_URL` | none | Only for tests. Staging and production refuse it. |

## Plans

These are examples from the brief, to be decided by you. A yearly price is ten monthly ones.

| | Basic | Professional | Business | Enterprise |
|---|---|---|---|---|
| Each employee, each month | ₹149 | ₹299 | ₹449 | Agreed individually |
| Attendance, activity, live page, analytics | Yes | Yes | Yes | Yes |
| Reports, screenshots | No | Yes | Yes | Yes |
| AI summaries, tokens a month for each seat | No | No | 50,000 | 100,000 |
| Storage for each seat | 100 MB | 2 GB | 5 GB | 10 GB |

The staff of the platform changes plans and prices in [its own area](PLATFORM.md). A new price is only for new customers, and whoever
pays the old one keeps it. The database refuses to change the amount of an existing price. What a plan contains changes at once
for everyone who has it.

Nobody can buy Enterprise on the page. The staff gives it, or any other plan, to one organization until a certain day. Nothing is charged,
and it ends without extra days. The organization can buy an ordinary plan at any time.

A new organization gets Business with 25 seats as its trial, without a payment method. One account can create up to 10
organizations and so gets several trials.

## What is limited

| Limit | What happens |
|---|---|
| Seats: active employees | A new or reactivated employee is refused. Computers and other members do not count. While a payment page is open or a smaller plan waits, its number of seats counts already. |
| Features | The API refuses the request. Agents get a policy without screenshots, so they take none. |
| Storage: pictures and report files | New pictures are discarded until something is deleted. Reports are small, count too, and are still made. |
| AI tokens | Refused until the next month. `WP_AI_TOKENS_PER_MONTH` still applies as an upper limit. |
| No subscription | Agents record nothing, and employees see why on "My work". Nobody can add employees. |

Existing data stays readable after the end, until its retention time is over. A renewal can fail for harmless reasons, so access
continues for 7 more days.

## From a choice to a plan

1. The page shows what is due now and later. `POST /billing/quote` calculates it and changes nothing.
2. `POST /billing/checkout` creates a subscription at the provider and returns its payment page, which is valid for a day.
   Card data never reaches WorkPulse, and there is no redirect back that could claim a payment.
3. The provider sends a webhook. WorkPulse checks its signature, stores that it came, and answers.
4. A job asks the provider for the subscription and its invoices. **Only that answer changes a plan**, never
   the content of the webhook. So a repeated, late, reordered or invented message does no harm.
5. Every 10 minutes, another job repeats what failed and looks at open payments. It looks at every subscription at least
   once a day. A lost webhook only costs time.

| Status | Meaning | Access |
|---|---|---|
| `trial` | No payment yet | Until its last day |
| `checkout` | The payment page is open | None by itself |
| `scheduled` | Approved, starts later | From its start |
| `active` | Paid | Paid time and 7 days |
| `past_due` | A payment failed, the provider tries again | Paid time and 7 days |
| `ended` | Cancelled, replaced or expired | Until the paid time ends |

## Changes and cancellation

Razorpay cannot change a subscription that is paid by UPI, eMandate or many Indian cards. So every change is a new
subscription, which the customer approves again:

- **More expensive for the time that is left:** starts after the payment of the difference for that time. The regular
  charges begin when the paid time ends, and the old subscription ends.
- **Cheaper:** nothing is due. It starts when the paid time ends. There are no refunds.
- **Cancelled:** everything works until the paid time ends. A payment that failed is not tried again.

A new payment page closes the one before, unless someone has just paid on that one.

## Before you take money

- **Tax.** WorkPulse calculates no GST and makes no tax invoice. The invoices are Razorpay's payment records.
  Ask your accountant whether prices include tax and which invoice you must send.
- **Large amounts.** Indian rules ask for an extra approval by the customer for recurring payments above a limit, which was
  ₹15,000 when this was written. Business passes that with 34 employees. Check with Razorpay how such renewals work.
- **Verification.** Razorpay can charge a small amount to check a payment method, and return it.
- **Webhooks.** Razorpay turns a webhook off after 24 hours of failures, and tells you by email. Turn it on again there.
- **Terms.** Terms of service, refunds and privacy texts are not part of WorkPulse yet.

Try in test mode: a first payment, a failed one, an upgrade, a downgrade, a cancellation, and a renewal.

## When something is wrong

| Symptom | What to do |
|---|---|
| Paid, but the page still waits | `docker compose logs worker`, and look for `billing_event_waits` or `reconcile_failed`. The next check repeats it. |
| `billing_signature_invalid` in the log | The secret in `.env` differs from the one of the webhook in Razorpay, or someone else sent the message |
| "The payment provider refused the keys" | Test and live mode have different keys. Check both lines. |

## Add another provider

Write a class with the methods of `PaymentProvider` in `backend/app/billing/provider.py`, and add it to `PROVIDERS` and
to the choices of `billing_provider` in `backend/app/core/config.py`. It translates the states of the provider into
the six of `RemoteStatus`. Everything else stays the same.
