# Phase 7 — Documents & Notifications

> **Status:** Not started
> **Depends on:** Phase 6
> **Scope:** Medium (about 1 week)

## Goal

Digitize the paperwork and make the system proactive. Modern platforms (Transflo,
TruckLogics) live on phone-captured BOL/POD documents and automatic alerts — nobody
checks a screen to discover an expired insurance policy or an unpaid invoice.

## Tasks

### File storage & uploads
- [ ] Storage abstraction: local disk in dev, S3-compatible bucket in production
      (e.g. AWS S3 / Cloudflare R2 / MinIO) behind one interface
- [ ] `FileObject` model: `filename`, `content_type`, `size`, `storage_key`,
      `uploaded_by`, `company_id`, `created_at`
- [ ] `POST /files` multipart upload with type/size limits (PDF, JPG, PNG; max ~10 MB);
      `GET /files/{id}` streams or returns a presigned URL — always company-scoped
- [ ] Attach files to entities: trip documents (`bol` / `pod` / `rate_confirmation` /
      `other`), expense receipts, compliance documents (fills the `file_id` left
      in Phase 5), maintenance invoices
- [ ] Proof of delivery flow: driver uploads POD photo on segment completion +
      `received_by` name; trip can require POD before it is invoiceable (company setting)

### PDF generation
- [ ] Invoice PDF (WeasyPrint or ReportLab): company letterhead block, line items,
      totals, payment terms — `GET /invoices/{id}/pdf`
- [ ] Settlement statement PDF for drivers
- [ ] Simple BOL PDF generated from trip data (for companies that create their own)

### Notifications
- [ ] `Notification` model + `GET /notifications` (in-app feed, mark-as-read)
- [ ] Email via SMTP (`fastapi-mail` or `aiosmtplib`); templates for:
  - invoice sent to client (with PDF attached)
  - document expiring in 30/14/7 days (to admins)
  - trip assigned (to driver), trip completed (to dispatcher)
  - invoice overdue reminder (to client, with escalation cadence)
- [ ] SMS optional via Twilio behind the same notification interface (config-gated)
- [ ] Per-user notification preferences (which events, which channel)

### Background jobs
- [ ] Pick a scheduler — recommendation: **APScheduler** in-process now (no extra
      infrastructure), design job functions so they can move to Celery + Redis when scale demands
- [ ] Daily jobs: document-expiry scan (Phase 5 data), overdue-invoice flip + reminders
      (Phase 6), maintenance-due scan
- [ ] Job run log table so failed jobs are visible (`job_name`, `ran_at`, `status`, `error`)

## Acceptance criteria

- [ ] Driver can upload a POD from a phone-sized multipart request; it appears on the trip
      and blocks nothing when the company setting is off, blocks invoicing when on
- [ ] Users can only download files belonging to their company (tested)
- [ ] Invoice PDF renders with correct totals and is attached to the outgoing email
- [ ] Expiry scan produces exactly one notification per document per threshold (no spam on re-runs)
- [ ] Killing and restarting the app does not duplicate or lose scheduled jobs
