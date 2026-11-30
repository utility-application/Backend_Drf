# Gbam Backend (DRF)

A Django REST Framework backend for **Gbam**, a Nigerian mobile-money and bill-payment platform. It handles user onboarding, wallet funding via a payment gateway webhook, airtime purchases through a pluggable provider, an immutable double-entry-style ledger, and reconciliation of transactions left in limbo.

---

## Features

- **JWT authentication** (register, login, refresh, logout, profile) with access/refresh token rotation and blacklisting.
- **Wallets** auto-created for every user, with a non-negative balance guarantee and a `frozen` state.
- **Immutable ledger** — every credit/debit writes an append-only `LedgerEntry` recording the balance before and after.
- **Idempotent operations** — wallet mutations are guarded by a unique reference, and purchases by a client `Idempotency-Key`.
- **Funding** — initiate a funding request, receive a signed provider webhook, verify with HMAC-SHA512, and credit the wallet exactly once.
- **Airtime purchases** — debited safely, sent to a provider, and settled as success/failed/processing with automatic refunds on failure.
- **Reconciliation** — a management command re-queries the provider for stuck transactions and settles refunds.
- **Money is always stored in kobo** (`BigIntegerField`) to avoid floating-point errors.

---

## Tech Stack

| Concern | Choice |
| --- | --- |
| Framework | Django 5.2 |
| API | Django REST Framework 3.18 |
| Auth | `djangorestframework-simplejwt` |
| Database | PostgreSQL (`psycopg` 3) |
| Config | `django-environ` |
| CORS | `django-cors-headers` |
| Password hashing | Argon2 (fallback PBKDF2) |

---

## Project Layout

```
config/                 Project settings and root URLconf
apps/
  common/               BaseModel, ID generation, request signing
  accounts/             Custom user model, auth views, serializers
  wallets/              Wallet model, auto-create signal, balance/ledger endpoints
  ledger/               Immutable LedgerEntry records
  funding/              Funding requests, payment gateway abstraction, webhook
  transactions/         Transaction model, purchase flow, refunds, reconciliation
  airtime/              Airtime purchase endpoint, serializer, mock provider
```

### Request flow

```
Client ──► API view ──► service layer ──► wallet service (locks row) ──► ledger entry
                                   └──► provider / gateway (mock)
```

---

## Money

All monetary values are integers in **kobo** (1 NGN = 100 kobo):

- Wallet `balance`, ledger `amount`, transaction `amount`, and funding `amount` are kobo.
- Wallet serializer exposes `balance_naira` (a formatted string) alongside the raw `balance`.
- Funding amounts are validated between `10,000` (₦100) and `50,000,000` (₦500,000).
- Airtime amounts are validated between `5,000` (₦50) and `5,000,000` (₦50,000).

---

## API Reference

Base path: `/api/v1/`

### Authentication — `/api/v1/auth/`

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| POST | `register/` | Public | Create a user and return the user + token pair. |
| POST | `login/` | Public | Obtain access/refresh tokens. |
| POST | `refresh/` | Public | Exchange a refresh token for a new access token. |
| POST | `logout/` | Bearer | Blacklist a refresh token. |
| GET | `me/` | Bearer | Return the current user. |

### Wallet — `/api/v1/wallet/`

| Method | Endpoint | Description |
| --- | --- | --- |
| GET | `` | Current user's wallet (`id`, `balance` in kobo, `balance_naira`, `currency`, `status`). |
| GET | `ledger/` | Paginated ledger entries for the current user's wallet, newest first. |

### Funding — `/api/v1/funding/`

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| POST | `initiate/` | Bearer | Create a pending funding request and return a `checkout_url`. |
| GET | `` | Bearer | List the current user's funding requests. |
| POST | `webhook/` | Signature | Provider callback; verifies HMAC signature then credits the wallet. |

### Airtime — `/api/v1/airtime/`

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| POST | `purchase/` | Bearer + `Idempotency-Key` | Buy airtime. Returns `201` on success, `400` on failure, `202` while processing, `409` on idempotency conflict. |

### Transactions — `/api/v1/transactions/`

| Method | Endpoint | Description |
| --- | --- | --- |
| GET | `` | List the current user's transactions. |
| GET | `<id>/` | Retrieve a single transaction. |

---

## Getting Started

### 1. Clone and install

```bash
git clone https://github.com/utility-application/Backend_Drf.git
cd Backend_Drf
python -m venv env
env\Scripts\activate      # Windows
# source env/bin/activate # macOS/Linux
pip install -r requirements.txt
```

### 2. Configure environment

Create a `.env` file in the project root:

```env
SECRET_KEY=your-django-secret-key
PAYMENT_WEBHOOK_SECRET=your-webhook-signing-secret
DEBUG=True
ALLOWED_HOSTS=127.0.0.1,localhost
DATABASE_URL=postgres://user:password@localhost:5432/gbam
CORS_ALLOWED_ORIGINS=http://localhost:3000
# optional; defaults to the mock gateway
PAYMENT_GATEWAY=apps.funding.gateways.mock.MockGateway
```

### 3. Migrate and run

```bash
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

### 4. Smoke test

With the server running, `try_it.py` walks through the whole platform end to end (accounts, funding, forged/replayed webhooks, airtime, refunds, ledger, reconciliation):

```bash
python try_it.py
```

---

## Reconciliation

Transactions that time out at the provider remain `processing` and keep the customer's money held. Run:

```bash
python manage.py reconcile_transactions --min-age 5
```

This queries the provider for each stuck transaction, marking it `success`, refunding it to `failed`, or leaving it `processing`. Anything unresolved after 24 hours is flagged for manual review.

---

## Security Notes

- Every API endpoint requires authentication by default; public endpoints must opt in explicitly.
- Anon and user requests are throttled (`30/min` and `120/min`).
- Payment webhooks are verified with HMAC-SHA512 (`X-Gateway-Signature`) before any wallet is credited.
- JWT access tokens live 15 minutes; refresh tokens rotate and are blacklisted after use.
- Ledger entries are immutable — they cannot be updated or deleted.
- Never commit `.env`, `db.sqlite3`, or other secrets; they are git-ignored.

---

## Mock Provider Behaviour

The bundled mock provider lets you exercise failure paths locally based on the recipient phone number's suffix:

| Suffix | Airtime result |
| --- | --- |
| `0000` | Rejected (refunded) |
| `9999` | Timeout, later confirmed success by reconciliation |
| `8888` | Timeout, later confirmed undelivered and refunded |
| other | Success |
