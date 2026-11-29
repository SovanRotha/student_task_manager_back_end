# Email notification setup

When an authenticated user creates a notification, the API saves it for that
user and queues an email alert to the email address on that user's account.
Email delivery runs after the HTTP response is sent. If delivery fails, the
notification remains saved and the send failure is logged by the API.

Set `EMAIL_PROVIDER` to `smtp` (default) or `resend`. Railway Free, Trial, and
Hobby services cannot send outbound SMTP, so use Resend there. Configure these
variables in the Railway service's Variables panel, then redeploy:

- `RESEND_API_KEY`: API key from Resend.
- `MAIL_FROM` (or `EMAIL_FROM`): a sender address or domain verified in Resend (for example,
  `Student Task Manager <notifications@your-verified-domain.com>`).
- `MAIL_REPLY_TO` (or `EMAIL_REPLY_TO`): your Gmail address, so replies go to your Gmail inbox.

`onboarding@resend.dev` is a sandbox sender and can only deliver to the email
address on your Resend account. For notifications to registered users, verify a
domain in Resend and set `MAIL_FROM` to an address on that verified domain.
The app uses the recipient user's database email address for delivery.

Setting `RESEND_API_KEY` automatically selects Resend unless `EMAIL_PROVIDER`
is explicitly set. You can still set `EMAIL_PROVIDER=resend` to make the choice
explicit.

Resend sends through HTTPS, so it does not depend on Railway SMTP access. For
local development, leave `EMAIL_PROVIDER=smtp` and use the SMTP settings below.

Set the following values in `.env` to enable delivery (see `.env.example`):

- `EMAIL_HOST`: SMTP server hostname.
- `EMAIL_PORT`: SMTP port; port `465` uses SSL, otherwise STARTTLS is enabled
  when `EMAIL_USE_TLS=true`.
- `EMAIL_USERNAME` and `EMAIL_PASSWORD`: SMTP credentials, if required.
- `EMAIL_FROM` or `MAIL_FROM`: sender address.
- `EMAIL_REPLY_TO` or `MAIL_REPLY_TO`: optional reply-to address; defaults to `EMAIL_USERNAME`.
- `EMAIL_USE_TLS`: enable STARTTLS for non-465 ports (default `true`).
- `EMAIL_TIMEOUT_SECONDS`: connection timeout (default `10`).
- `EMAIL_PROVIDER`: `smtp` (default) or `resend`.
- `RESEND_API_KEY`: required when `EMAIL_PROVIDER=resend`.

### Gmail SMTP setup

To send deadline alerts to a user's Gmail address:

1. Enable 2-Step Verification on your Google account and create a Gmail **App Password**.
2. Configure `.env`:
   - `EMAIL_HOST=smtp.gmail.com`
   - `EMAIL_PORT=587`
   - `EMAIL_USERNAME=your-gmail@gmail.com`
   - `EMAIL_PASSWORD=your-16-char-app-password`
   - `EMAIL_FROM=your-gmail@gmail.com`
   - `EMAIL_USE_TLS=true`

### Automatic task & deadline alerts

A background task runs every `DEADLINE_CHECK_INTERVAL_SECONDS` (default `60`) and
checks for incomplete tasks whose `due_date` is within the next
`DEADLINE_REMINDER_HOURS` (default `1`). For each matching task, it creates an
in-app notification (`type="deadline_reminder"`) and emails an alert to the
user's email address once per `due_date`. You can also trigger a check on demand
via `POST /api/notifications/check-deadlines`.

Additionally, creating a task (`POST /api/tasks/`) saves a `task_created`
notification and emails confirmation, and marking a task as completed
(`PUT /api/tasks/{id}`) saves a `task_completed` notification and emails
congratulations.

- `DEADLINE_ALERT_ENABLED`: enable or disable the periodic background checker (default `true`).
- `DEADLINE_REMINDER_HOURS`: lookahead window in hours before `due_date` (default `1`).
- `DEADLINE_CHECK_INTERVAL_SECONDS`: interval between background checks in seconds (default `60`).

# Google OAuth2 login and registration

The API provides `POST /api/auth/google` for signing in or registering with a
Google Identity Services ID token (`{"id_token": "<google-id-token>"}` or
`{"credential": "<google-id-token>"}`).

Set `GOOGLE_CLIENT_ID` in `.env` (see `.env.example`) to your Google OAuth 2.0
Web Client ID (or a comma-separated list of allowed Client IDs). On first sign-in
with a verified Google account, a new user record is created automatically and a
JWT bearer token is returned alongside the user profile.
