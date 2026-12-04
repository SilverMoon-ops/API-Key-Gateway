# Design: API-Key Gateway

This is my first design, written in week 1 before I build anything. I expect parts of it to change as I build and measure, and I will update this file when they do.

## What I am building

A gateway in front of a read-only quotes API. Operators create organizations and API keys, each organization is on a plan, and developers call the API with a key. The plan decides how fast they can call (short-term rate limit) and how much they can call in a month (monthly allowance). Operators can rotate keys, revoke them, change plans, and see usage. It has to run as several identical instances behind a load balancer.

There are four things I have to be able to prove, so I designed around them:

1. Limits stay correct with several instances running.
2. A stolen database dump does not give anyone a usable key.
3. Reported usage matches the requests that were actually served, even across restarts and retries.
4. The limiter adds less than 10 ms at p95 at 200 requests per second.

## Where the brief is unclear, and what I decided

**Limits are per organization, not per key.** When a key is rotated, the organization has two valid keys for a while. If limits were per key, rotating would double what they are allowed to call. So all keys of an organization share one rate limit and one monthly counter.

**How keys are stored.** A key looks like `qk_<prefix>_<secret>`. The prefix is not secret and is only used to find the key. The secret is 32 random bytes. In the database I store an HMAC-SHA256 of the secret, made with a pepper that lives only in an environment variable, never in the database. The full key is shown once, when it is created. I chose HMAC over bcrypt or argon2 because the secret is already long and random, so slow hashing adds nothing for security and would only add latency on every request. The pepper is what makes a database dump alone useless.

**Rotation overlaps instead of replacing.** Rotating creates a new key and gives the old one an expiry (24 hours by default, which the operator can change, up to 7 days). Both keys work until then, so a customer's running systems do not break while they deploy the new key. An organization can have at most 3 non-revoked keys.

**Revoking is different from rotating and takes effect immediately.** Revoke marks the key revoked and removes it from the shared Redis auth cache, so every instance rejects it on the next request.

**Short-term limit is a token bucket.** Each plan has a refill rate and a burst size. I did not pick a fixed window because it allows double bursts at the window edge, and I did not pick a sliding log because its cost grows with traffic. When a request is rejected, Retry-After is calculated from how long it takes to get a token back.

**Monthly allowance is a counter per organization per UTC month.** When it is used up, the client gets a 429 with Retry-After set to the seconds until the next UTC month starts.

**What counts as usage.** Only requests that were actually served (a 2xx from the quote handler). Requests rejected by the limiter or by auth do not count and do not use allowance. I reserve the allowance before serving and give it back if the handler fails.

**Retries.** A client can send an Idempotency-Key header. If the same key is sent again within 24 hours, the request is served but not charged again. Without the header, every call counts as a new request. Internally each usage event has a request id and is stored with a unique constraint on (organization, request id), so if my own processing redelivers an event it is never counted twice.

**Plan changes apply from the next request.** Usage already consumed this month stays; only the limits change. If an organization is downgraded below what it already used, it is over its allowance until next month. The cached plan is cleared when the plan changes.

**Operator access.** Operator endpoints need an `X-Admin-Token` header that matches a secret from the environment, compared in constant time. A proper login system for operators is out of scope for now.

**Usage endpoint.** `GET /usage` with a customer key shows that organization's usage and what is left this month. With the admin token and an org id, an operator can see any organization. Calling `/usage` does not use up allowance.

**If Redis is down, the gateway fails closed.** It returns 503 instead of serving requests it cannot count. I chose this because serving unmetered traffic would break the usage and limit guarantees. I may revisit this after the client answers question 7 below.

## Architecture

Clients go through nginx, which spreads requests across three stateless API instances. Redis holds the fast things: the key cache, the token bucket, the monthly counter, and a stream of usage events. Postgres is the source of truth for organizations, plans, keys, and usage.

When `GET /v1/quote` is called:

1. Find the key from its prefix (Redis cache first, then Postgres).
2. Check the HMAC, and that the key is not revoked or expired.
3. Run one Lua script in Redis that atomically takes a token and reserves monthly allowance. Doing both in one script is what keeps the limit correct across instances.
4. If the script rejects it, return 429 with Retry-After and rate limit headers.
5. Otherwise serve the quote.
6. If the response was 2xx, add a usage event to the Redis stream. If not, give the reservation back.

**Usage pipeline.** A consumer reads the stream and, in one Postgres transaction, inserts the event (unique on organization and request id) and adds to an hourly rollup only if the insert really happened. Events that are read but not confirmed get picked up again after a timeout, so a crashed instance does not lose them. So events may be delivered more than once, but they are counted once. Redis runs with AOF so it survives a restart. If Redis loses the monthly counter anyway, I rebuild it from Postgres plus any events still in the stream.

## Data model

- plans: id, name, rate per second, burst, monthly quota
- organizations: id, name, plan id, created at
- api_keys: id, organization id, prefix (unique), secret hash, status, created at, expires at, revoked at
- usage_events: id, organization id, key id, request id, timestamp (unique on organization id + request id)
- usage_hourly: organization id, hour start, count

Plans are rows in a table instead of constants in code, so a limit can be changed without a migration, and the limiting logic can change without touching the data model.

## Questions I would ask the client

1. Should limits be per organization or per key? I assumed per organization.
2. Should a rejected request count for anything, even analytics?
3. Do months follow UTC or the customer's own billing timezone?
4. Is 24 hours a good default for the rotation window, and should customers be able to rotate and revoke their own keys?
5. When a plan is upgraded mid-month, should the allowance be prorated or reset?
6. How detailed should usage history be (hourly or daily), and for how long should it be kept?
7. When Redis is down, should the service stop (my choice) or keep serving without counting?
8. How many organizations, keys, and requests per second should this handle? I assumed 200 rps in total.
9. Do operators need an audit log of key and plan changes?

## Alternatives I rejected

- **bcrypt or argon2 for keys:** slows every request and gives no extra safety for long random secrets.
- **Plain SHA-256 with no pepper:** someone with only a database dump could test guessed keys offline. The pepper prevents that.
- **Per-key limits:** rotation would double the quota.
- **Fixed window limiter:** allows twice the burst at window boundaries.
- **Sliding log limiter:** memory and CPU grow with traffic.
- **Counters only in Postgres:** row contention and extra latency at 200 rps, which risks the 10 ms target.
- **Counters in each instance's memory with sticky sessions:** wrong with several instances and lost on restart.
- **nginx limit_req as the limiter:** cannot do per-organization plans or monthly allowances.
- **A synchronous Postgres write on every request as the final design:** ties request latency to the database. I may build it this way first so I have something real to measure, then move to the stream.
- **Self-contained tokens (JWT style) as keys:** cannot be revoked immediately.

## Risks I already know about

These will go into LIMITATIONS.md.

- If Redis loses data between AOF writes, I can lose counter updates or usage events that were not flushed yet.
- If both the database and the pepper leak, someone could verify guessed keys. I have not built pepper rotation.
- Instance clocks can differ, so the Lua script uses Redis's own time for token refills.
- The admin token is one shared secret.
